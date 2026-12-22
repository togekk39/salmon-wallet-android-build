import { Buffer } from 'buffer';
import {
  AccountRole,
  address,
  appendTransactionMessageInstructions,
  compileTransaction,
  createNoopSigner,
  createTransactionMessage,
  getAddressDecoder,
  getAddressEncoder,
  getBase64EncodedWireTransaction,
  getProgramDerivedAddress,
  pipe,
  setTransactionMessageFeePayer,
  setTransactionMessageLifetimeUsingBlockhash,
  type Address,
  type Instruction,
} from '@solana/kit';
import { getTransferSolInstruction } from '@solana-program/system';
import { getSetComputeUnitLimitInstruction } from '@solana-program/compute-budget';
import {
  findAssociatedTokenPda,
  getMintDecoder,
  getTokenDecoder,
  getCloseAccountInstruction,
  getCreateAssociatedTokenIdempotentInstruction,
  getSyncNativeInstruction,
} from '@solana-program/token-2022';
import { endpoints } from './endpoints';
import { directSolana } from './rpc';
import { USDC_MINT_BY_NETWORK } from '../blockchain/solana/known-mints';
import { SOL_CONSTANTS } from '../utils/balance';
import {
  JUPITER_AGGREGATOR_PROGRAM,
  MEMO_PROGRAM,
  TOKEN_PROGRAM,
  SYSTEM_PROGRAM,
  ASSOCIATED_TOKEN_PROGRAM,
  COMPUTE_BUDGET_PROGRAM,
} from '../core/verify/solana-programs';
import { assertSolanaTransactionMatches } from '../core/verify/solana-transaction';
import { SWAP_INSTRUCTIONS } from '../powerups/swap/expectation';
import type { SwapBuildEnvelope, SwapBuildParams } from '../powerups/swap/api';

const sol = address(SOL_CONSTANTS.ADDRESS),
  usd = address(USDC_MINT_BY_NETWORK['solana-mainnet']!);
const spl = address(TOKEN_PROGRAM),
  router = address(JUPITER_AGGREGATOR_PROGRAM);
const whirl = address('whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc');
const cfg = address('2LecshUwdy9xi7meFgHtFJQNSKk4KdTrcpvaB56dP2NQ');
const enc = getAddressEncoder(),
  dec = getAddressDecoder();
function requireMatch(ok: unknown): asserts ok {
  if (!ok) throw Error('Unverified swap route');
}

const bytes = (value: string) => Buffer.from(value, 'utf8');
const max = 18446744073709551615n;
const parse = (value: string) => {
  requireMatch(typeof value === 'string' && /^[1-9][0-9]{0,19}$/.test(value));
  const n = BigInt(value);
  requireMatch(n <= max);
  return n;
};
function units(text: string, scale: number) {
  requireMatch(/^[0-9]{1,20}(?:\.[0-9]{1,9})?$/.test(text));
  const [whole, part = ''] = text.split('.');
  requireMatch(part.length <= scale);
  return parse(BigInt(whole + part.padEnd(scale, '0')).toString());
}
interface Response {
  inputMint: string;
  outputMint: string;
  inAmount: string;
  outAmount: string;
  otherAmountThreshold: string;
  slippageBps: number;
  swapMode: string;
  platformFee: unknown;
  tipInstruction: unknown;
  otherInstructions: unknown[];
  cleanupInstruction: unknown;
  routePlan: {
    bps: number;
    percent: number;
    swapInfo: {
      ammKey: string;
      inputMint: string;
      outputMint: string;
      inAmount: string;
      outAmount: string;
      label: string;
    };
  }[];
  swapInstruction: {
    programId: string;
    data: string;
    accounts: { pubkey: string; isSigner: boolean; isWritable: boolean }[];
  };
}

// The response is a suggestion for one Whirlpool. Never deserialize a provider
// transaction, execute its setup, use its lookup tables, or accept extra metas.
export async function localWhirlpool(params: SwapBuildParams): Promise<SwapBuildEnvelope> {
  const {
    inputMint: input,
    outputMint: output,
    publicKey,
    uiAmount,
    slippageBps: bps = 50,
  } = params;
  const version = endpoints.version();
  requireMatch(endpoints.optional?.swaps === true && input !== output);
  requireMatch(Number.isInteger(bps) && bps >= 1 && bps <= 50);
  const wallet = address(publicKey),
    inMint = address(input),
    outMint = address(output);
  const forward =
    Buffer.compare(Buffer.from(enc.encode(inMint)), Buffer.from(enc.encode(outMint))) < 0;
  const [mintA, mintB] = forward ? [inMint, outMint] : [outMint, inMint];
  const rpc = directSolana('solana-mainnet').rpc;
  const [accountA, accountB] = await Promise.all(
    [mintA, mintB].map(
      async (mint) => (await findAssociatedTokenPda({ mint, tokenProgram: spl, owner: wallet }))[0]
    )
  );
  const from = forward ? accountA : accountB,
    to = forward ? accountB : accountA;
  const native = input === sol ? from : output === sol ? to : null;
  // Decimals, owners, token programs and the exact ATAs come from one bank.
  // A pre-existing wrapped balance must never be swept as part of a swap.
  const { value: stateBefore } = await rpc
    .getMultipleAccounts([inMint, outMint, from, to], {
      encoding: 'base64',
      commitment: 'confirmed',
    })
    .send();
  requireMatch(version === endpoints.version() && stateBefore.length === 4);
  const precision = [inMint, outMint].map((mint, i) => {
    const token = stateBefore[i],
      ata = stateBefore[i + 2];
    requireMatch(token && !token.executable && token.owner === spl);
    const raw = Buffer.from(token.data[0], 'base64');
    requireMatch(raw.length === 82);
    const decoded = getMintDecoder().decode(raw);
    requireMatch(
      decoded.isInitialized &&
        decoded.decimals <= 9 &&
        (mint !== sol || decoded.decimals === 9) &&
        (mint !== usd || decoded.decimals === 6)
    );
    if (ata) {
      requireMatch(mint !== sol && !ata.executable && ata.owner === spl);
      const account = Buffer.from(ata.data[0], 'base64');
      requireMatch(account.length === 165);
      const parsed = getTokenDecoder().decode(account);
      requireMatch(
        parsed.mint === mint &&
          parsed.owner === wallet &&
          parsed.state === 1 &&
          parsed.delegate.__option === 'None' &&
          parsed.closeAuthority.__option === 'None'
      );
    }
    return decoded.decimals;
  });
  const cost = units(uiAmount, precision[0]);
  const path =
    'https://api.jup.ag/swap/v2/build?inputMint=' +
    input +
    '&outputMint=' +
    output +
    '&amount=' +
    cost +
    '&slippageBps=' +
    bps +
    '&taker=' +
    wallet +
    '&wrapAndUnwrapSol=false&onlyDirectRoutes=true&maxAccounts=28&dexes=Whirlpool';
  const q: Response = JSON.parse(await endpoints.request(path, {}, [endpoints.signal], 6000));
  requireMatch(
    q.swapMode === 'ExactIn' &&
      q.inputMint === input &&
      q.outputMint === output &&
      q.inAmount === String(cost) &&
      q.slippageBps === bps
  );
  requireMatch(
    !q.platformFee && !q.tipInstruction && !q.cleanupInstruction && !q.otherInstructions?.length
  );
  const quote = parse(q.outAmount),
    minimum = parse(q.otherAmountThreshold);
  requireMatch(minimum === (quote * BigInt(10000 - bps) + 9999n) / 10000n);
  requireMatch(
    q.routePlan.length === 1 && q.routePlan[0].bps === 10000 && q.routePlan[0].percent === 100
  );
  const route = q.routePlan[0].swapInfo;
  requireMatch(
    route.inputMint === input &&
      route.outputMint === output &&
      route.label === 'Whirlpool' &&
      route.inAmount === q.inAmount &&
      route.outAmount === q.outAmount
  );
  const ix = q.swapInstruction,
    pool = address(route.ammKey);
  requireMatch(ix.programId === router && typeof ix.data === 'string' && ix.data.length <= 60);
  const raw = Buffer.from(ix.data, 'base64');
  const kind = raw[34],
    v2 = kind === 47;
  requireMatch((kind === 17 || v2) && raw.toString('base64') === ix.data);
  // Jupiter route_v2 with exactly one direct 100% Whirlpool leg. Fees and
  // positive slippage sharing are zero. No optional remaining-account lists.
  const data = Buffer.alloc(v2 ? 41 : 40);
  data.set(Buffer.from('bb64facc31c4af14', 'hex'));
  data.writeBigUInt64LE(cost, 8);
  data.writeBigUInt64LE(quote, 16);
  data.writeUInt16LE(bps, 24);
  data.writeUInt32LE(1, 30);
  data[34] = kind;
  data[35] = forward ? 1 : 0;
  data.writeUInt16LE(10000, v2 ? 37 : 36);
  data[data.length - 1] = 1;
  requireMatch(raw.equals(data));
  const poolAccount = (
    await rpc.getAccountInfo(pool, { encoding: 'base64', commitment: 'confirmed' }).send()
  ).value;
  requireMatch(poolAccount && !poolAccount.executable && poolAccount.owner === whirl);
  // Orca @orca-so/whirlpools-client 7.0.0 Whirlpool account layout.
  const state = Buffer.from(poolAccount.data[0], 'base64');
  const key = (offset: number) => dec.decode(state.subarray(offset, offset + 32));
  requireMatch(
    state.length === 653 &&
      state.subarray(0, 8).toString('hex') === '3f95d10ce1806309' &&
      key(8) === cfg &&
      key(101) === mintA &&
      key(181) === mintB
  );
  const spacing = state.readUInt16LE(41),
    fee = state.readUInt16LE(45);
  requireMatch(spacing > 0 && state.readUInt16LE(43) === spacing && fee <= 10000);
  const pda = async (seeds: Parameters<typeof getProgramDerivedAddress>[0]['seeds']) =>
    (await getProgramDerivedAddress({ programAddress: whirl, seeds }))[0];
  requireMatch(
    pool ===
      (await pda([
        bytes('whirlpool'),
        enc.encode(cfg),
        enc.encode(mintA),
        enc.encode(mintB),
        state.subarray(41, 43),
      ]))
  );
  const vaultA = key(133),
    vaultB = key(213);
  const sqrt = state.readBigUInt64LE(65) + (state.readBigUInt64LE(73) << 64n);
  requireMatch(sqrt > 0n);
  const spot = forward ? (cost * sqrt * sqrt) >> 128n : (cost << 128n) / (sqrt * sqrt);
  requireMatch(spot > 0n && minimum * 100n >= spot * 98n && quote * 100n <= spot * 102n);
  const oracle = await pda([bytes('oracle'), enc.encode(pool)]);
  const width = spacing * 88;
  const start = Math.floor(state.readInt32LE(81) / width) * width;
  const candidateTicks = await Promise.all(
    [-1, 0, 1, 2, 3].map((delta) =>
      pda([
        bytes('tick_array'),
        enc.encode(pool),
        bytes(String(start + delta * width * (forward ? -1 : 1))),
      ])
    )
  );
  const read = (address: Address) => ({ address, role: AccountRole.READONLY });
  const write = (address: Address) => ({ address, role: AccountRole.WRITABLE });
  const list = ix.accounts;
  requireMatch(list.length === (v2 ? 26 : 22));
  const ticks = list.slice(-4, -1).map((m) => {
    const tick = address(m.pubkey);
    requireMatch(candidateTicks.includes(tick));
    return write(tick);
  });
  const accounts = [
    { address: wallet, role: AccountRole.READONLY_SIGNER },
    write(from),
    write(to),
    read(address(input)),
    read(address(output)),
    read(spl),
    read(spl),
    read(router),
    read(address('D8cy77BBepLMngZx6ZukaTff5hCt1HrWyKk3Hnd9oitf')),
    read(router),
    read(whirl),
    read(spl),
    ...(v2 ? [read(spl), read(address(MEMO_PROGRAM))] : []),
    read(wallet),
    write(pool),
    ...(v2 ? [read(mintA), read(mintB)] : []),
    write(accountA),
    write(vaultA),
    write(accountB),
    write(vaultB),
    ...ticks,
    v2 ? write(oracle) : read(oracle),
  ];
  for (const [i, meta] of accounts.entries()) {
    requireMatch(
      meta.address === list[i].pubkey &&
        list[i].isSigner === (i === 0) &&
        list[i].isWritable === (meta.role === AccountRole.WRITABLE)
    );
  }
  const payer = createNoopSigner(wallet);
  const ata = (mint: Address, account: Address) =>
    getCreateAssociatedTokenIdempotentInstruction({
      payer,
      ata: account,
      mint,
      owner: wallet,
      tokenProgram: spl,
    });
  const ixs: Instruction[] = [
    getSetComputeUnitLimitInstruction({ units: 400000 }),
    ...(inMint === sol
      ? [
          ata(sol, from),
          getTransferSolInstruction({ source: payer, destination: from, amount: cost }),
          getSyncNativeInstruction({ account: from }, { programAddress: spl }),
        ]
      : []),
    ata(outMint, to),
    { programAddress: router, accounts, data },
    ...(native
      ? [
          getCloseAccountInstruction(
            { account: native, destination: wallet, owner: payer },
            { programAddress: spl }
          ),
        ]
      : []),
  ];
  requireMatch(version === endpoints.version());
  const lifetime = (await rpc.getLatestBlockhash({ commitment: 'confirmed' }).send()).value;
  const message = pipe(
    createTransactionMessage({ version: 0 }),
    (m) => setTransactionMessageFeePayer(wallet, m),
    (m) => setTransactionMessageLifetimeUsingBlockhash(lifetime, m),
    (m) => appendTransactionMessageInstructions(ixs, m)
  );
  const transaction = getBase64EncodedWireTransaction(compileTransaction(message));
  requireMatch(
    Buffer.from(transaction, 'base64').length <= 1232 && version === endpoints.version()
  );
  assertSolanaTransactionMatches(transaction, {
    feePayer: wallet,
    allowedPrograms: [
      COMPUTE_BUDGET_PROGRAM,
      ASSOCIATED_TOKEN_PROGRAM,
      SYSTEM_PROGRAM,
      spl,
      router,
    ],
    allowedInstructions: SWAP_INSTRUCTIONS,
    swapRoute: {
      inputMint: input,
      outputMint: output,
      sources: [from],
      destinations: [to],
      inAmount: String(cost),
      quotedOutAmount: String(quote),
      minOutAmount: String(minimum),
      slippageBps: bps,
      platformFeeBps: 0,
    },
  });
  return {
    provider: 'jupiter',
    providerDisplayName: 'Jupiter',
    providerRequestId: null,
    attribution: 'Powered by Jupiter',
    transaction,
    expiresAt: new Date(Date.now() + 20000).toISOString(),
    input: { mint: input, amount: String(cost), decimals: precision[0] },
    output: {
      mint: output,
      amount: String(quote),
      minAmount: String(minimum),
      decimals: precision[1],
    },
    slippageBps: bps,
    route: [{ label: 'Orca Whirlpool', percent: 100 }],
    priceImpactPct: null,
    inUsdValue: null,
    outUsdValue: null,
    salmonFee: null,
    routeFee: { bps: fee / 100 },
    contributor: null,
    computeUnitLimit: 400000,
  };
}

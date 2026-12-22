import { optionalPrices } from './market';
import { address, isAddress, signature } from '@solana/kit';
import { TOKEN_2022_PROGRAM_ADDRESS } from '@solana-program/token-2022';
import { USDC_MINT_BY_NETWORK } from '../blockchain/solana/known-mints';
import type { SolanaNetworkId } from '../types/blockchain';
import type { SolanaBalanceItem, SolanaAccountApiFunctions } from '../types/transfer';
import type {
  SolanaTransaction,
  TransactionTokenAmount,
  SolanaPagingParams,
} from '../types/transaction';
import { SOL_CONSTANTS } from '../utils/balance';
import { directSolana } from './rpc';
import { TransportFailure } from './endpoints';

export const SPL = address('TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA');
const programs = [SPL, TOKEN_2022_PROGRAM_ADDRESS];
type Position = {
  program: string;
  frozen: boolean;
  account: string;
  mint: string;
  raw: bigint;
  decimals: number;
  ui?: string;
};
export function metadata(id: SolanaNetworkId, mint: string, decimals: number) {
  if (mint === SOL_CONSTANTS.ADDRESS && decimals === 9)
    return { symbol: 'wSOL', name: 'Wrapped SOL', tags: ['verified'], coingeckoId: 'solana' };
  if (USDC_MINT_BY_NETWORK[id] === mint && decimals === 6)
    return { symbol: 'USDC', name: 'USD Coin', tags: ['verified'], coingeckoId: 'usd-coin' };
  // Untrusted on-chain names may impersonate real assets. Identify unknowns by mint.
  return { symbol: mint.slice(0, 4) + '…' + mint.slice(-4), name: mint, tags: ['unknown'] };
}
function check(ok: unknown): asserts ok {
  if (!ok) throw new TransportFailure('invalid');
}
function safe(n: bigint | number) {
  const value = Number(n);
  check(Number.isSafeInteger(value) && value >= 0);
  return value;
}
export async function positions(id: SolanaNetworkId, owner: string) {
  const rpc = directSolana(id).rpc;
  const groups = await Promise.all(
    programs.map(async (programId) => {
      const { value } = await rpc
        .getTokenAccountsByOwner(
          address(owner),
          { programId },
          { encoding: 'jsonParsed', commitment: 'confirmed' }
        )
        .send();
      return value.map(({ pubkey, account }): Position => {
        const { parsed } = account.data;
        check(isAddress(pubkey) && account.owner === programId && parsed.type === 'account');
        const { mint, owner: authority, tokenAmount } = parsed.info;
        check(authority === owner && isAddress(mint) && /^\d+$/.test(tokenAmount.amount));
        const decimals = safe(tokenAmount.decimals);
        check(decimals <= 255);
        return {
          account: pubkey,
          program: programId,
          frozen: parsed.info.state === 'frozen',
          mint,
          raw: BigInt(tokenAmount.amount),
          decimals,
          ui: tokenAmount.uiAmountString,
        };
      });
    })
  );
  const all = groups.flat();
  check(new Set(all.map((p) => p.account)).size === all.length);
  return all;
}
// Preserve scaled UI decimals when a mint is split across accounts. Adding
// Numbers here can introduce exponent notation or apparent extra units.
function addDisplay(a: string, b: string): string {
  const parts = [a, b].map((x) => {
    check(x.length <= 320 && /^\d+(\.\d+)?$/.test(x));
    const [whole, fraction = ''] = x.split('.');
    return { whole, fraction };
  });
  const digits = Math.max(...parts.map((x) => x.fraction.length));
  const total = parts.reduce((n, x) => n + BigInt(x.whole + x.fraction.padEnd(digits, '0')), 0n);
  if (!digits) return String(total);
  const str = String(total).padStart(digits + 1, '0');
  return str.slice(0, -digits) + '.' + str.slice(-digits);
}
export const solanaBalances: SolanaAccountApiFunctions['fetchBalance'] = async (id, owner) => {
  const rpc = directSolana(id).rpc;
  const [native, tokens] = await Promise.all([
    rpc.getBalance(address(owner), { commitment: 'confirmed' }).send(),
    positions(id, owner),
  ]);
  const items: SolanaBalanceItem[] = [
    {
      symbol: 'SOL',
      name: 'Solana',
      amount: safe(native.value),
      decimals: 9,
      uiAmount: Number(native.value) / 1e9,
      tags: [...SOL_CONSTANTS.TAGS],
      coingeckoId: 'solana',
    },
  ];
  const holdings = new Map<string, Position>();
  for (const p of tokens) {
    if (p.raw === 0n) continue;
    if (p.mint === SOL_CONSTANTS.ADDRESS) check(p.decimals === 9);
    const held = holdings.get(p.mint);
    if (!held) {
      holdings.set(p.mint, { ...p });
      continue;
    }
    check(held.decimals === p.decimals);
    held.raw += p.raw;
    check(held.ui !== undefined && p.ui !== undefined);
    held.ui = addDisplay(held.ui, p.ui);
  }
  for (const { mint, raw, decimals, ui } of holdings.values()) {
    // Amount is a display field in the upstream API. Transaction construction uses
    // exact text and the chain mint, never an approximate display total.
    check(ui === undefined || (/^\d+(\.\d+)?$/.test(ui) && Number.isFinite(Number(ui))));
    items.push({
      mint,
      decimals,
      amount: Number(raw),
      uiAmount: ui ?? Number(raw) / 10 ** decimals,
      ...metadata(id, mint, decimals),
    });
  }
  return optionalPrices(id, items);
};

type TokenDelta = {
  accountIndex: number | bigint;
  owner?: string;
  mint: string;
  uiTokenAmount: { decimals: number | bigint; amount: string };
};
type ParsedTx = {
  blockTime: number | bigint | null;
  transaction: { signatures: string[]; message: { accountKeys: { pubkey: string }[] } };
  meta: {
    fee: bigint;
    err: unknown;
    preBalances: bigint[];
    postBalances: bigint[];
    preTokenBalances?: TokenDelta[];
    postTokenBalances?: TokenDelta[];
  } | null;
};
function describe(
  id: SolanaNetworkId,
  owner: string,
  sig: string,
  tx: ParsedTx | null,
  failed: boolean,
  when: number
): SolanaTransaction {
  const inputs: TransactionTokenAmount[] = [],
    outputs: TransactionTokenAmount[] = [];
  const row: SolanaTransaction = {
    id: sig,
    signature: sig,
    address: owner,
    timestamp: when,
    type: 'unknown',
    status: failed ? 'failed' : 'completed',
    inputs,
    outputs,
  };
  if (!tx?.meta) return row;
  check(tx.transaction.signatures[0] === sig);
  const { meta } = tx;
  if (meta.err) row.status = 'failed';
  row.fee = { amount: safe(meta.fee), decimals: 9, symbol: 'SOL' };
  const index = tx.transaction.message.accountKeys.findIndex((x) => x.pubkey === owner);
  function add(delta: bigint, mint: string, decimals: number, symbol: string) {
    if (!delta) return;
    (delta > 0n ? inputs : outputs).push({
      amount: String(delta < 0n ? -delta : delta),
      contract: mint,
      decimals,
      symbol,
    });
  }
  if (index >= 0)
    add(
      BigInt(meta.postBalances[index]) -
        BigInt(meta.preBalances[index]) +
        (index === 0 ? BigInt(meta.fee) : 0n),
      SOL_CONSTANTS.ADDRESS,
      9,
      'SOL'
    );
  const changes = new Map<string, { raw: bigint; decimals: number }>();
  for (const [sign, balances] of [
    [-1n, meta.preTokenBalances],
    [1n, meta.postTokenBalances],
  ] as const) {
    for (const t of balances ?? []) {
      if (t.owner !== owner) continue;
      check(isAddress(t.mint) && /^\d+$/.test(t.uiTokenAmount.amount));
      const decimals = safe(t.uiTokenAmount.decimals);
      changes.set(t.mint, {
        raw: (changes.get(t.mint)?.raw ?? 0n) + sign * BigInt(t.uiTokenAmount.amount),
        decimals,
      });
    }
  }
  for (const [mint, { raw, decimals }] of changes)
    add(raw, mint, decimals, metadata(id, mint, decimals).symbol);
  if (inputs.length && !outputs.length) row.type = 'receive';
  if (outputs.length && !inputs.length) row.type = 'send';
  return row;
}
async function batches<A, B>(values: readonly A[], fn: (a: A) => Promise<B>) {
  const result: B[] = [];
  for (let i = 0; i < values.length; i += 3)
    result.push(...(await Promise.all(values.slice(i, i + 3).map(fn))));
  return result;
}
// Separate cursors because a signature need not occur in the owner's own stream.
export async function solanaHistory(
  id: SolanaNetworkId,
  owner: string,
  paging: SolanaPagingParams = {}
) {
  const rpc = directSolana(id).rpc;
  const limit = Math.min(25, Math.max(1, paging.limit ?? paging.pageSize ?? 10));
  const page = paging.pageToken ?? paging.before;
  const cursors: Record<string, string | null> = page?.startsWith('{') ? JSON.parse(page) : {};
  check(cursors && typeof cursors === 'object' && !Array.isArray(cursors));
  for (const [key, value] of Object.entries(cursors)) {
    check(
      isAddress(key) &&
        (value === null || value === '' || (typeof value === 'string' && !!signature(value)))
    );
  }
  const load = async (key: string) => {
    const cursor = cursors[key];
    if (cursor === null) return [];
    const before = cursor ?? (key === owner && page && !page.startsWith('{') ? page : undefined);
    return await rpc
      .getSignaturesForAddress(address(key), {
        before: before ? signature(before) : undefined,
        limit,
        commitment: 'confirmed',
      })
      .send();
  };
  // A closed account disappears from getTokenAccountsByOwner. The owner
  // stream still has transactions that created or closed it. Resolve the
  // indexed account keys before merging the independent paged streams.
  const [ownerRows, open] = await Promise.all([load(owner), positions(id, owner)]);
  const txBySignature = new Map<string, Promise<ParsedTx | null>>();
  function detail(sig: string) {
    let promise = txBySignature.get(sig);
    if (!promise) {
      promise = rpc
        .getTransaction(signature(sig), {
          encoding: 'jsonParsed',
          commitment: 'confirmed',
          maxSupportedTransactionVersion: 1,
        })
        .send() as unknown as Promise<ParsedTx | null>;
      txBySignature.set(sig, promise);
    }
    return promise;
  }
  const accounts = new Set<string>([...open.map((p) => p.account), ...Object.keys(cursors)]);
  const seenTx = await batches(ownerRows, (row) => detail(row.signature));
  for (const tx of seenTx) {
    if (!tx?.meta) continue;
    for (const delta of [
      ...(tx.meta.preTokenBalances ?? []),
      ...(tx.meta.postTokenBalances ?? []),
    ]) {
      if (delta.owner !== owner) continue;
      const key = tx.transaction.message.accountKeys[safe(delta.accountIndex)]?.pubkey;
      check(typeof key === 'string' && isAddress(key));
      accounts.add(key);
      // Remember a newly discovered closed account even when none of its
      // signatures fit in this page of the merged stream.
      if (!(key in cursors) && key !== owner) cursors[key] = '';
    }
  }
  accounts.delete(owner);
  const keys = [owner, ...accounts];
  const streams = [ownerRows, ...(await batches([...accounts], load))];
  const rows = Array.from(new Map(streams.flat().map((row) => [row.signature, row])).values());
  rows.sort((a, b) => Number(b.slot - a.slot));
  const selected = rows.slice(0, limit);
  const consumed = new Set(selected.map((x) => x.signature));
  streams.forEach((list, i) => {
    let count = 0;
    for (const r of list) {
      if (!consumed.has(r.signature)) break;
      count++;
      cursors[keys[i]] = r.signature;
    }
    if (count === list.length && count < limit) cursors[keys[i]] = null;
  });
  const transactions = await batches(selected, async (row) => {
    const tx = await detail(row.signature);
    return describe(
      id,
      owner,
      row.signature,
      tx as unknown as ParsedTx | null,
      !!row.err,
      Number(row.blockTime ?? tx?.blockTime ?? 0)
    );
  });
  const hasMore = !!selected.length && keys.some((k) => cursors[k] !== null);
  return { transactions, hasMore, oldestSignature: hasMore ? JSON.stringify(cursors) : null };
}

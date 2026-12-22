/**
 * Read only. Anchor IDL owned by SKRskrmtL83pcL4YqLWt6iPefDqwXQWHSw9S9vz94BZ
 * at 4aAEUKCcju9iAEAgdeaNz4RC7sCPv63q5g714nw4QY68, SHA256 of the inflated JSON
 * 6b5086f57a412d07ee5d9c839a7fc8723f592cc2bbc7771573133e68b411c843.
 * Verify each PDA independently. Amounts here are gross estimates from the
 * saved share price, not a withdrawal quote. No historical index is assumed.
 */
import { Buffer } from 'buffer';
import {
  address,
  getAddressDecoder,
  getAddressEncoder,
  getProgramDerivedAddress,
  getU64Decoder,
  getI64Decoder,
  getU128Decoder,
  type Address,
} from '@solana/kit';
import type { SkrPosition, SkrStakeResponse } from '../api/services/staking';
import { endpoints } from './endpoints';
import { snapshots } from './snapshots';
import { recordStake } from './skr-history';
import { directSolana } from './rpc';

const program = address('SKRskrmtL83pcL4YqLWt6iPefDqwXQWHSw9S9vz94BZ');
const mint = address('SKRbvo6Gf7GondiT3BbTfuRDPqLWei4j2Qy2NPGZhW3');
const tokenProgram = address('TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA');
const scale = 1_000_000_000n;
const enc = getAddressEncoder();
const key = getAddressDecoder(),
  u64 = getU64Decoder(),
  u128 = getU128Decoder(),
  i64 = getI64Decoder();
function check(value: unknown): asserts value {
  if (!value) throw Error('Unverified SKR stake record');
}
function record(
  value: { owner: string; executable: boolean; data: readonly [string, string] } | null,
  length: number,
  tag: string
) {
  check(value && value.owner === program && !value.executable && value.data[1] === 'base64');
  const raw = Buffer.from(value.data[0], 'base64');
  check(raw.length === length && raw.subarray(0, 8).toString('hex') === tag);
  return raw;
}
const pda = (label: string, ...keys: Address[]) =>
  getProgramDerivedAddress({
    programAddress: program,
    seeds: [Buffer.from(label, 'utf8'), ...keys.map((k) => enc.encode(k))],
  });
function seconds(n: bigint) {
  check(n >= 0n && n <= 8_640_000_000_000n);
  return Number(n);
}

export async function readSkrStake(owner: string): Promise<SkrStakeResponse> {
  const wallet = address(owner),
    rpc = directSolana('solana-mainnet').rpc;
  const version = endpoints.version(),
    generation = snapshots.generation();
  const clock = address('SysvarC1ock11111111111111111111111111111111');
  const [config, bump] = await pda('stake_config');
  const [vault] = await pda('stake_vault');
  const [accounts, tokens] = await Promise.all([
    rpc
      .getProgramAccounts(program, {
        commitment: 'confirmed',
        encoding: 'base64',
        withContext: true,
        filters: [
          { dataSize: 169n },
          { memcmp: { offset: 9n, bytes: config, encoding: 'base58' } },
          { memcmp: { offset: 41n, bytes: wallet, encoding: 'base58' } },
        ],
      })
      .send(),
    rpc
      .getTokenAccountsByOwner(
        wallet,
        { mint },
        { encoding: 'jsonParsed', commitment: 'confirmed' }
      )
      .send(),
  ]);
  check(accounts.value.length <= 49);
  const pools: Address[] = [];
  const positions = accounts.value.map(({ pubkey, account }) => {
    const bytes = record(account, 169, '6635a36b098a5799');
    const pool = key.decode(bytes, 73);
    check(!pools.includes(pool));
    pools.push(pool);
    return pubkey;
  });
  // Pin config, pools and positions to a single bank after discovery.
  const { value, context } = await rpc
    .getMultipleAccounts([config, ...pools, ...positions, clock], {
      encoding: 'base64',
      commitment: 'confirmed',
      minContextSlot: accounts.context.slot,
    })
    .send();
  check(value.length === 2 + positions.length * 2);
  const sys = value[value.length - 1];
  check(sys && !sys.executable && sys.owner === 'Sysvar1111111111111111111111111111111111111');
  const clockBytes = Buffer.from(sys.data[0], 'base64');
  check(clockBytes.length === 40 && u64.decode(clockBytes) === context.slot);
  const at = seconds(i64.decode(clockBytes, 32)) * 1000;
  const state = record(value[0], 193, 'ee972b030b973fb0');
  check(state[8] === bump && key.decode(state, 41) === mint && key.decode(state, 73) === vault);
  const cooldownSeconds = seconds(u64.decode(state, 113));
  const totalShares = u128.decode(state, 121),
    price = u128.decode(state, 137);
  check(price > 0n);
  const samples = new Map<
    string,
    { shares: string; basis: string; active: boolean; price: string; at: number; slot: number }
  >();
  const rows: SkrPosition[] = await Promise.all(
    positions.map(async (pubkey, i) => {
      const pool = pools[i],
        guardian = record(value[1 + i], 188, '85eeffd6d70bbd17');
      const [expectedPool, poolBump] = await pda('guardian_pool', config, key.decode(guardian, 40));
      const commissionBps = guardian.readUInt16LE(168);
      check(
        pool === expectedPool &&
          key.decode(guardian, 8) === config &&
          guardian[170] === poolBump &&
          guardian[171] <= 1 &&
          commissionBps <= 10_000
      );
      const active = guardian[171] === 1;
      const current = active ? price : u128.decode(guardian, 172);
      const stake = record(value[1 + pools.length + i], 169, '6635a36b098a5799');
      const [expected, userBump] = await pda('user_stake', config, wallet, pool);
      check(
        expected === pubkey &&
          stake[8] === userBump &&
          key.decode(stake, 9) === config &&
          key.decode(stake, 41) === wallet &&
          key.decode(stake, 73) === pool
      );
      const shares = u128.decode(stake, 105),
        basis = u128.decode(stake, 121);
      check(
        current > 0n && (!shares || basis > 0n) && current <= price && (!shares || basis <= current)
      );
      if (shares > 0n)
        samples.set(pubkey, {
          shares: String(shares),
          basis: String(basis),
          active,
          price: String(current),
          at,
          slot: Number(context.slot),
        });
      const amount = u64.decode(stake, 153);
      const expires = amount ? seconds(i64.decode(stake, 161) + BigInt(cooldownSeconds)) * 1000 : 0;
      return {
        address: pubkey,
        staked: String((shares * current) / scale),
        earned: String((shares * (current - basis)) / scale),
        guardian: { pool, name: null, commissionBps, active },
        stakedSince: null,
        history: [],
        unstaking: amount ? { amount: String(amount), withdrawableAt: expires } : null,
      };
    })
  );
  let liquid = 0n;
  const held = new Set<string>();
  for (const { account, pubkey } of tokens.value) {
    const data = account.data.parsed;
    check(
      !held.has(pubkey) &&
        account.owner === tokenProgram &&
        data.type === 'account' &&
        data.info.owner === wallet &&
        data.info.mint === mint &&
        Number(data.info.tokenAmount.decimals) === 6 &&
        /^\d{1,20}$/.test(data.info.tokenAmount.amount)
    );
    held.add(pubkey);
    liquid += BigInt(data.info.tokenAmount.amount);
  }
  check(version === endpoints.version());
  let completeRate = true;
  let historyAvailable = true,
    historySince: number | null = null,
    apy: number | null = null;
  for (const row of rows) {
    const input = samples.get(row.address);
    if (!input) continue;
    try {
      const saved = await recordStake(row, input, generation);
      historySince = historySince === null ? saved.since : Math.min(historySince, saved.since);
      row.history = saved.history;
      // A portfolio estimate requires a common observation window for every active position.
      if (!input.active || saved.apy === null || (apy !== null && saved.apy !== apy))
        completeRate = false;
      else apy = saved.apy;
    } catch {
      // Keep live holdings available when storage is locked or removed.
      historyAvailable = false;
    }
  }
  if (!historyAvailable || !completeRate) apy = null;
  check(version === endpoints.version() && generation === snapshots.generation());
  return {
    mint,
    decimals: 6,
    sharePrice: String(price),
    cooldownSeconds,
    apy,
    usdPrice: null,
    liquid: String(liquid),
    totalStaked: String((totalShares * price) / scale),
    historyAvailable,
    historySince,
    positions: rows.filter((row) => row.unstaking || BigInt(row.staked) > 0n),
  };
}

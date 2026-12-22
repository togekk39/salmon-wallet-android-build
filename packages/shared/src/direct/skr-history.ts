/**
 * Observations only, gross of commissions. A single RPC snapshot cannot
 * recover the exact distribution dates or reconstruct historical balances.
 * All dates come from the Clock sysvar in the same bank as the stake data.
 */
import { Buffer } from 'buffer';
import { sha256 } from '@noble/hashes/sha256';
import { snapshots } from './snapshots';
import type { SkrPosition } from '../api/services/staking';

type Sample = {
  slot: number;
  at: number;
  price: string;
  shares: string;
  basis: string;
  active: boolean;
};
const day = 86_400_000;
const positive = (text: unknown) => typeof text === 'string' && /^[1-9]\d{0,38}$/.test(text);
function check(ok: unknown): asserts ok {
  if (!ok) throw Error('SKR observations unavailable');
}
function validSample(s: Sample) {
  return (
    s &&
    Number.isSafeInteger(s.slot) &&
    s.slot > 0 &&
    Number.isSafeInteger(s.at) &&
    s.at > 0 &&
    positive(s.price) &&
    positive(s.shares) &&
    positive(s.basis) &&
    BigInt(s.basis) <= BigInt(s.price) &&
    typeof s.active === 'boolean'
  );
}
let writes = Promise.resolve();
export function recordStake(row: SkrPosition, sample: Sample, generation: number) {
  const op = writes.then(async () => {
    check(validSample(sample) && generation === snapshots.generation());
    const key =
      'balance_' + Buffer.from(sha256(Buffer.from('skr-v1:' + row.address))).toString('hex');
    const raw = await snapshots.read(key, generation);
    const list: Sample[] = raw === null ? [] : JSON.parse(raw);
    check(Array.isArray(list) && list.length <= 32);
    let last: Sample | undefined;
    for (const s of list) {
      check(validSample(s) && (!last || (s.slot > last.slot && s.at > last.at)));
      last = s;
    }
    if (last) {
      check(sample.slot >= last.slot && sample.at >= last.at);
      check(sample.slot > last.slot || JSON.stringify(sample) === JSON.stringify(last));
      // Keep the initial observation and the last close in a UTC day.
      if (
        sample.at === last.at ||
        (list.length > 1 && Math.floor(last.at / day) === Math.floor(sample.at / day))
      )
        list.pop();
    }
    list.push(sample);
    while (list.length > 32 || (list.length > 1 && sample.at - list[0].at > 32 * day)) list.shift();
    check(generation === snapshots.generation());
    await snapshots.write(key, JSON.stringify(list), generation);
    check(generation === snapshots.generation());
    const history: SkrPosition['history'] = [];
    let start = sample;
    for (let i = list.length - 1; i > 0; i--) {
      const current = list[i],
        previous = list[i - 1];
      // Never classify a deposit, a change of basis, a withdrawal, or an
      // inactive guardian as a distribution. Restart at the discontinuity.
      if (
        !current.active ||
        !previous.active ||
        current.basis !== previous.basis ||
        current.shares !== previous.shares ||
        BigInt(previous.price) > BigInt(current.price)
      )
        break;
      const gained =
        (BigInt(current.shares) * (BigInt(current.price) - BigInt(previous.price))) /
        1_000_000_000n;
      if (gained > 0n) history.push({ at: current.at, earned: String(gained) });
      start = previous;
    }
    const elapsed = sample.at - start.at;
    const rate =
      elapsed >= 7 * day && list.length >= 2
        ? Math.expm1((Math.log(Number(sample.price) / Number(start.price)) * 365 * day) / elapsed)
        : null;
    return {
      history,
      since: start.at,
      apy: rate !== null && Number.isFinite(rate) && rate >= 0 ? rate : null,
    };
  });
  writes = op.then(
    () => undefined,
    () => undefined
  );
  return op;
}

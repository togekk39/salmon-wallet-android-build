/**
 * Staking reads (specs 038/039; backend specs 020/021). Read-only: neither
 * endpoint builds a transaction. Amounts arrive as base-unit strings.
 */
import { readSkrStake } from '../../direct/skr';
import { address, isAddress } from '@solana/kit';
import { directSolana } from '../../direct/rpc';
import { optionalPrices } from '../../direct/market';
import type { SolanaBalanceItem } from '../../types/transfer';

export type StakeState = 'activating' | 'active' | 'deactivating' | 'inactive';

/** One SOL stake account the wallet manages. */
export interface StakeAccount {
  address: string;
  /** Everything the account holds, in lamports. */
  lamports: string;
  /** What is delegated, in lamports; null when never delegated. */
  delegatedLamports: string | null;
  voter: string | null;
  /** What the validator published on chain, if anything. */
  validator: { name: string; iconUrl: string | null } | null;
  activationEpoch: number | null;
  deactivationEpoch: number | null;
  state: StakeState;
  /** Newest first. */
  rewards: { epoch: number; lamports: string; postBalance: string }[];
}

export interface StakeAccountsResponse {
  epoch: number;
  /** USD per SOL, or null when no quote could be had. */
  usdPrice: number | null;
  /** The staked token's logo, from the backend's token catalog; absent from an older backend. */
  logo?: string | null;
  data: StakeAccount[];
}

/** One SKR staking position. */
export interface SkrPosition {
  address: string;
  staked: string;
  earned: string;
  guardian: {
    pool: string;
    name: string | null;
    commissionBps: number | null;
    active: boolean | null;
  };
  unstaking: { amount: string; withdrawableAt: number } | null;
  /** Epoch ms of the position's oldest known transaction, or null. */
  stakedSince: number | null;
  /** Newest first; `at` in epoch ms. */
  history: { at: number; earned: string }[];
}

export interface SkrStakeResponse {
  mint: string;
  decimals: number;
  sharePrice: string;
  cooldownSeconds: number;
  /** Annual rate as a fraction (0.151 = 15.1%), or null until a week of records. */
  apy: number | null;
  /** USD per SKR, or null. */
  usdPrice: number | null;
  /** The staked token's logo, from the backend's token catalog; absent from an older backend. */
  logo?: string | null;
  /** SKR outside staking, in base units. */
  liquid: string;
  /** Everything staked in the program, base units; absent from an older backend. */
  totalStaked?: string;
  /** The SKR payout schedule on chain, epoch ms; absent from an older backend. */
  payouts?: { intervalSeconds: number; lastAt: number; nextAt: number } | null;
  /** The first share-price record the history counts from, epoch ms. */
  historySince?: number | null;
  /** False when the backend could not read the history; absent from an older backend. */
  historyAvailable?: boolean;
  positions: SkrPosition[];
}

export async function getStakeAccounts(
  networkId: string,
  owner: string
): Promise<StakeAccountsResponse> {
  if (
    networkId !== 'solana-mainnet' &&
    networkId !== 'solana-devnet' &&
    networkId !== 'solana-testnet' &&
    networkId !== 'solana-localnet'
  )
    throw Error('Unsupported network');
  const rpc = directSolana(networkId).rpc;
  const stake = address('Stake11111111111111111111111111111111111111');
  const wallet = address(owner);
  // StakeStateV2 has a 4-byte discriminant, 8 bytes rent-exempt reserve and
  // 32 bytes authorized staker before the withdraw authority. Do not count
  // assets a wallet can only delegate on behalf of a different withdrawer.
  const records = await rpc
    .getProgramAccounts(stake, {
      commitment: 'confirmed',
      encoding: 'jsonParsed',
      filters: [{ dataSize: 200n }, { memcmp: { offset: 44n, bytes: wallet, encoding: 'base58' } }],
    })
    .send();
  const epoch = Number((await rpc.getEpochInfo({ commitment: 'confirmed' }).send()).epoch);
  if (!Number.isSafeInteger(epoch) || epoch < 0) throw Error('Invalid epoch');
  function amount(value: unknown) {
    if (!/^\d+$/.test(String(value)) || BigInt(String(value)) > 18446744073709551615n)
      throw Error('Invalid stake');
    return String(value);
  }
  function at(value: unknown) {
    if (amount(value) === '18446744073709551615') return null;
    const n = Number(value);
    if (!Number.isSafeInteger(n)) throw Error('Invalid epoch');
    return n;
  }
  const data: StakeAccount[] = records.map(({ pubkey, account }) => {
    if (!('parsed' in account.data)) throw Error('Invalid stake encoding');
    const parsed = account.data.parsed as {
      type: string;
      info: {
        meta: { authorized: { withdrawer: string } };
        stake?: {
          delegation: {
            voter: string;
            stake: string;
            activationEpoch: string;
            deactivationEpoch: string;
          };
        };
      };
    };
    const d = parsed.info.stake?.delegation;
    if (
      !isAddress(pubkey) ||
      account.owner !== stake ||
      parsed.info.meta.authorized.withdrawer !== owner ||
      (parsed.type !== 'initialized' && parsed.type !== 'delegated') ||
      (parsed.type === 'delegated' && (!d || !isAddress(d.voter)))
    )
      throw Error('Invalid stake account');
    const activationEpoch = d ? at(d.activationEpoch) : null,
      deactivationEpoch = d ? at(d.deactivationEpoch) : null;
    // Epoch boundary view. A delegation may need more than one epoch to
    // finish warmup or cooldown. This summary never authorizes withdrawals.
    const state: StakeState = !d
      ? 'inactive'
      : deactivationEpoch !== null
        ? deactivationEpoch < epoch
          ? 'inactive'
          : 'deactivating'
        : activationEpoch !== null && activationEpoch >= epoch
          ? 'activating'
          : 'active';
    return {
      address: pubkey,
      lamports: amount(account.lamports),
      delegatedLamports: d ? amount(d.stake) : null,
      voter: d?.voter ?? null,
      validator: null,
      activationEpoch,
      deactivationEpoch,
      state,
      rewards: [],
    };
  });
  if (data.length && epoch > 0) {
    for (let i = 0; i < data.length; i += 100) {
      const group = data.slice(i, i + 100);
      try {
        const rewards = await rpc
          .getInflationReward(
            group.map((r) => address(r.address)),
            { commitment: 'confirmed', epoch: BigInt(epoch - 1) }
          )
          .send();
        rewards.forEach((r, n) => {
          if (!r || Number(r.epoch) !== epoch - 1 || !group[n]) return;
          group[n].rewards.push({
            epoch: epoch - 1,
            lamports: amount(r.amount),
            postBalance: amount(r.postBalance),
          });
        });
      } catch {
        // Pruned rewards do not invalidate the current principal.
        console.warn('Stake reward history unavailable');
        break;
      }
    }
  }
  const sol: SolanaBalanceItem = {
    coingeckoId: 'solana',
    symbol: 'SOL',
    name: 'Solana',
    amount: 1e9,
    uiAmount: 1,
    decimals: 9,
  };
  const usdPrice = data.length ? ((await optionalPrices(networkId, [sol]))[0].price ?? null) : null;
  return { epoch, data, usdPrice };
}

/** SKR staking exists on mainnet only. */
export const getSkrStake = readSkrStake;

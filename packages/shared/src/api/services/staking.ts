/**
 * Staking reads (specs 038/039; backend specs 020/021). Read-only: neither
 * endpoint builds a transaction. Amounts arrive as base-unit strings.
 */
import { readSkrStake } from '../../direct/skr';
import { address, isAddress } from '@solana/kit';
import { directSolana } from '../../direct/rpc';
import { optionalPrices } from '../../direct/market';
import type { SolanaBalanceItem } from '../../types/transfer';

import type { SkrStakeResponse, StakeAccount, StakeAccountsResponse, StakeState } from '../../types';

export type {
  SkrPosition,
  SkrStakeResponse,
  StakeAccount,
  StakeAccountsResponse,
  StakeState,
} from '../../types';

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

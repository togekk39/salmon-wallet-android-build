import { localWhirlpool } from '../../direct/whirlpool';
import { endpoints } from '../../direct/endpoints';
import { isAddress } from '@solana/kit';
import type { PowerupBuildEnvelope, PowerupFeeLine } from '../backend/types';

export interface SwapBuildLeg {
  mint: string;
  /** Base units, as a string. */
  amount: string;
  /** Must equal the wallet's own decimals for the mint, or the build is refused. */
  decimals?: number;
  symbol?: string;
  name?: string;
  logo?: string;
}

export interface SwapRouteLeg {
  label: string;
  percent: number;
}

/** The fee lines as the swap route states them: the generic line plus the rate. */
export interface SwapFeeLine extends PowerupFeeLine {
  bps: number;
  decimals?: number;
  symbol?: string;
}

export interface SwapBuildEnvelope extends Omit<
  PowerupBuildEnvelope,
  'salmonFee' | 'routeFee' | 'contributor'
> {
  providerRequestId: string | null;
  input: SwapBuildLeg;
  output: SwapBuildLeg & { minAmount: string };
  route: SwapRouteLeg[];
  slippageBps: number;
  /** Not shown: the review computes these from the wallet's own prices. */
  priceImpactPct: number | null;
  inUsdValue: number | null;
  outUsdValue: number | null;
  salmonFee: SwapFeeLine | null;
  /** The provider's own fee when it reports one. */
  routeFee: { bps?: number } | null;
  contributor?: PowerupBuildEnvelope['contributor'];
}

export interface SwapBuildParams {
  inputMint: string;
  outputMint: string;
  publicKey: string;
  /** Human-readable input amount, checked against the on-chain SPL mint decimals. */
  uiAmount: string;
  slippageBps?: number;
}

// Untrusted quotes carry no authority to return a signable transaction.
export interface SwapProvider {
  quoteExactIn(
    input: string,
    output: string,
    units: bigint,
    bps: number
  ): Promise<{ out: bigint; minimum: bigint }>;
}
export const jupiterQuotes: SwapProvider = {
  async quoteExactIn(input, output, units, bps) {
    if (
      endpoints.optional?.prices !== 'jupiter' ||
      !isAddress(input) ||
      !isAddress(output) ||
      input === output ||
      units <= 0n ||
      units > 18446744073709551615n ||
      !Number.isInteger(bps) ||
      bps < 0 ||
      bps > 500
    )
      throw new Error('Swap quote not permitted');
    const url = `https://api.jup.ag/swap/v2/order?inputMint=${input}&outputMint=${output}&amount=${units}&slippageBps=${bps}`;
    const q = JSON.parse(await endpoints.request(url, {}, [endpoints.signal], 5000));
    if (
      q.inputMint !== input ||
      q.outputMint !== output ||
      q.inAmount !== String(units) ||
      q.slippageBps !== bps ||
      !/^\d{1,20}$/.test(q.outAmount) ||
      !/^\d{1,20}$/.test(q.otherAmountThreshold)
    )
      throw new Error('Unexpected swap quote');
    const out = BigInt(q.outAmount),
      minimum = BigInt(q.otherAmountThreshold);
    if (minimum <= 0n || minimum > out || minimum < (out * BigInt(10000 - bps)) / 10000n)
      throw new Error('Unsafe minimum');
    return { out, minimum };
  },
};
export async function buildSwap(
  networkId: string,
  params: SwapBuildParams
): Promise<SwapBuildEnvelope> {
  if (networkId !== 'solana-mainnet' || endpoints.optional?.swaps !== true)
    throw Error('Swap not enabled');
  return localWhirlpool(params);
}

export type BuildSwapFn = typeof buildSwap;

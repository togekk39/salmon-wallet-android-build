import { address, isAddress } from '@solana/kit';
import { fetchMint, TOKEN_2022_PROGRAM_ADDRESS } from '@solana-program/token-2022';
import { directSolana } from '../../direct/rpc';
import { metadata, SPL } from '../../direct/solana';
import { USDC_MINT_BY_NETWORK } from '../../blockchain/solana/known-mints';
import type { SolanaNetworkId } from '../../types/blockchain';
import type { TokenMetadata } from '../../types/token';

/**
 * Canonical fungible-token shape emitted by salmon-api
 * (`solana-ft-batch-resource`).
 */
interface BackendToken {
  symbol: string;
  name: string;
  decimals: number;
  logo?: string | null;
  address?: string;
  chainId?: number;
  coingeckoId?: string | null;
  tags?: string[];
  /** `false` = a Token-2022 mint with a transfer fee/hook the router cannot trade. */
  // Defensive: legacy responses occasionally surfaced these fields. Accepted
  // here so the normalizer covers both paths without runtime branching.
  icon?: string;
  id?: string;
}

// ============================================================================
export function normalizeBackendTokens(tokens: BackendToken[]): TokenMetadata[] {
  return tokens.map((token) => ({
    symbol: token.symbol,
    name: token.name,
    decimals: token.decimals,
    logo: token.logo ?? token.icon ?? undefined,
    address: token.address || token.id || '',
    chainId: token.chainId,
    coingeckoId: token.coingeckoId ?? undefined,
    tags: token.tags || [],
    // Older backends do not send it; absent means tradeable.
  }));
}

// ============================================================================
// Token list functions
// ============================================================================

/**
 * Get the deduplicated verified token list.
 *
 * Deduplication prioritizes verified > community > unknown when the
 * backend list contains multiple tokens with the same symbol.
 *
 * @param networkId - Network identifier
 */
export async function getTokenList(
  networkId: SolanaNetworkId = 'solana-mainnet'
): Promise<TokenMetadata[]> {
  const mint = USDC_MINT_BY_NETWORK[networkId];
  return mint ? [{ address: mint, decimals: 6, ...metadata(networkId, mint, 6) }] : [];
}
export async function searchTokens(
  query: string,
  networkId: SolanaNetworkId = 'solana-mainnet'
): Promise<TokenMetadata[]> {
  const text = query.trim();
  if (!isAddress(text))
    return (await getTokenList(networkId)).filter((t) =>
      t.symbol.toLowerCase().includes(text.toLowerCase())
    );
  const mint = await fetchMint(directSolana(networkId).rpc, address(text));
  if (mint.programAddress !== TOKEN_2022_PROGRAM_ADDRESS && mint.programAddress !== SPL)
    throw new Error('Unknown token program');
  return [
    {
      address: text,
      decimals: mint.data.decimals,
      ...metadata(networkId, text, mint.data.decimals),
    },
  ];
}

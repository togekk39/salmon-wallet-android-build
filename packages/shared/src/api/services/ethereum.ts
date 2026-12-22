// EVM indexing is not enabled by the local Solana/Bitcoin catalog.
import { get } from '../client';
import { lookupCoingeckoId } from '../../utils/tokens';
import { removeDecimals } from '../../utils/decimals';
import type { AlchemyTokenMetadata, DetectedERC20Token } from '../../types';

// Re-export types for backwards compatibility
export type { AlchemyTokenBalance, AlchemyTokenMetadata, DetectedERC20Token } from '../../types';

/**
 * Response from Ethplorer API (free public API)
 */
export async function getERC20TokenBalances(
  _address: string,
  _networkId?: string
): Promise<DetectedERC20Token[]> {
  throw new Error('Ethereum indexing is unavailable in direct RPC mode');
}
import type {
  EthereumBalanceItem,
  EthereumAccountApiFunctions,
  AccountTransactionListResponse,
} from '../../types';

const fetchEthereumAccountBalance: EthereumAccountApiFunctions['fetchBalance'] = async (
  networkId,
  address
) => {
  const data = await get<EthereumBalanceItem[]>(`/v1/${networkId}/account/${address}/balance`, {
    params: { include: 'logo' },
  });

  return data.map((token) => ({
    ...token,
    uiAmount: removeDecimals(token.amount, token.decimals),
  }));
};

const fetchEthereumAccountRecentTransactions: EthereumAccountApiFunctions['fetchRecentTransactions'] =
  async (networkId, address, paging?) => {
    const { nextPageToken, pageSize } = paging || {};
    const params: Record<string, string | number> = {};
    if (nextPageToken) params.pageToken = nextPageToken;
    if (pageSize) params.pageSize = pageSize;

    return get<AccountTransactionListResponse>(`/v1/${networkId}/account/${address}/transactions`, {
      params,
    });
  };

export const ethereumApiFunctions: EthereumAccountApiFunctions = {
  fetchBalance: fetchEthereumAccountBalance,
  fetchRecentTransactions: fetchEthereumAccountRecentTransactions,
};

// ============================================================================
// Token Metadata Functions
// ============================================================================

/**
 * Get token metadata for multiple addresses
 *
 * Fetches token name, symbol, decimals, and logo for multiple tokens.
 * Uses batch requests when possible for efficiency.
 *
 * @param addresses - Array of token contract addresses
 * @param networkId - Network identifier
 * @returns Map of address to metadata
 */
export async function getTokenMetadataBatch(
  addresses: string[],
  networkId: string = 'ethereum-mainnet'
): Promise<Map<string, AlchemyTokenMetadata>> {
  const metadataMap = new Map<string, AlchemyTokenMetadata>();

  if (addresses.length === 0) {
    return metadataMap;
  }

  try {
    // Forward-compat: salmon-api does not yet serve
    // `/v1/<networkId>/tokens/metadata`. Until it does, this call 404s and the
    // catch returns the empty map, letting callers fall back to on-chain reads.
    const response = await get<Array<{ address: string } & AlchemyTokenMetadata>>(
      `/v1/${networkId}/tokens/metadata`,
      { params: { addresses: addresses.join(',') } }
    );

    response.forEach((token) => {
      metadataMap.set(token.address.toLowerCase(), {
        name: token.name,
        symbol: token.symbol,
        decimals: token.decimals,
        logo: token.logo,
      });
    });
  } catch {
    // Metadata endpoint not available, tokens will use on-chain fallback
    console.debug('[ethereum-api] Token metadata batch endpoint not available');
  }

  return metadataMap;
}

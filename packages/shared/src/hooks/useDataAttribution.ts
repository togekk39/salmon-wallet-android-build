import { useSyncExternalStore } from 'react';
import { endpoints } from '../direct/endpoints';
import type { DataAttribution } from '../types/blockchain';

export function useDataAttribution(networkId?: string | null): DataAttribution | null {
  useSyncExternalStore(endpoints.subscribe, endpoints.version);
  if (!networkId?.endsWith('-mainnet')) return null;
  const provider = endpoints.optional?.prices;
  if (provider === 'coingecko')
    return { text: 'Data provided by CoinGecko', url: 'https://www.coingecko.com/en/api' };
  if (provider === 'jupiter' && networkId === 'solana-mainnet')
    return { text: 'Data provided by Jupiter', url: 'https://jup.ag/' };
  return null;
}

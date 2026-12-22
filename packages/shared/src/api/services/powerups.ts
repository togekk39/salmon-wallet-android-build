import { endpoints } from '../../direct/endpoints';
import { SOLANA_NETWORKS } from '../../blockchain/solana/networks';

/** One entry as the backend sends it, before the client's fail-closed parse. */
export interface PowerupAvailabilityEntry {
  id: string;
  enabled: boolean;
  reason?: string;
  /** The routing provider the row chose, when the capability has one. */
  provider?: string;
}

export async function getPowerupAvailability(networkId: string): Promise<unknown> {
  // Only flows built on this device are eligible.
  const entries: PowerupAvailabilityEntry[] = ['memo', 'payments'].map((id) => ({
    id,
    enabled:
      !!SOLANA_NETWORKS[networkId] &&
      networkId !== 'solana-testnet' &&
      networkId !== 'solana-localnet',
  }));
  if (networkId === 'solana-mainnet') entries.push({ id: 'skr', enabled: true });
  if (networkId === 'solana-mainnet' && endpoints.optional?.swaps === true)
    entries.push({ id: 'swap', enabled: true, provider: 'jupiter' });
  return entries;
}

import { endpoints } from '../../direct/endpoints';
import { SOLANA_NETWORKS } from '../../blockchain/solana/networks';
import { BITCOIN_NETWORKS } from '../../blockchain/bitcoin/networks';
import type { NetworkCatalogEntry } from '../../types/blockchain';

/** Device-owned catalogue. RPC credentials never become account metadata. */
export async function getNetworks(): Promise<NetworkCatalogEntry[]> {
  const overview = { active: true, features: { send: true, receive: true, list_tokens: true } };
  const sections = {
    overview,
    token_detail: overview,
    collectibles: { active: false },
    exchange: { active: false },
    transactions: { active: true },
  };
  return [
    ...Object.values(SOLANA_NETWORKS)
      .filter((n) => n.id !== 'solana-localnet' || endpoints.list(n.id).length)
      .map((n): NetworkCatalogEntry => ({
        id: n.id,
        blockchain: 'solana',
        name: n.name,
        config: { ...n.config },
        environment:
          n.id === 'solana-mainnet'
            ? 'mainnet'
            : n.id === 'solana-testnet' || n.id === 'solana-localnet'
              ? 'testnet'
              : 'devnet',
        enabled: true,
        sections: { ...sections, collectibles: { active: true } },
      })),
    ...Object.values(BITCOIN_NETWORKS)
      .filter((n) => n.id !== 'bitcoin-regtest' || endpoints.list(n.id).length)
      .map((n): NetworkCatalogEntry => ({
        id: n.id,
        blockchain: 'bitcoin',
        name: n.name,
        config: {},
        environment: n.environment!,
        enabled: true,
        sections,
      })),
  ];
}

export async function getNetwork(id: string): Promise<NetworkCatalogEntry | undefined> {
  const networks = await getNetworks();
  return networks.find((network) => network.id === id);
}

export async function getEnabledNetworkIds(): Promise<string[]> {
  const networks = await getNetworks();
  return networks.filter((network) => network.enabled).map((network) => network.id);
}

export async function isBackendNetworkEnabled(networkId: string): Promise<boolean> {
  const network = await getNetwork(networkId);
  return network?.enabled ?? false;
}

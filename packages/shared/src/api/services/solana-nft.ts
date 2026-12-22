import { address } from '@solana/kit';
import { collectibles } from '../../direct/collectibles';
import type { Nft } from '../../types/nft';

export interface SolanaNftPageWalk {
  nfts: Nft[];
  partial: boolean;
  hiddenSpam: number;
}
export async function getSolanaNfts(
  networkId: string,
  publicKey: string,
  _noCache: boolean,
  _opts: { includeSpam?: boolean } = {}
): Promise<SolanaNftPageWalk> {
  if (
    networkId !== 'solana-mainnet' &&
    networkId !== 'solana-testnet' &&
    networkId !== 'solana-localnet' &&
    networkId !== 'solana-devnet'
  )
    throw Error('Unsupported network');
  return collectibles(networkId, address(publicKey));
}

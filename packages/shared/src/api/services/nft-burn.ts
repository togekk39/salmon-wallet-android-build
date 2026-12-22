import { address } from '@solana/kit';
import { prepareCollectible } from '../../direct/collectibles';
import type { SolanaNetworkId } from '../../types/blockchain';
import type {
  BurnNftParams,
  PreparedNftTransactionResponse as TransactionResponse,
} from '../../types';

export async function createBurnTransaction(
  params: BurnNftParams,
  networkId: SolanaNetworkId = 'solana-mainnet'
): Promise<TransactionResponse> {
  return prepareCollectible(networkId, address(params.ownerAddress), address(params.mintAddress));
}

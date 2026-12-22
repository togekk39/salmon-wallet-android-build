import { address } from '@solana/kit';
import { prepareCollectible } from '../../direct/collectibles';
import type { SolanaNetworkId } from '../../types/blockchain';
import type { PreparedNftTransactionResponse as TransactionResponse } from '../../types/nft';

export interface TransferNftParams {
  /** Mint address of the NFT being sent. */
  mintAddress: string;
  /** Current owner's address. Signs and pays the fee. */
  ownerAddress: string;
  /** Recipient wallet address. */
  destinationAddress: string;
}

export async function createNftTransferTransaction(
  params: TransferNftParams,
  networkId: SolanaNetworkId = 'solana-mainnet'
): Promise<TransactionResponse> {
  return prepareCollectible(
    networkId,
    address(params.ownerAddress),
    address(params.mintAddress),
    address(params.destinationAddress)
  );
}

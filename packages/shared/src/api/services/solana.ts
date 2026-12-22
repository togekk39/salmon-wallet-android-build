import { getSolanaNfts } from './solana-nft';
import { solanaBalances, solanaHistory } from '../../direct/solana';
import type { SolanaAccountApiFunctions } from '../../types/transfer';
export type {
  SolanaTokenTransfer,
  SolanaNativeTransfer,
  SolanaAccountData,
  SolanaInstruction,
  SolanaTransactionStatus,
  SolanaTransactionType,
  SolanaTransaction,
  SolanaPagingParams,
  SolanaTransactionsResponse,
} from '../../types/transaction';
export const getSolanaTransactions = solanaHistory;
export const fetchSolanaAccountBalance = solanaBalances;
export const solanaApiFunctions: SolanaAccountApiFunctions = {
  fetchBalance: fetchSolanaAccountBalance,
  fetchTransactions: getSolanaTransactions,
  // The avatar picker and SolanaReadAccount.getAllNfts want a plain list; the
  // partial flag is only meaningful where it can be shown.
  fetchNfts: async (networkId, publicKey, noCache, opts) =>
    (await getSolanaNfts(networkId, publicKey, noCache ?? false, opts ?? {})).nfts,
};

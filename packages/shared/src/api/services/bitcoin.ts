import type {
  BitcoinAccountApiFunctions,
  FetchBitcoinBalanceFn,
  FetchBitcoinRecentTransactionsFn,
  FetchUtxosFn,
  FetchTransactionHexFn,
  BroadcastTransactionFn,
} from '../../types/transfer';
import { optionalPrices } from '../../direct/market';
import { bitcoinProvider } from '../../direct/bitcoin';
import { ApiError } from '../client';
export const fetchUtxos: FetchUtxosFn = (id, owner) => bitcoinProvider(id).utxos(owner);
export const fetchTransactionHex: FetchTransactionHexFn = async (id, txid) => {
  try {
    return await bitcoinProvider(id).hex(txid);
  } catch {
    throw new ApiError('transaction.errors.inputUnavailable', 0, 'TX_HEX_UNAVAILABLE');
  }
};
export const broadcastTransaction: BroadcastTransactionFn = async (id, _owner, raw) => {
  try {
    return { txId: await bitcoinProvider(id).broadcast(raw), success: true };
  } catch {
    throw new ApiError('transaction.errors.broadcastUnknown', 0, 'BROADCAST_OUTCOME_UNKNOWN');
  }
};
export const fetchBitcoinAccountBalance: FetchBitcoinBalanceFn = async (id, owner) => {
  const amount = (await fetchUtxos(id, owner)).reduce((n, u) => n + u.satoshis, 0);
  if (!Number.isSafeInteger(amount) || amount > 2100000000000000)
    throw new Error('Invalid BTC balance');
  return optionalPrices(id, [
    {
      amount,
      decimals: 8,
      uiAmount: amount / 1e8,
      symbol: 'BTC',
      name: 'Bitcoin',
      coingeckoId: 'bitcoin',
    },
  ]);
};
export const fetchBitcoinAccountRecentTransactions: FetchBitcoinRecentTransactionsFn = (
  id,
  owner,
  paging
) => bitcoinProvider(id).history(owner, paging);
export const bitcoinApiFunctions: BitcoinAccountApiFunctions = {
  fetchBalance: fetchBitcoinAccountBalance,
  fetchRecentTransactions: fetchBitcoinAccountRecentTransactions,
  fetchUtxos,
  fetchTransactionHex,
  broadcastTransaction,
};

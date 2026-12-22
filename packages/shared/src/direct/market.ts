import { endpoints } from './endpoints';
import { USDC_MINT_BY_NETWORK } from '../blockchain/solana/known-mints';
import { SOL_CONSTANTS } from '../utils/balance';
import type { SolanaBalanceItem, BitcoinBalanceItem } from '../types/transfer';

type Prices = Record<string, number>;
export interface PriceProvider {
  read(signal: AbortSignal): Promise<Prices>;
}
// Query a constant public list. Never include a wallet, holdings, or a user-entered mint.
const coingecko: PriceProvider = {
  async read(signal) {
    const ids = ['solana', 'bitcoin', 'usd-coin'];
    const response = JSON.parse(
      await endpoints.request(
        'https://api.coingecko.com/api/v3/simple/price?ids=' + ids.join(',') + '&vs_currencies=usd',
        {},
        [signal],
        2000
      )
    );
    return Object.fromEntries(ids.map((id) => [id, response[id]?.usd]));
  },
};
const jupiter: PriceProvider = {
  async read(signal) {
    const sol = SOL_CONSTANTS.ADDRESS,
      usdc = USDC_MINT_BY_NETWORK['solana-mainnet']!;
    const response = JSON.parse(
      await endpoints.request(
        'https://api.jup.ag/price/v3?ids=' + sol + ',' + usdc,
        {},
        [signal],
        2000
      )
    );
    return { solana: response[sol]?.usdPrice, 'usd-coin': response[usdc]?.usdPrice };
  },
};
const sources = { coingecko, jupiter };
let cache: { revision: number; until: number; prices: Promise<Prices> } | undefined;
export async function optionalPrices<T extends SolanaBalanceItem | BitcoinBalanceItem>(
  chain: string,
  items: T[]
): Promise<T[]> {
  const selection = endpoints.optional?.prices;
  if (!selection || selection === 'off' || !chain.endsWith('-mainnet')) return items;
  const revision = endpoints.version();
  if (!cache || cache.revision !== revision || cache.until <= Date.now()) {
    cache = {
      revision,
      until: Date.now() + 60000,
      prices: sources[selection].read(endpoints.signal),
    };
  }
  try {
    const values = await cache.prices;
    if (revision !== endpoints.version()) return items;
    return items.map((item) => {
      const price = item.coingeckoId ? values[item.coingeckoId] : undefined;
      if (typeof price !== 'number' || !Number.isFinite(price) || price <= 0) return item;
      const usdBalance = Number(item.uiAmount) * price;
      return Number.isFinite(usdBalance) ? { ...item, price, usdBalance } : item;
    });
  } catch {
    // Keep raw units, leave fiat amounts absent. Failure is cached for rate limiting.
    return items;
  }
}

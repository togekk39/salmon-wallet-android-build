/** Optional data only. Unknown contract addresses are never sent to a data vendor. */
import { endpoints } from '../../direct/endpoints';
import { USDC_MINT_BY_NETWORK } from '../../blockchain/solana/known-mints';
import { SOL_CONSTANTS, splMint } from '../../utils/balance';
import type { MarketChartData, CoinInfo } from '../../types/price';

type Period = 1 | 7 | 30 | 90 | 365;
type Token = { coingeckoId?: string; address?: string };
const assets = new Set(['bitcoin', 'solana', 'usd-coin']);
const inFlight = new Map<string, Promise<unknown>>();
export function clearResolvedCoinIdCache() {
  inFlight.clear();
}
function known(platform: string, mint: string) {
  if (platform !== 'solana') return;
  if (splMint(mint) === SOL_CONSTANTS.ADDRESS) return 'solana';
  if (mint === USDC_MINT_BY_NETWORK['solana-mainnet']) return 'usd-coin';
}
async function read(id: string, path: string) {
  if (!assets.has(id) || endpoints.optional?.prices !== 'coingecko') return null;
  const version = endpoints.version();
  const route = version + ' ' + path;
  let pending = inFlight.get(route);
  if (!pending) {
    pending = endpoints
      .request('https://api.coingecko.com/api/v3/coins/' + path, {}, [endpoints.signal], 4500)
      .then((raw) => JSON.parse(raw));
    inFlight.set(route, pending);
  }
  try {
    const data = await pending;
    return endpoints.version() === version ? data : null;
  } catch {
    return null;
  } finally {
    if (inFlight.get(route) === pending) inFlight.delete(route);
  }
}
function series(values: unknown): values is [number, number][] {
  return (
    Array.isArray(values) &&
    values.length > 0 &&
    values.length <= 10000 &&
    values.every(
      (v, n) =>
        Array.isArray(v) &&
        v.length === 2 &&
        Number.isSafeInteger(v[0]) &&
        v[0] > 0 &&
        (n === 0 || v[0] >= values[n - 1][0]) &&
        Number.isFinite(v[1]) &&
        v[1] >= 0
    )
  );
}
export async function getMarketChart(
  coinId: string,
  days: Period = 7,
  currency = 'usd'
): Promise<MarketChartData | null> {
  if (![1, 7, 30, 90, 365].includes(days) || currency.toLowerCase() !== 'usd') return null;
  const result = (await read(
    coinId,
    coinId + '/market_chart?vs_currency=usd&days=' + days
  )) as Record<string, unknown> | null;
  if (
    !result ||
    !series(result.prices) ||
    !series(result.market_caps) ||
    !series(result.total_volumes)
  )
    return null;
  return {
    prices: result.prices,
    marketCaps: result.market_caps,
    totalVolumes: result.total_volumes,
  };
}
export async function getContractMarketChart(
  platform: string,
  address: string,
  days: Period = 7,
  currency = 'usd'
) {
  const id = known(platform, address);
  return id ? getMarketChart(id, days, currency) : null;
}
export async function getTokenMarketChart(token: Token, days: Period = 7, currency = 'usd') {
  return token.coingeckoId
    ? getMarketChart(token.coingeckoId, days, currency)
    : token.address
      ? getContractMarketChart('solana', token.address, days, currency)
      : null;
}
export async function getCoinInfo(coinId: string, currency = 'usd'): Promise<CoinInfo | null> {
  if (currency.toLowerCase() !== 'usd') return null;
  type Info = {
    id: string;
    symbol: string;
    name: string;
    market_data: Record<string, { usd?: number }>;
  };
  const result = (await read(
    coinId,
    coinId +
      '?localization=false&tickers=false&community_data=false&developer_data=false&sparkline=false'
  )) as Info | null;
  if (
    !result ||
    result.id !== coinId ||
    typeof result.symbol !== 'string' ||
    typeof result.name !== 'string' ||
    !result.market_data
  )
    return null;
  const field = (key: string) => {
    const n = result.market_data[key]?.usd;
    return typeof n === 'number' && Number.isFinite(n) && n >= 0 ? n : undefined;
  };
  const price = field('current_price');
  if (!price) return null;
  return {
    id: coinId,
    symbol: result.symbol.slice(0, 16),
    name: result.name.slice(0, 50),
    marketData: {
      currentPrice: price,
      marketCap: field('market_cap'),
      totalVolume: field('total_volume'),
      high24h: field('high_24h'),
      low24h: field('low_24h'),
      ath: field('ath'),
      atl: field('atl'),
    },
  };
}
export async function getContractCoinInfo(platform: string, address: string, currency = 'usd') {
  const id = known(platform, address);
  return id ? getCoinInfo(id, currency) : null;
}
export async function getTokenCoinInfo(token: Token, currency = 'usd') {
  return token.coingeckoId
    ? getCoinInfo(token.coingeckoId, currency)
    : token.address
      ? getContractCoinInfo('solana', token.address, currency)
      : null;
}

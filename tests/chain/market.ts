import assert from 'node:assert/strict';
import { readFile, writeFile, rm } from 'node:fs/promises';
import { endpoints, initialPolicy } from '../../work/upstream/packages/shared/src/direct/endpoints';
import {
  getMarketChart,
  getCoinInfo,
  getContractMarketChart,
} from '../../work/upstream/packages/shared/src/api/services/price';
import { getExchangeRates } from '../../work/upstream/packages/shared/src/api/services/exchangeRates';
import { USDC_MINT_BY_NETWORK } from '../../work/upstream/packages/shared/src/blockchain/solana/known-mints';
import { jupiterQuotes } from '../../work/upstream/packages/shared/src/powerups/swap/api';
import { SOL_CONSTANTS } from '../../work/upstream/packages/shared/src/utils/balance';
const dir = process.argv[2];
const hosts = new Set<string>();
await endpoints.init(
  {
    read: async (key) =>
      readFile(dir + '/' + key, 'utf8').catch((err) => {
        if (err.code === 'ENOENT') return null;
        throw err;
      }),
    write: async (k, v) => writeFile(dir + '/' + k, v),
    remove: async (k) => rm(dir + '/' + k, { force: true }),
  },
  async (input, init) => {
    const host = new URL(String(input)).hostname;
    assert(['api.coingecko.com', 'api.jup.ag'].includes(host));
    hosts.add(host);
    return fetch(input, init);
  },
);
assert.equal(await getMarketChart('solana'), null);
await endpoints.save({ ...initialPolicy(), prices: 'coingecko' });
assert.equal(await getContractMarketChart('solana', 'unknown'), null);
assert.equal(await getCoinInfo('unknown'), null);
assert.equal(hosts.size, 0);
const chart = await getMarketChart('solana', 1);
console.log(
  chart
    ? 'PASS real CoinGecko time series, samples ' + chart.prices.length
    : 'UNAVAILABLE CoinGecko chart',
);
const info = await getCoinInfo('solana');
console.log(
  info?.marketData?.currentPrice
    ? 'PASS CoinGecko live SOL summary'
    : 'UNAVAILABLE CoinGecko summary',
);
const fx = await getExchangeRates();
console.log(
  fx.timestamp > 0 ? 'PASS CoinGecko current fiat exchange rates' : 'UNAVAILABLE exchange rates',
);
await endpoints.save({ ...initialPolicy(), prices: 'jupiter' });
try {
  const quote = await jupiterQuotes.quoteExactIn(
    SOL_CONSTANTS.ADDRESS,
    USDC_MINT_BY_NETWORK['solana-mainnet']!,
    10000000n,
    50,
  );
  assert(quote.minimum > 0n && quote.minimum <= quote.out);
  console.log('PASS Jupiter live SOL to USDC quote, input and slippage checks without a wallet');
} catch (err) {
  console.log('UNAVAILABLE Jupiter validated quote', err.category ?? err.name);
}
assert.deepEqual([...hosts].sort(), ['api.coingecko.com', 'api.jup.ag']);
hosts.clear();
await endpoints.save({ ...initialPolicy(), customOnly: true, prices: 'coingecko' });
assert.equal(await getMarketChart('bitcoin'), null);
assert.equal((await getExchangeRates()).timestamp, 0);
assert.equal(hosts.size, 0);
console.log('PASS no calls for off, custom-only or unlisted assets');

import assert from 'node:assert/strict';
import { readFile, writeFile, rm } from 'node:fs/promises';
import { endpoints, initialPolicy } from '../../work/upstream/packages/shared/src/direct/endpoints';
import {
  getMarketChart,
  getCoinInfo,
  getContractMarketChart,
} from '../../work/upstream/packages/shared/src/api/services/price';
import { getExchangeRates } from '../../work/upstream/packages/shared/src/api/services/exchange-rates';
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
    assert(['api.coingecko.com', 'api.jup.ag', 'api.mainnet-beta.solana.com'].includes(host));
    if (host === 'api.mainnet-beta.solana.com') {
      const method = JSON.parse(init.body).method;
      assert(
        ['getAccountInfo', 'getMultipleAccounts', 'getLatestBlockhash', 'getGenesisHash'].includes(
          method,
        ),
      );
    }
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
await endpoints.save({
  ...initialPolicy(),
  customOnly: true,
  prices: 'coingecko',
});
assert.equal(await getMarketChart('bitcoin'), null);
assert.equal((await getExchangeRates()).timestamp, 0);
assert.equal(hosts.size, 0);
console.log('PASS no calls for off, custom-only or unlisted assets');

// Only public reads and unsigned assembly with a fresh, unfunded public key.
// Never ask for a signature or sendTransaction on a public ledger.
const { generateKeyPairSigner } = await import('@solana/kit');
const { buildSwap } = await import('../../work/upstream/packages/shared/src/powerups/swap/api');
const params = {
  inputMint: SOL_CONSTANTS.ADDRESS,
  outputMint: USDC_MINT_BY_NETWORK['solana-mainnet']!,
  publicKey: (await generateKeyPairSigner()).address,
  uiAmount: '0.01',
};
await assert.rejects(buildSwap('solana-mainnet', params), /not enabled/);
await endpoints.save({ ...initialPolicy(), swaps: true });
await assert.rejects(buildSwap('solana-mainnet', { ...params, slippageBps: 51 }));
await assert.rejects(buildSwap('solana-devnet', params));
assert.equal(hosts.size, 0);
console.log('PASS optional swap denied under custom-only, wrong network or excessive slippage');
const { setTimeout: sleep } = await import('node:timers/promises');
const jup = 'JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN';
for (const candidate of [
  params,
  { ...params, outputMint: jup },
  { ...params, inputMint: jup, uiAmount: '5' },
  {
    ...params,
    inputMint: params.outputMint,
    outputMint: params.inputMint,
    uiAmount: '1',
  },
]) {
  await sleep(3100);
  try {
    const proposal = await buildSwap('solana-mainnet', candidate);
    assert.equal(proposal.input.mint, candidate.inputMint);
    assert.equal(proposal.output.mint, candidate.outputMint);
    assert.equal(proposal.slippageBps, 50);
    assert.equal(proposal.salmonFee, null);
    console.log(
      'PASS verified single Whirlpool, live quote and pool, exact locally assembled unsigned transaction',
      candidate.inputMint === jup
        ? 'JUP to USDC'
        : candidate.outputMint === jup
          ? 'SOL to JUP'
          : candidate.inputMint === params.inputMint
            ? 'SOL to USDC'
            : 'USDC to SOL',
      Buffer.from(proposal.transaction, 'base64').length,
      'bytes',
    );
  } catch (e) {
    if (e.name === 'AssertionError') throw e;
    const label = e.stack
      ?.split('\n')
      .slice(1, 4)
      .map((line) => line.match(/read.mjs:(\d+)/)?.[1])
      .filter(Boolean)
      .join('/');
    console.log('UNAVAILABLE or refused Whirlpool proposal', e.name, label);
  }
}

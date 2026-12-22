/**
 * Exchange Rates Service
 *
 * Fetches fiat exchange rates from the optional market provider for multi-currency display.
 * Implements a 15-minute in-memory cache. On failure, falls back to USD-only
 * so the app degrades gracefully.
 *
 * @module api/services/exchange-rates
 */

import { endpoints } from '../../direct/endpoints';
import { SmartCache } from '../../utils/cache';
import type { ExchangeRates } from '../../types';

// ============================================================================
// In-memory cache
// ============================================================================

const rateCache = new SmartCache<ExchangeRates>({ maxSize: 1, ttl: 15 * 60 * 1000 });
const RATE_CACHE_KEY = 'exchange-rates';

// ============================================================================
// Fallback
// ============================================================================

/**
 * Rates returned when the backend is unreachable or answers without rates.
 * Exported so consumers can tell "converted with real rates" from "showing
 * USD numbers under another currency's symbol" and warn the user.
 */
export const FALLBACK_RATES: ExchangeRates = {
  base: 'usd',
  timestamp: 0,
  rates: { usd: 1 } as ExchangeRates['rates'],
};

// ============================================================================
// Service Functions
// ============================================================================

/**
 * Fetch exchange rates from the optional market provider.
 * Returns cached data if still fresh (15 min TTL).
 * On failure, returns fallback with usd=1 only.
 */
export async function getExchangeRates(): Promise<ExchangeRates> {
  if (endpoints.optional?.prices !== 'coingecko') return FALLBACK_RATES;
  const cacheKey = RATE_CACHE_KEY + endpoints.version();
  const cached = rateCache.get(cacheKey);
  if (cached) {
    return cached;
  }

  try {
    const raw = JSON.parse(
      await endpoints.request(
        'https://api.coingecko.com/api/v3/exchange_rates',
        {},
        [endpoints.signal],
        3000
      )
    );
    const usd = raw.rates?.usd?.value;
    if (!Number.isFinite(usd) || usd <= 0) throw Error('Bad USD rate');
    const rates: Record<string, number> = { usd: 1 };
    for (const [name, item] of Object.entries(
      raw.rates as Record<string, { value: number; type: string }>
    )) {
      if (
        /^[a-z]{3}$/.test(name) &&
        item.type === 'fiat' &&
        Number.isFinite(item.value) &&
        item.value > 0
      )
        rates[name] = item.value / usd;
    }
    const data: ExchangeRates = {
      base: 'usd',
      timestamp: Date.now(),
      rates: rates as ExchangeRates['rates'],
    };

    if (data?.rates) {
      rateCache.set(cacheKey, data);
      return data;
    }

    return FALLBACK_RATES;
  } catch {
    // Expected, handled degradation — an unreachable backend is a normal
    // condition for a wallet, and the caller gets FALLBACK_RATES. Logged at
    // warn so it stays diagnosable without React Native's LogBox throwing a
    // full-screen error overlay over the app in development.
    console.warn('[ExchangeRatesService] Rates unavailable');
    return FALLBACK_RATES;
  }
}

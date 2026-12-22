import { isAddress } from '@solana/kit';
import { parseJsonWithBigInts, stringifyJsonWithBigInts } from '@solana/rpc-spec-types';
import type { BitcoinNetworkId, SolanaNetworkId } from '../types/blockchain';

export type Chain = SolanaNetworkId | BitcoinNetworkId;
export interface Endpoint {
  http: string;
  ws?: string;
  genesisHash?: string;
}
export interface Policy {
  customOnly: boolean;
  failover: boolean;
  prices: 'off' | 'jupiter' | 'coingecko';
  images: boolean;
  swaps?: boolean;
  merchants: boolean;
  nodes: Partial<Record<Chain, Endpoint[]>>;
}
export const genesis: Record<Chain, string> = {
  'solana-mainnet': '5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d',
  'solana-devnet': 'EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG',
  'solana-testnet': '4uhcVJyU9pJkvQyS88uRDiswHXSCkY3zQawwpjk2NsNY',
  // Local clusters have no universal identity. Require an explicit pin.
  'solana-localnet': '',
  'bitcoin-regtest': '0f9188f13cb7b2c71f2a335e3a4fc328bf5beb436012afca590b1a11466e2206',
  'bitcoin-mainnet': '000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f',
  'bitcoin-testnet': '000000000933ea01ad0ee984209779baaec3ced90fa3f408719526f8d77f4943',
};
export const publicNodes: Record<Chain, Endpoint[]> = {
  'solana-mainnet': [{ http: 'https://api.mainnet-beta.solana.com' }],
  'solana-devnet': [{ http: 'https://api.devnet.solana.com' }],
  'solana-testnet': [{ http: 'https://api.testnet.solana.com' }],
  'bitcoin-mainnet': [
    { http: 'https://blockstream.info/api' },
    { http: 'https://mempool.space/api' },
  ],
  'bitcoin-testnet': [
    { http: 'https://blockstream.info/testnet/api' },
    { http: 'https://mempool.space/testnet/api' },
  ],
  'solana-localnet': [],
  'bitcoin-regtest': [],
};
export const initialPolicy = (): Policy => ({
  customOnly: false,
  failover: true,
  prices: 'off',
  images: false,
  swaps: false,
  merchants: false,
  nodes: {},
});
export interface LocalStore {
  read: (key: string) => Promise<string | null>;
  remove: (key: string) => Promise<void>;
  write: (key: string, value: string) => Promise<void>;
}
export function isOfficial(host: string) {
  const domain = host.toLowerCase().replace(/\.+$/, '');
  if (domain === 'salmonwallet.io' || domain.endsWith('.salmonwallet.io')) return true;
  // Reserve the entire service identifier, including regional and alternate host aliases.
  const reserved = ['te4x28v8e0', 'vdlgzf8qjd', 'd1fh2pwo7kzely'];
  return domain.split('.').some((label) => reserved.includes(label));
}
function clean(raw: string, protocol: string) {
  if (typeof raw !== 'string' || raw.length > 1024 || /[\s\\#]/.test(raw))
    throw new Error('Invalid endpoint');
  const url = new URL(raw);
  if (
    url.protocol !== protocol ||
    !url.hostname ||
    url.username ||
    url.password ||
    isOfficial(url.hostname)
  )
    throw new Error('Invalid endpoint');
  return url;
}
export function validatePolicy(policy: Policy) {
  if (
    (policy.swaps !== undefined && typeof policy.swaps !== 'boolean') ||
    !policy.nodes ||
    Array.isArray(policy.nodes) ||
    typeof policy.nodes !== 'object' ||
    ![policy.customOnly, policy.failover, policy.images, policy.merchants].every(
      (x) => typeof x === 'boolean'
    ) ||
    !['off', 'jupiter', 'coingecko'].includes(policy.prices)
  )
    throw new Error('Invalid policy');
  for (const [chain, nodes] of Object.entries(policy.nodes)) {
    if (
      !Object.prototype.hasOwnProperty.call(genesis, chain) ||
      !Array.isArray(nodes) ||
      nodes.length > 8
    )
      throw new Error('Invalid chain');
    const seen = new Set<string>();
    for (const node of nodes) {
      const url = clean(node.http, 'https:');
      if (chain === 'solana-localnet' || chain === 'bitcoin-regtest') {
        if (url.hostname !== '127.0.0.1' || url.search || node.genesisHash !== nodes[0].genesisHash)
          throw Error('All local nodes must use loopback and the same cluster');
        if (
          chain === 'solana-localnet' &&
          (!node.genesisHash ||
            !isAddress(node.genesisHash) ||
            Object.values(genesis).includes(node.genesisHash))
        )
          throw Error('Pin a local genesis');
      }
      if (chain !== 'solana-localnet' && node.genesisHash !== undefined)
        throw Error('Public network identity is fixed');
      if (seen.has(url.href)) throw new Error('Duplicate endpoint');
      seen.add(url.href);
      if (chain.startsWith('bitcoin-') && (node.ws || url.search))
        throw new Error('Expected Esplora base URL');
      if (node.ws && clean(node.ws, 'wss:').hostname !== url.hostname)
        throw new Error('WebSocket host mismatch');
    }
  }
}
export class TransportFailure extends Error {
  constructor(
    readonly category:
      'offline' | 'wrongChain' | 'invalid' | 'rate' | 'timeout' | 'restricted' | 'rejected',
    readonly delay = 0
  ) {
    super('RPC ' + category);
  }
}
function retryDelay(header: string | null) {
  if (!header) return 2000;
  const ms = /^\d+$/.test(header) ? Number(header) * 1000 : Date.parse(header) - Date.now();
  return Number.isFinite(ms) ? Math.max(1000, ms) : 2000;
}
export async function requestText(
  fetcher: typeof fetch,
  url: string,
  init: RequestInit,
  signals: AbortSignal[],
  timeout = 9000
) {
  const stop = new AbortController();
  const cancel = () => stop.abort();
  const timer = setTimeout(cancel, timeout);
  signals.forEach((s) => s.addEventListener('abort', cancel));
  try {
    if (signals.some((s) => s.aborted)) throw new TransportFailure('restricted');
    const r = await fetcher(url, {
      ...init,
      signal: stop.signal,
      redirect: 'error',
      credentials: 'omit',
      cache: 'no-store',
    });
    if (r.url && new URL(r.url).origin !== new URL(url).origin)
      throw new TransportFailure('restricted');
    if (r.redirected) throw new TransportFailure('restricted');
    if (r.status === 429)
      throw new TransportFailure('rate', retryDelay(r.headers.get('Retry-After')));
    if (!r.ok)
      throw new TransportFailure(
        r.status >= 400 && r.status < 500 && r.status !== 408 ? 'rejected' : 'offline'
      );
    if (Number(r.headers.get('content-length')) > 16_777_216) throw new TransportFailure('invalid');
    const text = await r.text();
    if (!text || text.length > 16_777_216 || stop.signal.aborted)
      throw new TransportFailure('invalid');
    return text;
  } catch (e) {
    if (e instanceof TransportFailure) throw e;
    throw new TransportFailure(stop.signal.aborted ? 'timeout' : 'offline');
  } finally {
    clearTimeout(timer);
    signals.forEach((s) => s.removeEventListener('abort', cancel));
  }
}
export function parseEnvelope(raw: string, id: unknown) {
  const data = parseJsonWithBigInts(raw) as Record<string, unknown>;
  if (
    !data ||
    data.jsonrpc !== '2.0' ||
    String(id) !== String(data.id) ||
    'result' in data === 'error' in data
  )
    throw new TransportFailure('invalid');
  if ('error' in data) {
    const err = data.error as { code: bigint; message: string };
    if (!err || typeof err.message !== 'string' || typeof err.code !== 'bigint')
      throw new TransportFailure('invalid');
    if (Number(err.code) === 429) throw new TransportFailure('rate', 2000);
    if ([-32005, -32603].includes(Number(err.code))) throw new TransportFailure('offline');
  }
  return data;
}
export type EndpointHealth = {
  state: 'healthy' | TransportFailure['category'];
  ms: number;
  until: number;
  failures: number;
};
const key = 'direct_rpc_v1';
export class RpcEndpointManager {
  private policy: Policy | null = null;
  private store?: LocalStore;
  private fetcher?: typeof fetch;
  private epoch = new AbortController();
  private cache = new Map<string, number>();
  private verifying = new Map<string, Promise<void>>();
  private health = new Map<string, EndpointHealth>();
  private listeners = new Set<() => void>();
  private pending: Promise<void> | undefined;
  private revision = 0;
  constructor(private readonly timeout = 9000) {}
  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => {
      this.listeners.delete(fn);
    };
  };
  version = () => this.revision;
  get signal() {
    return this.epoch.signal;
  }
  get current() {
    return this.policy;
  }
  get storage() {
    return this.store;
  }
  get optional() {
    return this.policy && !this.policy.customOnly ? this.policy : null;
  }
  private apply(p: Policy) {
    const old = this.epoch;
    this.epoch = new AbortController();
    this.cache.clear();
    this.verifying.clear();
    this.health.clear();
    this.policy = JSON.parse(JSON.stringify(p));
    this.revision++;
    old.abort();
    this.listeners.forEach((f) => f());
  }
  init(store: LocalStore, fetcher: typeof fetch) {
    this.store = store;
    this.fetcher = fetcher;
    this.pending = (async () => {
      try {
        const raw = await store.read(key);
        const p: Policy = raw === null ? initialPolicy() : JSON.parse(raw);
        validatePolicy(p);
        this.apply(p);
      } catch {
        this.policy = null;
        this.revision++;
        this.listeners.forEach((f) => f());
      }
    })();
    return this.pending;
  }
  async save(p: Policy) {
    await this.pending;
    validatePolicy(p);
    if (!this.store) throw new TransportFailure('restricted');
    const serialized = JSON.stringify(p);
    await this.store.write(key, serialized);
    this.apply(JSON.parse(serialized));
  }
  list(chain: Chain) {
    const p = this.policy;
    if (!p || !Object.prototype.hasOwnProperty.call(genesis, chain)) return [];
    const nodes = p.nodes[chain] ?? [];
    const list = nodes.length || p.customOnly ? nodes : publicNodes[chain];
    return p.failover ? list : list.slice(0, 1);
  }
  status(chain: Chain, node: Endpoint) {
    return this.health.get(chain + ' ' + node.http);
  }
  async request(url: string, init: RequestInit, signals: AbortSignal[], timeout = this.timeout) {
    if (!this.fetcher) throw new TransportFailure('restricted');
    return requestText(this.fetcher, url, init, [...signals, this.signal], timeout);
  }
  private async identity(chain: Chain, node: Endpoint, signal: AbortSignal) {
    const sol = chain.startsWith('solana-');
    const value = sol
      ? parseEnvelope(
          await this.request(
            node.http,
            {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: stringifyJsonWithBigInts({
                id: 'identity',
                jsonrpc: '2.0',
                method: 'getGenesisHash',
                params: [],
              }),
            },
            [signal]
          ),
          'identity'
        ).result
      : (
          await this.request(node.http.replace(/\/+$/, '') + '/block-height/0', {}, [signal])
        ).trim();
    const expected = chain === 'solana-localnet' ? node.genesisHash : genesis[chain];
    if (!expected || value !== expected) throw new TransportFailure('wrongChain');
  }
  private async check(chain: Chain, node: Endpoint, signal: AbortSignal, force = false) {
    const id = chain + ' ' + node.http;
    if (!force && (this.cache.get(id) ?? 0) > Date.now()) return;
    const checking = this.verifying.get(id);
    if (checking) return checking;
    const test = this.identity(chain, node, signal);
    this.verifying.set(id, test);
    try {
      await test;
      if (!signal.aborted) this.cache.set(id, Date.now() + 60_000);
    } finally {
      if (this.verifying.get(id) === test) this.verifying.delete(id);
    }
  }
  async probe(chain: Chain, node: Endpoint) {
    await this.pending;
    if (
      !this.list(chain).some(
        (x) => x.http === node.http && node.ws === x.ws && node.genesisHash === x.genesisHash
      )
    )
      throw new TransportFailure('restricted');
    const start = Date.now(),
      signal = this.signal;
    try {
      await this.check(chain, node, signal, true);
      if (signal.aborted) throw new TransportFailure('restricted');
      this.good(chain, node, start);
      return Date.now() - start;
    } catch (e) {
      if (!signal.aborted) this.bad(chain, node, e, start);
      throw e;
    }
  }
  private good(chain: Chain, node: Endpoint, start: number) {
    this.health.set(chain + ' ' + node.http, {
      state: 'healthy',
      ms: Date.now() - start,
      failures: 0,
      until: 0,
    });
  }
  private bad(chain: Chain, node: Endpoint, error: unknown, start: number) {
    const id = chain + ' ' + node.http;
    const failure = error instanceof TransportFailure ? error : new TransportFailure('invalid');
    const failures = (this.health.get(id)?.failures ?? 0) + 1;
    const delay =
      failure.category === 'wrongChain' ? 300000 : failure.delay || (failures >= 3 ? 30000 : 0);
    this.health.set(id, {
      state: failure.category,
      ms: Date.now() - start,
      failures,
      until: Date.now() + delay,
    });
    this.cache.delete(id);
    return failure;
  }
  async run<T>(
    chain: Chain,
    operation: (node: Endpoint, epoch: AbortSignal) => Promise<T>,
    write = false,
    abort?: AbortSignal
  ) {
    await this.pending;
    const signal = this.signal;
    const nodes = this.list(chain);
    if (!nodes.length) throw new TransportFailure('restricted');
    const deadline = Date.now() + this.timeout * 2;
    let error = new TransportFailure('offline');
    for (let turn = 0; turn < (write ? 1 : 3); turn++) {
      for (const node of nodes) {
        if (signal.aborted || abort?.aborted) throw new TransportFailure('restricted');
        if (Date.now() > deadline) throw error;
        const health = this.status(chain, node);
        if (health && health.until > Date.now()) {
          error = new TransportFailure(health.state === 'healthy' ? 'offline' : health.state);
          continue;
        }
        const start = Date.now();
        let dispatched = false;
        try {
          await this.check(chain, node, signal);
          if (signal.aborted || abort?.aborted) throw new TransportFailure('restricted');
          dispatched = true;
          const result = await operation(node, signal);
          if (signal.aborted || abort?.aborted) throw new TransportFailure('restricted');
          this.good(chain, node, start);
          return result;
        } catch (e) {
          if (signal.aborted || abort?.aborted) throw new TransportFailure('restricted');
          error = this.bad(chain, node, e, start);
          if (
            (write && dispatched) ||
            error.category === 'rejected' ||
            error.category === 'restricted'
          )
            throw error;
        }
      }
      if (
        write ||
        turn === 2 ||
        nodes.every((n) => (this.status(chain, n)?.until ?? 0) > Date.now())
      )
        break;
      await new Promise((r) => setTimeout(r, 250 * 2 ** turn));
    }
    throw error;
  }
}
export const endpoints = new RpcEndpointManager();

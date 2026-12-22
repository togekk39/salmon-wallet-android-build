import {
  createSolanaRpcFromTransport,
  createSolanaRpcSubscriptionsFromTransport,
  createDefaultRpcSubscriptionsTransport,
  createDefaultSolanaRpcSubscriptionsChannelCreator,
  isAddress,
  isSignature,
  type RpcTransport,
  type RpcSubscriptionsTransport,
} from '@solana/kit';
import { stringifyJsonWithBigInts, type RpcResponse } from '@solana/rpc-spec-types';
import type { SolanaNetworkId } from '../types/blockchain';
import { endpoints, parseEnvelope, TransportFailure, type RpcEndpointManager } from './endpoints';

function valid(method: string, result: unknown) {
  const data = result as Record<string, unknown> | null;
  const value = data?.value;
  switch (method) {
    case 'getBalance':
      return typeof value === 'bigint' && value >= 0n;
    case 'getAccountInfo':
      return (
        value === null ||
        (!!value &&
          typeof value === 'object' &&
          'owner' in value &&
          typeof value.owner === 'string' &&
          isAddress(value.owner))
      );
    case 'getLatestBlockhash':
      return (
        !!value &&
        typeof value === 'object' &&
        'blockhash' in value &&
        typeof value.blockhash === 'string' &&
        isAddress(value.blockhash) &&
        'lastValidBlockHeight' in value &&
        typeof value.lastValidBlockHeight === 'bigint'
      );
    case 'getFeeForMessage':
      return (typeof value === 'bigint' && value >= 0n) || value === null;
    case 'isBlockhashValid':
      return typeof value === 'boolean';
    case 'getSignatureStatuses':
      return (
        Array.isArray(value) &&
        value.every(
          (s) =>
            s === null ||
            (!!s &&
              typeof s === 'object' &&
              typeof s.slot === 'bigint' &&
              'err' in s &&
              (s.confirmationStatus === null ||
                ['processed', 'confirmed', 'finalized'].includes(s.confirmationStatus)))
        )
      );
    case 'getTokenAccountsByOwner':
      return (
        Array.isArray(value) &&
        value.every(
          (a) =>
            typeof a?.pubkey === 'string' &&
            isAddress(a.pubkey) &&
            typeof a.account?.owner === 'string' &&
            isAddress(a.account.owner)
        )
      );
    case 'getMultipleAccounts':
      return (
        Array.isArray(value) &&
        value.every(
          (a) =>
            a === null ||
            (typeof a?.owner === 'string' && isAddress(a.owner) && typeof a.lamports === 'bigint')
        )
      );
    case 'getTokenAccountBalance':
      return (
        !!value &&
        typeof value === 'object' &&
        'amount' in value &&
        typeof value.amount === 'string' &&
        /^\d+$/.test(value.amount)
      );
    case 'getTransaction':
      return result === null || (!!data && !!data.transaction && typeof data.slot === 'bigint');
    case 'simulateTransaction':
      return !!value && typeof value === 'object' && 'err' in value;
    case 'sendTransaction':
      return typeof result === 'string' && isSignature(result);
    case 'getSignaturesForAddress':
      return (
        Array.isArray(result) &&
        result.every(
          (x) =>
            typeof x?.signature === 'string' &&
            isSignature(x.signature) &&
            typeof x.slot === 'bigint'
        )
      );
    case 'getMinimumBalanceForRentExemption':
    case 'getSlot':
    case 'getBlockHeight':
      return typeof result === 'bigint' && result >= 0n;
    default:
      return result !== undefined;
  }
}
export class SolanaRpcProvider {
  constructor(
    readonly network: SolanaNetworkId,
    readonly manager: RpcEndpointManager = endpoints
  ) {}
  async call(payload: unknown, signal?: AbortSignal) {
    const { method, id } = payload as { method: string; id: string };
    const body = stringifyJsonWithBigInts(payload);
    return this.manager.run(
      this.network,
      async (node, epoch) => {
        const raw = await this.manager.request(
          node.http,
          { method: 'POST', headers: { 'Content-Type': 'application/json' }, body },
          signal ? [epoch, signal] : [epoch]
        );
        const data = parseEnvelope(raw, id);
        if ('result' in data && !valid(method, data.result)) throw new TransportFailure('invalid');
        return data;
      },
      method === 'sendTransaction' || method === 'requestAirdrop',
      signal
    );
  }
  readonly transport: RpcTransport = async <T>({ payload, signal }: Parameters<RpcTransport>[0]) =>
    (await this.call(payload, signal)) as unknown as RpcResponse<T>;
  readonly rpc = createSolanaRpcFromTransport(this.transport);
  private readonly wsTransport: RpcSubscriptionsTransport = (opts) =>
    this.manager.run(
      this.network,
      async (node, epoch) => {
        const url = node.ws ?? node.http.replace(/^https:/, 'wss:');
        const local = new AbortController();
        const close = () => local.abort();
        const clean = () => {
          epoch.removeEventListener('abort', close);
          opts.signal.removeEventListener('abort', close);
        };
        epoch.addEventListener('abort', close);
        opts.signal.addEventListener('abort', close);
        local.signal.addEventListener('abort', clean, { once: true });
        const timer = setTimeout(close, 9000);
        try {
          const transport = createDefaultRpcSubscriptionsTransport({
            createChannel: createDefaultSolanaRpcSubscriptionsChannelCreator({ url }),
          });
          const publisher = await transport({ ...opts, signal: local.signal });
          publisher.on('error', close, { signal: local.signal });
          return publisher;
        } catch {
          close();
          throw new TransportFailure('offline');
        } finally {
          clearTimeout(timer);
        }
      },
      false,
      opts.signal
    );
  readonly subscriptions = createSolanaRpcSubscriptionsFromTransport(this.wsTransport);
}
const providers = new Map<SolanaNetworkId, SolanaRpcProvider>();
export function releaseSolana(id: SolanaNetworkId) {
  providers.delete(id);
}
export function directSolana(id: SolanaNetworkId) {
  let provider = providers.get(id);
  if (!provider) {
    provider = new SolanaRpcProvider(id);
    providers.set(id, provider);
  }
  return provider;
}

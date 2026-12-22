// Bubblegum V1. A DAS-capable RPC may supply indexes and proof nodes.
// Treat every field as untrusted and re-check the leaf against the SPL tree.
import { Buffer } from 'buffer';
import { keccak_256 } from '@noble/hashes/sha3';
import {
  AccountRole,
  address,
  getAddressEncoder,
  getProgramDerivedAddress,
  type Address,
  type Instruction,
  isAddress,
} from '@solana/kit';
import type { SolanaNetworkId, Nft } from '../types';
import { BUBBLEGUM_PROGRAM } from '../core/verify/solana-programs';
import { directSolana } from './rpc';
import { endpoints } from './endpoints';

const bubble = address(BUBBLEGUM_PROGRAM);
const compression = address('cmtDvXumGCrqC1Age74AVPhSRVXJMd8PJS91L8KbNCK');
const noop = address('noopb9bkMVfRPU8AsbpTUg8AQkHtKwMYZiFUjNRtMmV');
const system = address('11111111111111111111111111111111');
const enc = getAddressEncoder();
const bytes = (s: Address) => Buffer.from(enc.encode(s));
const hash = (...v: Uint8Array[]) => Buffer.from(keccak_256(Buffer.concat(v)));
function need(ok: unknown): asserts ok {
  if (!ok) throw Error('Compressed asset proof unavailable or unsupported');
}
function object(x: unknown): Record<string, unknown> {
  need(x && typeof x === 'object' && !Array.isArray(x));
  return x as Record<string, unknown>;
}
function key(x: unknown) {
  need(typeof x === 'string' && isAddress(x));
  return x;
}
let seq = 0;
async function read(chain: SolanaNetworkId, method: string, params: Record<string, unknown>) {
  // Never contact a separate indexer or override the user's node policy.
  need(endpoints.current?.nodes[chain]?.length);
  const data = await directSolana(chain).call({
    jsonrpc: '2.0',
    id: String(++seq),
    method,
    params,
  });
  if ('error' in data && object(data.error).code === -32601n) return null;
  return object(data.result);
}
export interface CompressionClaim {
  tree: Address;
  asset: Address;
  index: number;
  dataHash: Address;
  creatorHash: Address;
  root: Address;
  siblings: Address[];
}
export async function compressedAction(
  chain: SolanaNetworkId,
  owner: Address,
  claim: CompressionClaim,
  to?: Address
): Promise<Instruction> {
  const { tree, asset, index, dataHash, creatorHash, root, siblings } = claim;
  need(owner !== to && Number.isSafeInteger(index) && index >= 0 && index < 2 ** 30);
  const nonce = Buffer.alloc(8);
  nonce.writeUInt32LE(index, 0);
  const [expected] = await getProgramDerivedAddress({
    programAddress: bubble,
    seeds: [Buffer.from('asset'), bytes(tree), nonce],
  });
  need(asset === expected);
  const [authority] = await getProgramDerivedAddress({
    programAddress: bubble,
    seeds: [bytes(tree)],
  });
  const { value } = await directSolana(chain)
    .rpc.getAccountInfo(tree, {
      commitment: 'confirmed',
      encoding: 'base64',
    })
    .send();
  need(value && value.owner === compression && !value.executable);
  const raw = Buffer.from(value.data[0], 'base64');
  need(
    raw.length >= 112 &&
      raw[0] === 1 &&
      raw[1] === 0 &&
      raw.subarray(10, 42).equals(bytes(authority))
  );
  const buffer = raw.readUInt32LE(2),
    depth = raw.readUInt32LE(6);
  need(
    depth >= 3 &&
      depth <= 30 &&
      siblings.length === depth &&
      index < 2 ** depth &&
      buffer > 0 &&
      buffer <= 2048
  );
  const stride = (depth + 1) * 32 + 8,
    active = Number(raw.readBigUInt64LE(64));
  const canopyStart = 80 + (buffer + 1) * stride;
  need(active < buffer && canopyStart <= raw.length);
  const canopy = Math.log2((raw.length - canopyStart) / 32 + 2) - 1;
  need(Number.isInteger(canopy) && canopy >= 0 && canopy <= depth);
  const at = 80 + active * stride;
  need(raw.subarray(at, at + 32).equals(bytes(root)));
  // Delegate must be the owner. A different delegate changes the leaf.
  let computed = hash(
    Buffer.from([1]),
    bytes(asset),
    bytes(owner),
    bytes(owner),
    nonce,
    bytes(dataHash),
    bytes(creatorHash)
  );
  for (const [level, sibling] of siblings.entries()) {
    const other = bytes(sibling);
    computed = (index >>> level) & 1 ? hash(other, computed) : hash(computed, other);
  }
  need(computed.equals(bytes(root)));
  const readOnly = (address: Address) => ({ address, role: AccountRole.READONLY });
  const accounts = [
    readOnly(authority),
    { address: owner, role: AccountRole.WRITABLE_SIGNER },
    readOnly(owner),
    ...(to ? [readOnly(to)] : []),
    { address: tree, role: AccountRole.WRITABLE },
    readOnly(noop),
    readOnly(compression),
    readOnly(system),
    ...siblings.slice(0, depth - canopy).map(readOnly),
  ];
  const data = Buffer.concat([
    Buffer.from(to ? 'a334c8e78c0345ba' : '746e1d386bdb2a5d', 'hex'),
    bytes(root),
    bytes(dataHash),
    bytes(creatorHash),
    nonce,
    nonce.subarray(0, 4),
  ]);
  return { programAddress: bubble, accounts, data };
}
function fields(row: Record<string, unknown>, owner: Address) {
  const c = object(row.compression),
    holding = object(row.ownership);
  need(
    c.compressed === true &&
      row.burnt === false &&
      holding.owner === owner &&
      holding.frozen === false &&
      !holding.delegated &&
      (!holding.delegate || holding.delegate === owner)
  );
  need(typeof c.leaf_id === 'bigint' && c.leaf_id >= 0n && c.leaf_id < 2n ** 30n);
  return {
    asset: key(row.id),
    tree: key(c.tree),
    index: Number(c.leaf_id),
    dataHash: key(c.data_hash),
    creatorHash: key(c.creator_hash),
  };
}
export async function requestCompressed(
  chain: SolanaNetworkId,
  owner: Address,
  asset: Address,
  to?: Address
) {
  const result = await read(chain, 'getAsset', { id: asset });
  need(result);
  const item = fields(result, owner);
  need(item.asset === asset);
  const proof = await read(chain, 'getAssetProof', { id: asset });
  need(
    proof && proof.tree_id === item.tree && Array.isArray(proof.proof) && proof.proof.length <= 30
  );
  return compressedAction(
    chain,
    owner,
    { ...item, root: key(proof.root), siblings: proof.proof.map(key) },
    to
  );
}
export async function compressedList(chain: SolanaNetworkId, owner: Address) {
  const list: Nft[] = [];
  if (!endpoints.current?.nodes[chain]?.length) return { list, partial: false };
  const revision = endpoints.version();
  let partial = false;
  const seen = new Set<Address>();
  for (let page = 1; page <= 4; page++) {
    const result = await read(chain, 'getAssetsByOwner', { ownerAddress: owner, page, limit: 100 });
    if (!result) return { list, partial: page > 1 };
    need(
      endpoints.version() === revision && Array.isArray(result.items) && result.items.length <= 100
    );
    for (const entry of result.items) {
      try {
        const row = object(entry);
        if (!object(row.compression).compressed) continue;
        const { asset } = fields(row, owner);
        need(!seen.has(asset));
        seen.add(asset);
        // Index metadata is unverified. Use the asset id and never dereference its URI.
        list.push({
          mint: { address: asset },
          owner,
          name: asset,
          symbol: '',
          uri: '',
          json: {},
          updateAuthorityAddress: null,
          sellerFeeBasisPoints: 0,
          collection: null,
          edition: null,
          tokenStandard: 'NonFungible',
          media: null,
          description: '',
          compressed: true,
          extras: { attributes: [], properties: {}, creators: [] },
          extensions: [],
          frozen: false,
        });
      } catch {
        partial = true;
      }
    }
    if (result.items.length < 100) break;
    if (page === 4) partial = true;
  }
  return { list, partial };
}

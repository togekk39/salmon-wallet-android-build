import { Buffer } from 'buffer';
import {
  AccountRole,
  address,
  appendTransactionMessageInstruction,
  compileTransaction,
  createTransactionMessage,
  getAddressDecoder,
  getAddressEncoder,
  getBase64EncodedWireTransaction,
  getProgramDerivedAddress,
  pipe,
  setTransactionMessageFeePayer,
  setTransactionMessageLifetimeUsingBlockhash,
  unwrapOption,
  type Address,
  type Instruction,
} from '@solana/kit';
import {
  findAssociatedTokenPda,
  getMintDecoder,
  TOKEN_2022_PROGRAM_ADDRESS,
} from '@solana-program/token-2022';
import { directSolana } from './rpc';
import { positions, SPL } from './solana';
import { endpoints } from './endpoints';
import { compressedList, requestCompressed } from './compressed';
import type { SolanaNetworkId } from '../types/blockchain';
import type { Nft } from '../types/nft';

const metadataProgram = address('metaqbxxUerdq28cj1RbAWkYQm3ybzjb6a8bt518x1s');
const encode = getAddressEncoder(),
  decode = getAddressDecoder();
async function derive(mint: Address, edition = false) {
  const seeds = [Buffer.from('metadata'), encode.encode(metadataProgram), encode.encode(mint)];
  if (edition) seeds.push(Buffer.from('edition'));
  return (await getProgramDerivedAddress({ programAddress: metadataProgram, seeds }))[0];
}
function check(ok: unknown): asserts ok {
  if (!ok) throw Error('Unverified collectible');
}
const clean = (s: string) =>
  Array.from(s)
    .filter((c) => {
      const n = c.charCodeAt(0);
      return (
        n >= 0x20 &&
        (n < 0x7f || n > 0x9f) &&
        (n < 0x202a || n > 0x202e) &&
        (n < 0x2066 || n > 0x2069)
      );
    })
    .join('')
    .trim();
function decodeMetadata(bytes: Buffer, mint: Address) {
  // Metaplex MetadataV1, Borsh layout. Never dereference arbitrary URI fields.
  let offset = 0;
  const take = (n: number) => {
    check(offset + n <= bytes.length);
    const value = bytes.subarray(offset, offset + n);
    offset += n;
    return value;
  };
  const u8 = () => take(1)[0];
  const flag = () => {
    const k = u8();
    check(k <= 1);
    return k === 1;
  };
  const read = (limit: number) => {
    const size = take(4).readUInt32LE(0);
    check(size <= limit);
    return clean(take(size).toString('utf8'));
  };
  check(u8() === 4);
  const authority = decode.decode(take(32));
  check(decode.decode(take(32)) === mint);
  const name = read(32),
    symbol = read(10),
    uri = read(200);
  const fee = take(2).readUInt16LE(0);
  check(fee <= 10000);
  const creators = [];
  if (flag()) {
    const count = take(4).readUInt32LE(0);
    check(count <= 5);
    for (let i = 0; i < count; i++)
      creators.push({ address: decode.decode(take(32)), verified: flag(), share: u8() });
  }
  flag();
  flag();
  if (offset < bytes.length && flag()) u8();
  const standard = offset < bytes.length && flag() ? u8() : null;
  const collection =
    offset < bytes.length && flag() ? { verified: flag(), key: decode.decode(take(32)) } : null;
  // Only programmable master editions without a rule set can be
  // authorized with the owner alone. Never guess a missing rule account.
  let ownerOnly = false;
  if (standard === 4) {
    if (flag()) take(17); // uses
    if (flag()) {
      check(u8() <= 1);
      take(8);
    } // collection details
    if (flag()) {
      check(u8() === 0); // ProgrammableConfig::V1
      ownerOnly = !flag();
    }
  }
  return { name, symbol, uri, authority, fee, creators, standard, collection, ownerOnly };
}
function tokenRecord(mint: Address, token: Address) {
  return getProgramDerivedAddress({
    programAddress: metadataProgram,
    seeds: [
      Buffer.from('metadata'),
      encode.encode(metadataProgram),
      encode.encode(mint),
      Buffer.from('token_record'),
      encode.encode(token),
    ],
  });
}
type Candidate = Awaited<ReturnType<typeof positions>>[number];
async function inspect(network: SolanaNetworkId, owner: Address, c: Candidate) {
  const mint = address(c.mint);
  const [metadata, edition] = await Promise.all([derive(mint), derive(mint, true)]);
  const rpc = directSolana(network).rpc;
  const [token, record, master] = (
    await rpc
      .getMultipleAccounts([mint, metadata, edition], {
        encoding: 'base64',
        commitment: 'confirmed',
      })
      .send()
  ).value;
  check(token && !token.executable && token.owner === c.program);
  const state = getMintDecoder().decode(Buffer.from(token.data[0], 'base64'));
  if (!state.isInitialized || state.decimals !== 0 || state.supply !== 1n) return null;
  const authority = unwrapOption(state.mintAuthority);
  if (authority && authority !== edition) return null;
  const meta =
    record && record.owner === metadataProgram && !record.executable
      ? decodeMetadata(Buffer.from(record.data[0], 'base64'), mint)
      : null;
  const unique = (unwrapOption(state.extensions) ?? []).find((e) => e.__kind === 'TokenMetadata');
  if (!meta && (!unique || unique.mint !== mint || token.owner !== TOKEN_2022_PROGRAM_ADDRESS))
    return null;
  const masterEdition = !!(
    token.owner === SPL &&
    master &&
    !master.executable &&
    master.owner === metadataProgram &&
    Buffer.from(master.data[0], 'base64')[0] === 6 &&
    meta
  );
  const classic = masterEdition && (meta?.standard === null || meta?.standard === 0);
  const programmable = masterEdition && meta?.standard === 4;
  let recordAddress: Address | null = null;
  if (
    programmable &&
    meta?.ownerOnly &&
    c.frozen &&
    unwrapOption(state.freezeAuthority) === edition
  ) {
    const [key, bump] = await tokenRecord(mint, address(c.account));
    const { value } = await rpc
      .getAccountInfo(key, { commitment: 'confirmed', encoding: 'base64' })
      .send();
    if (value && !value.executable && value.owner === metadataProgram) {
      const raw = Buffer.from(value.data[0], 'base64');
      // TokenRecord discriminator, bump, unlocked state, no rule-set revision,
      // delegate, delegate role or locked-transfer destination.
      if (
        raw.length === 80 &&
        raw[0] === 11 &&
        raw[1] === bump &&
        raw.subarray(2, 7).every((byte) => byte === 0)
      )
        recordAddress = key;
    }
  }
  const nft: Nft = {
    mint: { address: mint },
    owner,
    name: meta?.name || clean(unique?.name ?? '').slice(0, 64) || mint,
    symbol: meta?.symbol ?? clean(unique?.symbol ?? '').slice(0, 16),
    uri: meta?.uri ?? clean(unique?.uri ?? '').slice(0, 200),
    json: {},
    updateAuthorityAddress: meta?.authority ?? null,
    sellerFeeBasisPoints: meta?.fee ?? 0,
    collection: meta?.collection ?? null,
    edition: classic || programmable ? { isOriginal: true } : null,
    tokenStandard: programmable ? 'ProgrammableNonFungible' : classic ? 'NonFungible' : null,
    media: null,
    description: '',
    compressed: false,
    extras: { attributes: [], properties: {}, creators: meta?.creators ?? [] },
    extensions: [],
    frozen: programmable ? !recordAddress : c.frozen,
  };
  return { nft, classic, recordAddress, metadata, edition, mint, source: address(c.account) };
}
export async function collectibles(network: SolanaNetworkId, owner: Address) {
  const candidates = (await positions(network, owner)).filter(
    (p) => p.raw === 1n && p.decimals === 0
  );
  const nfts: Nft[] = [];
  let partial = false;
  for (let i = 0; i < candidates.length; i += 3) {
    const batch = await Promise.allSettled(
      candidates.slice(i, i + 3).map((c) => inspect(network, owner, c))
    );
    for (const entry of batch) {
      if (entry.status === 'rejected') partial = true;
      else if (entry.value) nfts.push(entry.value.nft);
    }
    if (batch.every((b) => b.status === 'rejected')) break;
  }
  if (partial && !nfts.length) throw Error('Cannot verify on-chain metadata');
  try {
    const compressed = await compressedList(network, owner);
    partial ||= compressed.partial;
    for (const item of compressed.list) {
      if (nfts.some((nft) => nft.mint.address === item.mint.address)) {
        partial = true;
        continue;
      }
      nfts.push(item);
    }
  } catch {
    partial = true;
  }
  return { nfts, partial, hiddenSpam: 0 };
}

// Token Metadata v4.0.0 generated transferV1 / burnV1 account order.
// The metadata program itself represents omitted optional accounts.
// No lookup table, arbitrary rule set, delegate or provider-supplied transaction.
export async function prepareCollectible(
  network: SolanaNetworkId,
  owner: Address,
  mint: Address,
  to?: Address
) {
  const version = endpoints.version();
  const owned = (await positions(network, owner)).filter(
    (x) => x.mint === mint && x.raw === 1n && x.decimals === 0
  );
  if (owned.length === 0) {
    const action = await requestCompressed(network, owner, mint, to);
    return simulateAsset(network, owner, action, version);
  }
  check(owned.length === 1 && owner !== to);
  const asset = await inspect(network, owner, owned[0]);
  check(asset && ((asset.classic && !owned[0].frozen) || asset.recordAddress));
  const { source, edition, metadata, nft } = asset;
  const sys = address('11111111111111111111111111111111'),
    instructions = address('Sysvar1nstructions1111111111111111111111111');
  const ata = address('ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL');
  const read = (address: Address) => ({ address, role: AccountRole.READONLY });
  const write = (address: Address) => ({ address, role: AccountRole.WRITABLE });
  const signer = { address: owner, role: AccountRole.WRITABLE_SIGNER };
  const absent = read(metadataProgram);
  const destination = to
    ? (await findAssociatedTokenPda({ owner: to, mint, tokenProgram: SPL }))[0]
    : null;
  const collection = nft.collection?.verified
    ? write(await derive(address(nft.collection.key)))
    : absent;
  const sourceRecord = asset.recordAddress ? write(asset.recordAddress) : absent;
  const destinationRecord =
    asset.recordAddress && destination ? write((await tokenRecord(mint, destination))[0]) : absent;
  const accounts =
    to && destination
      ? [
          write(source),
          read(owner),
          write(destination),
          read(to),
          read(mint),
          write(metadata),
          read(edition),
          sourceRecord,
          destinationRecord,
          signer,
          signer,
          read(sys),
          read(instructions),
          read(SPL),
          read(ata),
          absent,
          absent,
        ]
      : [
          signer,
          collection,
          write(metadata),
          write(edition),
          write(mint),
          write(source),
          absent,
          absent,
          absent,
          absent,
          sourceRecord,
          read(sys),
          read(instructions),
          read(SPL),
        ];
  const data = new Uint8Array(to ? 11 : 10);
  data[0] = to ? 49 : 41; // TransferV1 or BurnV1, enum variant zero
  data[2] = 1; // u64 amount, exactly one. Transfer authorizationData = None
  const ix: Instruction = { programAddress: metadataProgram, accounts, data };
  return simulateAsset(network, owner, ix, version);
}

export async function simulateAsset(
  network: SolanaNetworkId,
  owner: Address,
  ix: Instruction,
  version: number
) {
  check(endpoints.version() === version);
  const rpc = directSolana(network).rpc;
  const hash = (await rpc.getLatestBlockhash({ commitment: 'confirmed' }).send()).value;
  const message = pipe(
    createTransactionMessage({ version: 0 }),
    (m) => setTransactionMessageFeePayer(owner, m),
    (m) => setTransactionMessageLifetimeUsingBlockhash(hash, m),
    (m) => appendTransactionMessageInstruction(ix, m)
  );
  const transaction = getBase64EncodedWireTransaction(compileTransaction(message));
  check(Buffer.from(transaction, 'base64').length <= 1232);
  const { value } = await rpc
    .simulateTransaction(transaction, {
      encoding: 'base64',
      commitment: 'confirmed',
      sigVerify: false,
    })
    .send();
  check(value.err === null && version === endpoints.version());
  return { transaction };
}

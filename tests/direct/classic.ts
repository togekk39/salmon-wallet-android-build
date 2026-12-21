// Use actual CreateMetadataAccountV3 and CreateMasterEditionV3 instructions
// with a new test mint. The published MPL v4.0.0 instruction layout is used
// only to set up the local fixture. The application builds transfer and burn.
import assert from 'node:assert/strict';
import {
  AccountRole, address, generateKeyPairSigner, getAddressEncoder,
  getProgramDerivedAddress, getTransactionDecoder, signTransaction,
  getSignatureFromTransaction, getBase64EncodedWireTransaction,
} from '@solana/kit';
import { getCreateAccountInstruction } from '@solana-program/system';
import {
  getInitializeMint2Instruction, findAssociatedTokenPda,
  getCreateAssociatedTokenIdempotentInstruction, getMintToInstruction,
} from '@solana-program/token-2022';
import { SPL } from '../../work/upstream/packages/shared/src/direct/solana';
import { getSolanaNfts } from '../../work/upstream/packages/shared/src/api/services/solana-nft';
import { createBurnTransaction } from '../../work/upstream/packages/shared/src/api/services/nft-burn';
import { createNftTransferTransaction } from '../../work/upstream/packages/shared/src/api/services/nft-transfer';

export async function classic({ r, sender, receiver, submit, settled, chain, genesisHash }) {
  assert.equal(chain, 'solana-localnet');
  assert.equal(await r.getGenesisHash().send(), genesisHash);
  const program = address('metaqbxxUerdq28cj1RbAWkYQm3ybzjb6a8bt518x1s');
  const sys = address('11111111111111111111111111111111');
  const mint = await generateKeyPairSigner();
  const addr = mint.address;
  const codecs = getAddressEncoder();
  const seeds = [Buffer.from('metadata'), codecs.encode(program), codecs.encode(addr)];
  const [meta] = await getProgramDerivedAddress({ programAddress: program, seeds });
  const [edition] = await getProgramDerivedAddress({
    programAddress: program, seeds: [...seeds, Buffer.from('edition')],
  });
  const ataOf = async (owner) => (await findAssociatedTokenPda({
    mint: addr, owner, tokenProgram: SPL,
  }))[0];
  const ata = await ataOf(sender.address);
  await submit([
    getCreateAccountInstruction({
      payer: sender, newAccount: mint, space: 82n, programAddress: SPL,
      lamports: await r.getMinimumBalanceForRentExemption(82n).send(),
    }),
    getInitializeMint2Instruction({
      mint: addr, decimals: 0, mintAuthority: sender.address, freezeAuthority: sender.address,
    }, { programAddress: SPL }),
    getCreateAssociatedTokenIdempotentInstruction({
      payer: sender, ata, owner: sender.address, mint: addr, tokenProgram: SPL,
    }),
    getMintToInstruction({
      mint: addr, token: ata, mintAuthority: sender, amount: 1n,
    }, { programAddress: SPL }),
  ]);
  const read = (address) => ({address, role: AccountRole.READONLY});
  const write = (address) => ({address, role: AccountRole.WRITABLE});
  const signer = {address: sender.address, role: AccountRole.WRITABLE_SIGNER, signer: sender};
  const borsh = (s) => {
    const len = Buffer.alloc(4);
    len.writeUInt32LE(Buffer.byteLength(s));
    return Buffer.concat([len, Buffer.from(s)]);
  };
  const name = 'SPL test edition';
  await submit([{
    programAddress: program,
    accounts: [write(meta), read(addr), signer, signer, signer, read(sys)],
    data: Buffer.concat([Buffer.from([33]), borsh(name), borsh('LOCAL'),
      borsh('https://example.invalid/edition'), Buffer.alloc(7)]),
  }, {
    programAddress: program,
    accounts: [write(edition), write(addr), signer, signer, signer, write(meta), read(SPL), read(sys)],
    data: Buffer.from([17, 1, 0, 0, 0, 0, 0, 0, 0, 0]),
  }]);
  const find = async (owner) => (await getSolanaNfts(chain, owner, false)).nfts.find(
    (item) => item.mint.address === addr,
  );
  const item = await find(sender.address);
  assert.equal(item?.name, name);
  assert.equal(item?.tokenStandard, 'NonFungible');
  console.log('PASS original classic SPL edition created on local Agave with the verified Metaplex program');
  const confirm = async ({transaction}, wallet) => {
    const unsigned = getTransactionDecoder().decode(Buffer.from(transaction, 'base64'));
    const signed = await signTransaction([wallet.keyPair], unsigned);
    const sig = await r.sendTransaction(getBase64EncodedWireTransaction(signed), {
      encoding: 'base64', preflightCommitment: 'confirmed',
    }).send();
    assert.equal(sig, getSignatureFromTransaction(signed));
    await settled(sig);
  };
  await confirm(await createNftTransferTransaction({
    ownerAddress: sender.address, destinationAddress: receiver.address, mintAddress: addr,
  }, chain), sender);
  assert.equal(await find(sender.address), undefined);
  assert.equal((await find(receiver.address))?.name, name);
  assert.equal((await r.getTokenAccountBalance(await ataOf(receiver.address),
    {commitment:'confirmed'}).send()).value.amount, '1');
  console.log('PASS wallet TransferV1, full local signature, ATA creation, receipt and change of owner');
  await assert.rejects(createBurnTransaction({ownerAddress:sender.address,mintAddress:addr},chain));
  await confirm(await createBurnTransaction({ownerAddress:receiver.address,mintAddress:addr},chain),receiver);
  assert.equal(await find(receiver.address), undefined);
  assert.equal((await r.getTokenSupply(addr,{commitment:'confirmed'}).send()).value.amount,'0');
  const removed = (await r.getMultipleAccounts([meta, edition, await ataOf(receiver.address)],
    {commitment:'confirmed',encoding:'base64'}).send()).value;
  // This program revision retains an uninitialized one-byte record for the
  // uncollected creation fee. Only the edition and token accounts disappear.
  const [record, closedEdition, closedAta] = removed;
  assert.equal(closedEdition, null);
  assert.equal(closedAta, null);
  assert.equal(record.owner, program);
  assert.equal(record.executable, false);
  assert.equal(record.space, 1n);
  assert.deepEqual(record.data, ['AA==', 'base64']);
  assert.equal(record.lamports, 10_000_000n);
  console.log('PASS wallet BurnV1, stale owner refused, zero supply, closed edition and ATA, verified one-byte fee record');
}

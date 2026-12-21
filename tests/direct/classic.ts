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

export async function classic({ r, sender, receiver, submit, settled, chain, genesisHash }, programmable = false) {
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
  if (!programmable) await submit([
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
  const name = programmable ? 'Programmable test edition' : 'SPL test edition';
  const ix = address('Sysvar1nstructions1111111111111111111111111');
  const [tokenRecord] = await getProgramDerivedAddress({programAddress:program,
    seeds:[...seeds, Buffer.from('token_record'), codecs.encode(ata)]});
  if (programmable) {
    const mintSigner = { address:addr, role:AccountRole.WRITABLE_SIGNER, signer:mint };
    await submit([{
      programAddress:program,
      accounts:[write(meta), write(edition), mintSigner, signer, signer, signer, read(sys), read(ix), read(SPL)],
      data:Buffer.concat([Buffer.from([42,0]),borsh(name),borsh('LOCAL'),borsh('https://example.invalid/pnft'),
        Buffer.from([0,0, 0, 0,1,4, 0,0,0,0, 1,0, 1,0])]),
    }]);
    await submit([{
      programAddress:program,
      accounts:[write(ata),read(sender.address),read(meta),write(edition),write(tokenRecord),write(addr),signer,
        read(program),signer,read(sys),read(ix),read(SPL),read(address('ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL')),
        read(program),read(program)],
      data:Buffer.from([43,0,1,0,0,0,0,0,0,0,0]),
    }]);
    const info = await r.getAccountInfo(ata,{commitment:'confirmed',encoding:'jsonParsed'}).send();
    assert.equal(info.value.data.parsed.info.state,'frozen');
    console.log('PASS programmable edition CreateV1 and MintV1 with an actual frozen token account');
  } else await submit([{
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
  assert.equal(item?.tokenStandard, programmable ? 'ProgrammableNonFungible' : 'NonFungible');
  assert.equal(item?.frozen, false);
  if (!programmable)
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
  if (programmable) {
    const [lastRecord] = await getProgramDerivedAddress({programAddress:program,
      seeds:[...seeds,Buffer.from('token_record'),codecs.encode(await ataOf(receiver.address))]});
    const final = await r.getMultipleAccounts([tokenRecord,lastRecord],{commitment:'confirmed',encoding:'base64'}).send();
    assert.deepEqual(final.value, [null,null]);
    console.log('PASS programmable edition TransferV1 and BurnV1, both token records closed');
  }
  console.log('PASS wallet BurnV1, stale owner refused, zero supply, closed edition and ATA, verified one-byte fee record');
}

// No DAS server or simulated balances. The SPL tree stores the complete
// rightmost path for the freshly minted leaf. Use it as the proof source.
import { keccak_256 } from '@noble/hashes/sha3';
import { getAddressDecoder } from '@solana/kit';
import { compressedAction } from '../../work/upstream/packages/shared/src/direct/compressed';
import { simulateAsset } from '../../work/upstream/packages/shared/src/direct/collectibles';
import { endpoints } from '../../work/upstream/packages/shared/src/direct/endpoints';
import { bubblegumAssets } from '../../work/upstream/packages/shared/src/core/verify/solana-transaction';

export async function compressed({ r, sender, receiver, submit, settled, chain, genesisHash }) {
  assert.equal(chain,'solana-localnet');
  assert.equal(await r.getGenesisHash().send(),genesisHash);
  const program=address('BGUMAp9Gq7iTEuizy4pqaxsTyUCBK68MDfK752saRPUY');
  const compression=address('cmtDvXumGCrqC1Age74AVPhSRVXJMd8PJS91L8KbNCK');
  const noop=address('noopb9bkMVfRPU8AsbpTUg8AQkHtKwMYZiFUjNRtMmV');
  const sys=address('11111111111111111111111111111111');
  const read=(address)=>({address, role:AccountRole.READONLY});
  const write=(address)=>({address, role:AccountRole.WRITABLE});
  const signer={address:sender.address,role:AccountRole.WRITABLE_SIGNER,signer:sender};
  const pair=await generateKeyPairSigner();
  const tree=pair.address;
  const bytes=(a)=>Buffer.from(getAddressEncoder().encode(a));
  const decode=(b)=>getAddressDecoder().decode(b);
  const [config]=await getProgramDerivedAddress({programAddress:program,seeds:[bytes(tree)]});
  const [asset]=await getProgramDerivedAddress({programAddress:program,seeds:[Buffer.from('asset'),bytes(tree),Buffer.alloc(8)]});
  const depth=3, buffer=8, stride=136;
  const size=80+stride*(buffer+1);
  const rent=await r.getMinimumBalanceForRentExemption(BigInt(size)).send();
  await submit([getCreateAccountInstruction({
    payer:sender,newAccount:pair,space:BigInt(size),lamports:rent,programAddress:compression,
  }), {
    programAddress:program,accounts:[write(config),write(tree),signer,signer,read(noop),read(compression),read(sys)],
    data:Buffer.from([165,83,136,142,89,202,47,220,depth,0,0,0,buffer,0,0,0,0]),
  }]);
  const borsh=(s)=>Buffer.concat([Buffer.from([s.length,0,0,0]),Buffer.from(s)]);
  const metadata=Buffer.concat([borsh('Isolated tree'),borsh('NFT'),borsh('https://example.invalid/tree'),
    Buffer.from([0,0,0,1,0,1,0,0,0,0,0,0,0,0])]);
  await submit([{
    programAddress:program,accounts:[write(config),signer,signer,write(tree),signer,signer,read(noop),read(compression),read(sys)],
    data:Buffer.concat([Buffer.from([145,98,192,118,184,147,118,104]),metadata]),
  }]);
  const dataHash=decode(keccak_256(Buffer.concat([keccak_256(metadata),Buffer.alloc(2)])));
  const creatorHash=decode(keccak_256(Buffer.alloc(0)));
  const treeState=async()=>{
    const account=(await r.getAccountInfo(tree,{encoding:'base64',commitment:'confirmed'}).send()).value;
    assert.equal(account.owner,compression);
    const raw=Buffer.from(account.data[0],'base64');
    assert.equal(raw.length,size);
    const offset=80+Number(raw.readBigUInt64LE(64))*stride;
    const root=decode(raw.subarray(offset,offset+32));
    const path=80+buffer*stride;
    assert.equal(raw.readUInt32LE(path+128),1);
    const siblings=[0,1,2].map(i=>decode(raw.subarray(path+32*i,path+32*(i+1))));
    return {asset,tree,index:0,dataHash,creatorHash,root,siblings};
  };
  const first=await treeState();
  console.log('PASS Bubblegum CreateTree and MintV1 on isolated Agave with SPL compression');
  const owner=sender.address;
  for (const variation of [{index:1},{asset:tree},{dataHash:tree},{siblings:[asset,...first.siblings.slice(1)]}]) {
    await assert.rejects(compressedAction(chain,owner,{...first,...variation},receiver.address));
  }
  await assert.rejects(compressedAction(chain,receiver.address,first));
  const send=async(wallet,claim,to?)=>{
    const version=endpoints.version();
    const ix=await compressedAction(chain,wallet.address,claim,to);
    const {transaction}=await simulateAsset(chain,wallet.address,ix,version);
    const assets=await bubblegumAssets(transaction);
    assert.equal(assets.get(0),asset);
    const signed=await signTransaction([wallet.keyPair],getTransactionDecoder().decode(Buffer.from(transaction,'base64')));
    const sig=await r.sendTransaction(getBase64EncodedWireTransaction(signed),{encoding:'base64',preflightCommitment:'confirmed'}).send();
    assert.equal(sig,getSignatureFromTransaction(signed));
    await settled(sig);
  };
  await send(sender,first,receiver.address);
  const second=await treeState();
  assert.notEqual(first.root,second.root);
  await assert.rejects(compressedAction(chain,owner,first));
  await assert.rejects(compressedAction(chain,owner,second));
  await send(receiver,second);
  const final=await treeState();
  let empty=Buffer.alloc(32);
  for(let i=0;i<depth;i++)empty=Buffer.from(keccak_256(Buffer.concat([empty,empty])));
  assert.equal(final.root,decode(empty));
  console.log('PASS Bubblegum V1 verified proof, wrong leaf, owner and stale proof refused, transfer and burn, empty final root');
}

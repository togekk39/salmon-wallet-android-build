// GitHub-hosted disposable AVD only. One test airdrop, no external keys.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { setTimeout as wait } from 'node:timers/promises';
import {
  address,
  createSolanaRpc,
  generateKeyPairSigner,
  getSignatureFromTransaction,
  getBase64EncodedWireTransaction,
  pipe,
  createTransactionMessage,
  setTransactionMessageFeePayerSigner,
  setTransactionMessageLifetimeUsingBlockhash,
  appendTransactionMessageInstructions,
  signTransactionMessageWithSigners,
  lamports,
  getAddressDecoder,
} from '@solana/kit';
import { getTransferSolInstruction, getCreateAccountInstruction } from '@solana-program/system';
import {
  getMintSize,
  getInitializeMint2Instruction,
  getCreateAssociatedTokenIdempotentInstruction,
  findAssociatedTokenPda,
  getMintToInstruction,
  getSetAuthorityInstruction,
} from '@solana-program/token-2022';
const local = process.env.DIRECT_LOCAL === 'true';
const rpc = createSolanaRpc(local ? 'http://127.0.0.1:18899' : 'https://api.devnet.solana.com');
const devnet = 'EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG';
const genesis = local ? address(process.env.LEDGER_GENESIS) : devnet;
if (local)
  assert(
    ![
      devnet,
      '5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d',
      '4uhcVJyU9pJkvQyS88uRDiswHXSCkY3zQawwpjk2NsNY',
    ].includes(genesis),
  );
async function execute() {
  assert(
    process.env.DIRECT_PAYMENT === 'true' &&
      process.env.GITHUB_ACTIONS === 'true' &&
      process.env.SMOKE_RUNNER === 'github-hosted' &&
      (process.env.GITHUB_REF === 'refs/heads/codex/direct-rpc' || (local && process.env.GITHUB_REF === 'refs/heads/main' && process.env.GITHUB_REPOSITORY === 'togekk39/salmon-wallet-android-build')),
  );
  const bytes = Buffer.from(readFileSync(0, 'utf8').trim(), 'base64');
  assert.equal(bytes.length, 32);
  const wallet = getAddressDecoder().decode(bytes);
  const confirm = async (sig) => {
    for (let i = 0; i < 60; i++) {
      const [value] = (
        await rpc.getSignatureStatuses([sig], { searchTransactionHistory: true }).send()
      ).value;
      if (value) {
        assert.equal(value.err, null);
        if (['confirmed', 'finalized'].includes(value.confirmationStatus)) return;
      }
      await wait(750);
    }
    throw Error('Test confirmation timed out');
  };
  assert.equal(await rpc.getGenesisHash().send(), genesis);
  if (process.argv[2] === 'verify') {
    const destination = address(process.argv[3]);
    const recent = await rpc
      .getSignaturesForAddress(wallet, { limit: 10, commitment: 'confirmed' })
      .send();
    const success = [];
    for (const entry of recent) {
      const tx = await rpc
        .getTransaction(entry.signature, {
          maxSupportedTransactionVersion: 0,
          encoding: 'jsonParsed',
          commitment: 'confirmed',
        })
        .send();
      if (!tx || tx.meta?.err !== null || tx.transaction.message.accountKeys[0]?.pubkey !== wallet)
        continue;
      const instructions = tx.transaction.message.instructions;
      const transfer = instructions.filter(
        (i) => i.program === 'system' && i.parsed?.type === 'transfer',
      );
      if (
        transfer.length !== 1 ||
        transfer[0].parsed.info.source !== wallet ||
        transfer[0].parsed.info.destination !== destination ||
        BigInt(transfer[0].parsed.info.lamports) !== 1000000n
      )
        throw Error('Wrong transfer');
      if (process.argv[4] !== undefined) assert.equal(tx.meta.fee, BigInt(process.argv[4]));
      assert.equal(tx.meta.preBalances[0] - tx.meta.postBalances[0], 1000000n + tx.meta.fee);
      success.push(entry.signature);
    }
    assert.equal(success.length, 1);
    await confirm(success[0]);
    console.log(
      'PASS checked test payer, recipient, 0.001 SOL, exact total debited including fees and one confirmed transaction',
    );
    return;
  }
  assert.equal(process.argv[2], 'prepare');
  assert.equal((await rpc.getBalance(wallet).send()).value, 0n);
  assert.equal((await rpc.getSignaturesForAddress(wallet, { limit: 1 }).send()).length, 0);
  const payer = await generateKeyPairSigner();
  assert.notEqual(payer.address, wallet);
  try {
    const gift = await rpc.requestAirdrop(payer.address, lamports(50000000n)).send();
    await confirm(gift);
  } catch (error) {
    const code = Number(error?.context?.statusCode ?? error?.context?.__code);
    console.error(
      local
        ? 'Local faucet or confirmation unavailable'
        : 'Devnet faucet or confirmation unavailable',
      Number.isFinite(code) ? code : '',
    );
    process.exit(2);
  }
  const mint = await generateKeyPairSigner();
  const space = BigInt(getMintSize());
  const rent = await rpc.getMinimumBalanceForRentExemption(space).send();
  const program = address('TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA');
  const [ata] = await findAssociatedTokenPda({
    owner: wallet,
    mint: mint.address,
    tokenProgram: program,
  });
  const lifetime = (await rpc.getLatestBlockhash({ commitment: 'confirmed' }).send()).value;
  const msg = pipe(
    createTransactionMessage({ version: 0 }),
    (m) => setTransactionMessageFeePayerSigner(payer, m),
    (m) => setTransactionMessageLifetimeUsingBlockhash(lifetime, m),
    (m) =>
      appendTransactionMessageInstructions(
        [
          getTransferSolInstruction({ source: payer, destination: wallet, amount: 10000000n }),
          getCreateAccountInstruction({
            payer,
            newAccount: mint,
            lamports: rent,
            space,
            programAddress: program,
          }),
          getInitializeMint2Instruction(
            { mint: mint.address, decimals: 6, mintAuthority: payer.address },
            { programAddress: program },
          ),
          getCreateAssociatedTokenIdempotentInstruction({
            payer,
            ata,
            owner: wallet,
            mint: mint.address,
            tokenProgram: program,
          }),
          getMintToInstruction(
            { token: ata, mint: mint.address, mintAuthority: payer, amount: 1234567n },
            { programAddress: program },
          ),
          getSetAuthorityInstruction(
            { owned: mint.address, owner: payer, authorityType: 0, newAuthority: null },
            { programAddress: program },
          ),
        ],
        m,
      ),
  );
  assert.equal(await rpc.getGenesisHash().send(), genesis);
  const signed = await signTransactionMessageWithSigners(msg);
  const sig = getSignatureFromTransaction(signed);
  assert.equal(
    await rpc
      .sendTransaction(getBase64EncodedWireTransaction(signed), {
        encoding: 'base64',
        preflightCommitment: 'confirmed',
      })
      .send(),
    sig,
  );
  await confirm(sig);
  assert.equal(
    (await rpc.getTokenAccountBalance(ata, { commitment: 'confirmed' }).send()).value.amount,
    '1234567',
  );
  assert.equal((await rpc.getBalance(wallet, { commitment: 'confirmed' }).send()).value, 10000000n);
  console.log(JSON.stringify({ returnAddress: payer.address, mint: mint.address }));
}
execute().catch((e) => {
  console.error(
    'Test validation failed',
    e.name,
    e.context?.__code ?? '',
    String(e.stack).match(/fund\.mjs:[0-9]+/)?.[0] ?? '',
  );
  process.exitCode = 1;
});

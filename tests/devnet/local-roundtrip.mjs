// Run only on the Agave job. This checks the independent settlement reader
// and the on-device fixture before the (separate) Android UI test.
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import { setTimeout as delay } from 'node:timers/promises';
import {
  address,
  appendTransactionMessageInstructions,
  createSolanaRpc,
  createTransactionMessage,
  generateKeyPairSigner,
  getAddressEncoder,
  getBase64EncodedWireTransaction,
  getSignatureFromTransaction,
  pipe,
  setTransactionMessageFeePayerSigner,
  setTransactionMessageLifetimeUsingBlockhash,
  signTransactionMessageWithSigners,
} from '@solana/kit';
import { getTransferSolInstruction } from '@solana-program/system';
assert.equal(process.env.DIRECT_LOCAL, 'true');
const rpc = createSolanaRpc('https://127.0.0.1:18898/');
assert.equal(await rpc.getGenesisHash().send(), process.env.LEDGER_GENESIS);
const key = await generateKeyPairSigner();
function run(...args) {
  const result = spawnSync(process.execPath, ['tests/devnet/fund.mjs', ...args], {
    stdio: ['pipe', 'pipe', 'inherit'],
    input: Buffer.from(getAddressEncoder().encode(key.address)).toString('base64'),
    encoding: 'utf8',
    timeout: 130000,
  });
  assert.equal(result.status, 0);
  return result.stdout;
}
const { returnAddress } = JSON.parse(run('prepare'));
console.log('PASS independent funding of an ephemeral test account with 0.01 SOL and 1.234567 SPL');
const lifetime = (await rpc.getLatestBlockhash({ commitment: 'confirmed' }).send()).value;
const message = pipe(
  createTransactionMessage({ version: 0 }),
  (m) => setTransactionMessageFeePayerSigner(key, m),
  (m) => setTransactionMessageLifetimeUsingBlockhash(lifetime, m),
  (m) =>
    appendTransactionMessageInstructions(
      [
        getTransferSolInstruction({
          source: key,
          destination: address(returnAddress),
          amount: 1000000n,
        }),
      ],
      m,
    ),
);
const tx = await signTransactionMessageWithSigners(message);
const sig = await rpc
  .sendTransaction(getBase64EncodedWireTransaction(tx), {
    encoding: 'base64',
    preflightCommitment: 'confirmed',
  })
  .send();
assert.equal(getSignatureFromTransaction(tx), sig);
let ok = false;
for (let i = 0; i < 55; i++) {
  const entry = (await rpc.getSignatureStatuses([sig]).send()).value[0];
  if (entry && ['confirmed', 'finalized'].includes(entry.confirmationStatus)) {
    assert.equal(entry.err, null);
    ok = true;
    break;
  }
  await delay(750);
}
assert(ok);
assert.match(run('verify', returnAddress), /^PASS checked test payer/);
console.log(
  'PASS Agave funding and settlement checks, one local 0.001 SOL transfer, no Android assertions',
);

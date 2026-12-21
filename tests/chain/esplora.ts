import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { createServer } from "node:tls";
import { once } from "node:events";
import { randomBytes } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { setTimeout as delay } from "node:timers/promises";
import { BIP32Factory } from "bip32";
import * as ecc from "@bitcoinerlab/secp256k1";
import { networks, payments, Transaction } from "bitcoinjs-lib";
import { bitcoinProvider } from "../../work/upstream/packages/shared/src/direct/bitcoin";
import {
  genesis,
  initialPolicy,
  endpoints,
} from "../../work/upstream/packages/shared/src/direct/endpoints";
import { BITCOIN_NETWORKS } from "../../work/upstream/packages/shared/src/blockchain/bitcoin/networks";
import { createTransferTransaction, sendBitcoin } from "../../work/upstream/packages/shared/src/blockchain/bitcoin/transfer";
import {
  fetchUtxos,
  fetchTransactionHex,
  broadcastTransaction,
  fetchBitcoinAccountBalance,
} from "../../work/upstream/packages/shared/src/api/services/bitcoin";

const [tmp, container] = process.argv.slice(2);
assert.match(container, /^[a-f0-9]{64}$/);
const run = (...args: string[]) =>
  execFileSync(
    "docker",
    [
      "exec",
      container,
      "bitcoin-cli",
      "-regtest",
      "-datadir=/home/bitcoin/.bitcoin",
      ...args,
    ],
    { encoding: "utf8", timeout: 30000 },
  ).trim();
assert.equal(JSON.parse(run("getblockchaininfo")).chain, "regtest");
const chain = "bitcoin-regtest";
const block0 = run("getblockhash", "0");
assert.equal(genesis[chain], block0);
const streams = new Set<any>();
let loseAcknowledgement = false;
let dropped = 0,
  submissions = 0;
// Transport only. Forward the original Esplora HTTP bytes through Docker
// stdin/stdout. No port on the containers is exposed to the LAN or host.
const proxy = createServer(
  {
    key: readFileSync(tmp + "/server.key"),
    cert: readFileSync(tmp + "/server.crt"),
  },
  (socket) => {
    streams.add(socket);
    const pipe = spawn(
      "docker",
      [
        "exec",
        "-i",
        container,
        "bash",
        "-c",
        "exec 4<&0 3<>/dev/tcp/127.0.0.1/3002; cat <&4 >&3 & cat <&3",
      ],
      { stdio: ["pipe", "pipe", "ignore"] },
    );
    pipe.on("exit", () => socket.destroy());
    socket.on("close", () => {
      streams.delete(socket);
      pipe.stdin.end();
      pipe.kill();
    });
    pipe.stdin.on("error", () => socket.destroy());
    socket.on("error", () => pipe.kill());
    let dropNextResponse = false;
    socket.on("data", (chunk) => {
      if (chunk.subarray(0, 9).toString() === "POST /tx ") {
        submissions++;
        dropNextResponse = loseAcknowledgement;
      }
    });
    socket.pipe(pipe.stdin);
    // Forward the original request to Esplora. Cut only the return path,
    // only once, after the real server starts responding to the submission.
    pipe.stdout.on("data", (chunk) => {
      if (dropNextResponse) {
        dropNextResponse = false;
        loseAcknowledgement = false;
        dropped++;
        socket.destroy();
      } else if (!socket.write(chunk)) {
        pipe.stdout.pause();
      }
    });
    socket.on("drain", () => pipe.stdout.resume());
    pipe.stdout.on("end", () => socket.end());
  },
);
proxy.listen(0, "127.0.0.1");
await once(proxy, "listening");
async function waitFor<T>(
  query: () => Promise<T>,
  predicate: (x: T) => boolean,
) {
  for (let n = 0; n < 40; n++) {
    const value = await query();
    if (predicate(value)) return value;
    await delay(800);
  }
  throw Error("Index did not catch up");
}
// Non-sensitive measurements for the integrated sendBitcoin tests.
export let evidence: {
  submissions: number;
  dropped: number;
  spent: string[];
  parents: string[];
  amounts: number[];
  submitted: string;
  confirmed: string;
  destination: string;
  value: number;
  fee: number;
  localFailure: string;
  failure: { success: boolean; txId?: string; error?: string };
  attemptsOnFailure: number;
  pendingOnFailure: string[];
};
try {
  const state = tmp + "/state.json";
  await endpoints.init(
    {
      read: async () => {
        try {
          return readFileSync(state, "utf8");
        } catch (e) {
          if (e.code === "ENOENT") return null;
          throw e;
        }
      },
      write: async (_, data) => writeFileSync(state, data),
    },
    fetch,
  );
  const endpoint = { http: "https://127.0.0.1:" + proxy.address().port };
  await endpoints.save({
    ...initialPolicy(),
    customOnly: true,
    nodes: { [chain]: [endpoint] },
  });
  await endpoints.probe(chain, endpoint);
  console.log(
    "PASS live Esplora HTTPS genesis matches Bitcoin Core block zero",
  );
  const wallet = BIP32Factory(ecc).fromSeed(randomBytes(32), networks.regtest);
  const leaf = (i: number) => wallet.derivePath("m/44'/1'/0'/0/" + i);
  const receive = (i: number) =>
    payments.p2pkh({ pubkey: leaf(i).publicKey, network: networks.regtest })
      .address!;
  const address = receive(0),
    dest = receive(1);
  run("generatetoaddress", "1", address);
  run("generatetoaddress", "100", receive(2));
  const api = bitcoinProvider(chain);
  const coins = await waitFor(
    () => api.utxos(address),
    (list) => list.length > 0,
  );
  assert.equal(coins.length, 1);
  assert.equal(coins[0].satoshis, 5000000000);
  const parent = Transaction.fromHex(await api.hex(coins[0].txid));
  assert.equal(parent.getId(), coins[0].txid);
  const node = leaf(0);
  const created = await createTransferTransaction(
    BITCOIN_NETWORKS[chain],
    { node, address, publicKey: node.publicKey },
    dest,
    0.005,
    fetchUtxos,
    fetchTransactionHex,
  );
  const tx = Transaction.fromHex(created.serializedTx);
  assert.equal(tx.getId(), created.txId);
  const fee = 5000000000 - tx.outs.reduce((n, v) => n + Number(v.value), 0);
  assert.equal(fee, 446);
  const result = await broadcastTransaction(
    chain,
    address,
    created.serializedTx,
  );
  assert(result.success && result.txId === tx.getId());
  assert.deepEqual(JSON.parse(run("getrawmempool")), [created.txId]);
  const before = await waitFor(
    () => api.history(dest),
    (h) => h.items.some((x) => x.id === created.txId),
  );
  assert.equal(
    before.items.find((x) => x.id === created.txId)?.confirmations,
    0,
  );
  console.log(
    "PASS real Esplora UTXO, parent txid, wallet PSBT, 446 sat fee, /tx broadcast and unconfirmed history",
  );
  run("generatetoaddress", "1", receive(2));
  await waitFor(
    () => api.status(created.txId),
    (s) => s.confirmed,
  );
  const after = await api.history(dest);
  assert(
    after.items.some(
      (x) =>
        x.id === created.txId && x.confirmations === 1 && x.amount === 500000,
    ),
  );
  const paid = await fetchBitcoinAccountBalance(chain, dest);
  assert.equal(Number(paid[0].uiAmount), 0.005);
  assert.equal(
    (await api.utxos(address))[0].satoshis,
    5000000000 - 500000 - fee,
  );
  console.log(
    "PASS mined Esplora confirmation, exact amount received and correct change, no external network",
  );
  const second = await createTransferTransaction(
    BITCOIN_NETWORKS[chain],
    { node, address, publicKey: node.publicKey },
    dest,
    0.0023,
    fetchUtxos,
    fetchTransactionHex,
  );
  assert.equal(submissions, 1);
  await endpoints.save({ ...initialPolicy(), customOnly: true, nodes: {} });
  await assert.rejects(
    broadcastTransaction(chain, address, second.serializedTx),
    { code: "BROADCAST_OUTCOME_UNKNOWN" },
  );
  assert.deepEqual(JSON.parse(run("getrawmempool")), []);
  assert.equal(submissions, 1);
  console.log(
    "PASS Esplora unavailable with custom-only, wallet refused, no mempool payment and no POST",
  );
  await endpoints.save({
    ...initialPolicy(),
    customOnly: true,
    nodes: { [chain]: [endpoint] },
  });
  await endpoints.probe(chain, endpoint);
  // Operator explicitly confirms the identical wire bytes after checking the
  // isolated node is empty. Deliberately lose this real HTTP response.
  loseAcknowledgement = true;
  let proved = false;
  try {
    const receipt = await broadcastTransaction(
      chain,
      address,
      second.serializedTx,
    );
    assert.equal(receipt.txId, second.txId);
    assert.equal(receipt.success, true);
    proved = true;
  } catch (error) {
    assert.equal(error.code, "BROADCAST_OUTCOME_UNKNOWN");
  }
  assert.equal(dropped, 1);
  assert.equal(submissions, 2);
  assert.deepEqual(JSON.parse(run("getrawmempool")), [second.txId]);
  await endpoints.save({
    ...initialPolicy(),
    customOnly: true,
    nodes: { [chain]: [endpoint] },
  });
  run("generatetoaddress", "1", receive(2));
  await waitFor(
    () => api.status(second.txId),
    (s) => s.confirmed,
  );
  assert.equal(await api.hex(second.txId), second.serializedTx);
  const inputs = await waitFor(
    () => api.utxos(dest),
    (list) => list.length === 2,
  );
  assert.deepEqual(inputs.map((v) => v.satoshis).sort(), [230000, 500000]);
  console.log(
    "PASS Esplora response lost, exactly one POST, only original txid mined, wallet result",
    proved ? "proved via txid" : "pending verification",
  );
  const spending = leaf(1);
  const bech32 = payments.p2wpkh({
    pubkey: leaf(3).publicKey,
    network: networks.regtest,
  }).address!;
  assert(bech32.startsWith("bcrt1"));
  const multiple = await createTransferTransaction(
    BITCOIN_NETWORKS[chain],
    { node: spending, address: dest, publicKey: spending.publicKey },
    bech32,
    0.006,
    fetchUtxos,
    fetchTransactionHex,
  );
  const parsed = Transaction.fromHex(multiple.serializedTx);
  assert.equal(parsed.ins.length, 2);
  assert.equal(
    730000 - parsed.outs.reduce((n, x) => n + Number(x.value), 0),
    736,
  );
  const last = await broadcastTransaction(chain, dest, multiple.serializedTx);
  assert(last.success && last.txId === multiple.txId);
  assert.equal(submissions, 3);
  run("generatetoaddress", "1", receive(2));
  await waitFor(
    () => api.status(multiple.txId),
    (s) => s.confirmed,
  );
  assert.equal((await api.utxos(bech32))[0].satoshis, 600000);
  assert.equal((await api.utxos(dest))[0].satoshis, 129264);
  assert.deepEqual(JSON.parse(run("getrawmempool")), []);
  console.log(
    "PASS two real Regtest inputs, Bech32 output 600000 sat, change 129264 sat, 736 sat fee and confirmation",
  );

  // Exercise the convenience API too. Its historical unit tests have seven
  // empty it.skip bodies. Use the isolated chain instead of synthetic UTXOs.
  const from = { node, address, publicKey: node.publicKey };
  const target = receive(4);
  let prepared: Transaction | undefined;
  const previousPosts = submissions;
  const refused = await sendBitcoin(
    BITCOIN_NETWORKS[chain], from, target, 0.001,
    fetchUtxos, async (id, sender, raw) => {
      assert.equal(id, chain);
      assert.equal(sender, address);
      prepared = Transaction.fromHex(raw);
      // The operator removes the *only* permitted server after authorizing.
      await endpoints.save({ ...initialPolicy(), customOnly: true, nodes: {} });
      return broadcastTransaction(id, sender, raw);
    }, fetchTransactionHex,
  );
  assert(prepared && !refused.success && refused.error);
  assert.equal(refused.txId, prepared.getId());
  const attemptsOnFailure = submissions - previousPosts;
  const pendingOnFailure = JSON.parse(run("getrawmempool"));
  assert.equal(submissions, 3);
  assert.deepEqual(JSON.parse(run("getrawmempool")), []);
  await endpoints.save({ ...initialPolicy(), customOnly: true, nodes: { [chain]: [endpoint] } });
  await endpoints.probe(chain, endpoint);
  assert.equal((await api.utxos(target)).length, 0);
  console.log("PASS sendBitcoin real input, node removed before submission, failure with correct local txid, no POST");
  const txids = new Set<string>();
  const amounts: number[] = [];
  for (const amount of [0.002, 0.003]) {
    const paid = await sendBitcoin(
      BITCOIN_NETWORKS[chain], from, target, amount,
      fetchUtxos, broadcastTransaction, fetchTransactionHex,
    );
    assert(paid.success && paid.txId && !txids.has(paid.txId));
    txids.add(paid.txId);
    assert.equal(submissions, 3 + txids.size);
    assert.deepEqual(JSON.parse(run("getrawmempool")), [paid.txId]);
    run("generatetoaddress", "1", receive(2));
    await waitFor(() => api.status(paid.txId!), (s) => s.confirmed);
    const received = await waitFor(() => api.utxos(target), (list) => list.length === txids.size);
    const credited = received.find((u) => u.txid === paid.txId)!.satoshis;
    assert.equal(credited, amount * 1e8);
    amounts.push(credited);
  }
  const collector = leaf(4);
  const finalAddress = payments.p2wpkh({ pubkey: leaf(5).publicKey, network: networks.regtest }).address!;
  const sweep = await sendBitcoin(
    BITCOIN_NETWORKS[chain],
    { node: collector, address: target, publicKey: collector.publicKey },
    finalAddress, 0.0045, fetchUtxos, broadcastTransaction, fetchTransactionHex,
  );
  assert(sweep.success && sweep.txId && finalAddress.startsWith("bcrt1"));
  assert.deepEqual(JSON.parse(run("getrawmempool")), [sweep.txId]);
  run("generatetoaddress", "1", receive(2));
  await waitFor(() => api.status(sweep.txId!), (s) => s.confirmed);
  const mined = Transaction.fromHex(await api.hex(sweep.txId));
  assert.equal(mined.getId(), sweep.txId);
  assert.deepEqual(new Set(mined.ins.map((i) => Buffer.from(i.hash).reverse().toString("hex"))), txids);
  assert.equal(mined.ins.length, 2);
  assert.equal((await api.utxos(finalAddress))[0].satoshis, 450000);
  assert.equal((await api.utxos(target))[0].satoshis, 49264);
  assert.equal(submissions, 6);
  evidence = {
    submissions, dropped, attemptsOnFailure, pendingOnFailure, amounts,
    parents: [...txids],
    spent: mined.ins.map((i) => Buffer.from(i.hash).reverse().toString("hex")),
    submitted: sweep.txId,
    confirmed: mined.getId(),
    destination: finalAddress,
    value: (await api.utxos(finalAddress))[0].satoshis,
    fee: amounts.reduce((sum, amount) => sum + amount, 0) -
      mined.outs.reduce((sum, output) => sum + Number(output.value), 0),
    failure: refused,
    localFailure: prepared.getId(),
  };
  assert.deepEqual(JSON.parse(run("getrawmempool")), []);
  console.log("PASS sendBitcoin two mined sends, 200000 and 300000 sat, spend both to Bech32, fee 736 sat, no duplicate");
} finally {
  for (const socket of streams) socket.destroy();
  proxy.close();
}

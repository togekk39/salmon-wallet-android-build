import assert from "node:assert/strict";
import { createServer } from "node:https";
import { connect } from "node:net";
import { readFileSync, writeFileSync } from "node:fs";
import { once } from "node:events";
import { setTimeout as sleep } from "node:timers/promises";
import { generateKeyPairSigner, lamports, createSolanaRpc } from "@solana/kit";
import {
  endpoints,
  genesis,
  initialPolicy,
  RpcEndpointManager,
} from "../../work/upstream/packages/shared/src/direct/endpoints";
import {
  directSolana,
  SolanaRpcProvider,
} from "../../work/upstream/packages/shared/src/direct/rpc";
import {
  solanaBalances,
  solanaHistory,
} from "../../work/upstream/packages/shared/src/direct/solana";
import { confirmSolanaSignature } from "../../work/upstream/packages/shared/src/blockchain/solana/confirm";
import {
  createTransfer,
  estimateFee,
  SOL_ADDRESS,
  resendTransaction,
} from "../../work/upstream/packages/shared/src/blockchain/solana/transfer";

const tmp = process.argv[2];
const base = "http://127.0.0.1:18899";
const local = createSolanaRpc(base);
const chain = "solana-localnet";
const id = await local.getGenesisHash().send();
assert(!Object.values(genesis).includes(id));
const traffic = new Set<string>();
let posts = 0;
const transfers = new Set<string>();
let loseResponse = false;
const server = createServer(
  {
    key: readFileSync(tmp + "/server.key"),
    cert: readFileSync(tmp + "/server.crt"),
  },
  async (req, res) => {
    traffic.add(req.url!);
    // Only failures are injected. All successful results come from Agave.
    if (req.url === "/timeout") return;
    if (req.url === "/bad") {
      res.end("{");
      return;
    }
    if (req.url === "/redirect") {
      res.writeHead(302, { Location: "/forbidden" }).end();
      return;
    }
    if (req.url === "/500" || req.url === "/429") {
      res.writeHead(+req.url.slice(1), { "Retry-After": "2" }).end();
      return;
    }
    const chunks = [];
    for await (const b of req) chunks.push(b);
    const body = Buffer.concat(chunks);
    const json = JSON.parse(body.toString());
    if (req.url === "/malformed" && json.method === "getBalance") {
      res.writeHead(200, { "content-type": "application/json" }).end(
        JSON.stringify({
          id: json.id,
          jsonrpc: "2.0",
          result: { value: "not-a-balance" },
        }),
      );
      return;
    }
    if (json.method === "sendTransaction") {
      posts++;
      transfers.add(json.params[0]);
    }
    const r = await fetch(base, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
    });
    if (loseResponse && json.method === "sendTransaction") {
      loseResponse = false;
      await r.text();
      res.destroy();
      return;
    }
    res
      .writeHead(r.status, { "content-type": "application/json" })
      .end(await r.text());
  },
);
const sockets = new Set<import("node:net").Socket>();
const upgrades: string[] = [];
server.on("upgrade", (req, socket, head) => {
  upgrades.push(req.url!);
  const remote = connect(18900, "127.0.0.1", () => {
    remote.write(
      "GET / HTTP/1.1\r\n" +
        Object.entries(req.headers)
          .map(([k, v]) => k + ": " + v)
          .join("\r\n") +
        "\r\n\r\n",
    );
    remote.write(head);
    socket.pipe(remote).pipe(socket);
  });
  sockets.add(remote);
  remote.on("error", () => socket.destroy());
  socket.on("error", () => remote.destroy());
  remote.on("close", () => {
    sockets.delete(remote);
    socket.destroy();
  });
  socket.on("close", () => remote.destroy());
});
server.listen(0, "127.0.0.1");
await once(server, "listening");
const root = "https://127.0.0.1:" + server.address().port;
const store = {
  read: async (k) => {
    try {
      return readFileSync(tmp + "/" + k, "utf8");
    } catch (e) {
      if (e.code === "ENOENT") return null;
      throw e;
    }
  },
  write: async (k, v) => writeFileSync(tmp + "/" + k, v),
};
const policy = (...urls: string[]) => ({
  ...initialPolicy(),
  customOnly: true,
  nodes: { [chain]: urls.map((http) => ({ http, genesisHash: id })) },
});
const sender = await generateKeyPairSigner(),
  receiver = await generateKeyPairSigner();
const manager = new RpcEndpointManager(650);
await manager.init(store, fetch);
const rpc = new SolanaRpcProvider(chain, manager).rpc;
for (const path of ["429", "500", "timeout", "bad", "redirect", "malformed"]) {
  await manager.save(policy(root + "/" + path, root));
  assert.equal((await rpc.getBalance(sender.address).send()).value, 0n);
  assert(traffic.has("/" + path) && !traffic.has("/forbidden"));
  console.log("PASS real failover after " + path);
}
await manager.save({
  ...policy(root + "/500", root + "/forbidden"),
  failover: false,
});
await assert.rejects(rpc.getBalance(sender.address).send());
assert(!traffic.has("/forbidden"));
assert.equal(manager.status(chain, manager.list(chain)[0]).failures, 3);
assert(manager.status(chain, manager.list(chain)[0]).until > Date.now());
await assert.rejects(
  new SolanaRpcProvider("solana-mainnet", manager).rpc
    .getBalance(sender.address)
    .send(),
  /restricted/,
);
// Public profiles can fail DNS. Their fallback must still reject a local ledger.
const testnet = "solana-testnet";
const publicPolicy = (...urls: string[]) => ({
  ...initialPolicy(),
  customOnly: true,
  nodes: { [testnet]: urls.map((http) => ({ http })) },
});
await manager.save(publicPolicy("https://no-such-host.invalid", root));
await assert.rejects(
  new SolanaRpcProvider(testnet, manager).rpc.getBalance(sender.address).send(),
  /wrongChain/,
);
assert.equal(
  manager.status(testnet, manager.list(testnet)[0]).state,
  "offline",
);
assert.equal(
  manager.status(testnet, manager.list(testnet)[1]).state,
  "wrongChain",
);
await assert.rejects(manager.save(policy("https://example.org")));
await assert.rejects(
  manager.save({ ...policy(), nodes: { [chain]: [{ http: root }] } }),
);
await assert.rejects(
  manager.save({
    ...policy(),
    nodes: { [chain]: [{ http: root, genesisHash: genesis[testnet] }] },
  }),
);
await assert.rejects(
  manager.save({
    ...policy(),
    nodes: {
      [chain]: [
        { http: root, genesisHash: id },
        { http: root + "/2", genesisHash: sender.address },
      ],
    },
  }),
);
await manager.save({
  ...policy(),
  nodes: { [chain]: [{ http: root, genesisHash: sender.address }] },
});
await assert.rejects(
  manager.probe(chain, { http: root, genesisHash: id }),
  /restricted/,
);
await assert.rejects(rpc.getBalance(sender.address).send(), /wrongChain/);
console.log(
  "PASS local genesis pin, public-network isolation, loopback-only and mismatched fallback rejected",
);
console.log(
  "PASS DNS failure, no automatic switch, custom-only, circuit breaker",
);
await manager.save({
  ...policy(root),
  nodes: { "solana-devnet": [{ http: root }] },
});
await assert.rejects(
  new SolanaRpcProvider("solana-devnet", manager).rpc
    .getBalance(sender.address)
    .send(),
  /wrongChain/,
);
for (const host of [
  "static.salmonwallet.io",
  "api.salmonwallet.io.",
  "te4x28v8e0.execute-api.us-east-1.amazonaws.com",
  "vdlgzf8qjd.execute-api.us-east-1.amazonaws.com",
  "d1fh2pwo7kzely.cloudfront.net",
]) {
  await assert.rejects(manager.save(publicPolicy("https://" + host)));
}
console.log("PASS wrong network and forbidden endpoints");
await manager.save(policy(root));
await endpoints.init(store, fetch);
assert(endpoints.current.customOnly && endpoints.list(chain).length === 1);
const provider = directSolana(chain);
const r = provider.rpc;
for (const name of ["one", "two"]) {
  const previous = endpoints.signal;
  const http = root + "/" + name;
  const ws = root.replace("https:", "wss:") + "/ws-" + name;
  await endpoints.save({
    ...policy(),
    nodes: { [chain]: [{ http, ws, genesisHash: id }] },
  });
  assert(previous.aborted);
  traffic.clear();
  upgrades.length = 0;
  assert.equal(directSolana(chain).rpc, r);
  assert.equal((await r.getBalance(sender.address).send()).value, 0n);
  const cancel = new AbortController();
  await provider.subscriptions
    .accountNotifications(receiver.address, {
      encoding: "base64",
      commitment: "confirmed",
    })
    .subscribe({ abortSignal: cancel.signal });
  cancel.abort();
  assert.deepEqual([...traffic], ["/" + name]);
  assert.deepEqual(upgrades, ["/ws-" + name]);
}
await endpoints.save(policy(root));
console.log(
  "PASS cached client routes only to newly approved HTTPS and WSS paths after policy replacement",
);
async function settled(sig: string) {
  for (let i = 0; i < 45; i++) {
    const state = (
      await r
        .getSignatureStatuses([sig], { searchTransactionHistory: true })
        .send()
    ).value[0];
    if (state?.err) throw Error("ledger rejected transaction");
    if (["confirmed", "finalized"].includes(state?.confirmationStatus)) return;
    await sleep(300);
  }
  throw Error("timeout waiting for ledger");
}
async function confirmed(result) {
  const { txId, wireTransaction, lastValidBlockHeight } = result;
  await confirmSolanaSignature(
    { rpc: r, rpcSubscriptions: provider.subscriptions },
    txId,
    lastValidBlockHeight,
    {
      resend: async () => {
        const status = (
          await r
            .getSignatureStatuses([txId], { searchTransactionHistory: true })
            .send()
        ).value[0];
        if (status === null) await resendTransaction(r, wireTransaction);
      },
    },
  );
  await settled(txId);
}
const airdrop = await r
  .requestAirdrop(sender.address, lamports(2_000_000_000n))
  .send();
await settled(airdrop);
const checkBalance = async (who) =>
  (await solanaBalances(chain, who))[0].amount;
assert.equal(await checkBalance(sender.address), 2e9);
assert.equal(await checkBalance(receiver.address), 0);
const rent = await r.getMinimumBalanceForRentExemption(0n).send();
assert(rent > 0n);
const multiple = await r
  .getMultipleAccounts([sender.address, receiver.address], {
    encoding: "base64",
  })
  .send();
assert.equal(multiple.value[0].lamports, 2_000_000_000n);
console.log("PASS SOL, token program scans, multiple accounts and rent");
const signal = AbortSignal.timeout(100000);
const stream = await provider.subscriptions
  .accountNotifications(receiver.address, {
    encoding: "base64",
    commitment: "confirmed",
  })
  .subscribe({ abortSignal: signal });
const event = stream[Symbol.asyncIterator]().next();
const fee = await estimateFee(r, sender, receiver.address, SOL_ADDRESS, 0.01, {
  version: 0,
  review: true,
});
assert(fee > 0 && posts === 0);
loseResponse = true;
const payment = await createTransfer(
  r,
  sender,
  receiver.address,
  SOL_ADDRESS,
  0.01,
  {
    version: 0,
    review: true,
  },
);
await confirmed(payment);
assert(!loseResponse);
assert.equal(await checkBalance(receiver.address), 1e7);
assert.equal(transfers.size, 1);
assert.equal((await event).value.value.lamports, 10000000n);
const history = await solanaHistory(chain, receiver.address);
assert(
  history.transactions.some(
    (t) => t.signature === payment.txId && t.type === "receive",
  ),
);
console.log(
  "PASS on-device fee, SOL signing, one unique signed payload despite lost RPC response, confirmation, accountSubscribe and history",
);
import {
  appendTransactionMessageInstructions,
  createTransactionMessage,
  pipe,
  setTransactionMessageFeePayerSigner,
  setTransactionMessageLifetimeUsingBlockhash,
  signTransactionMessageWithSigners,
  getBase64EncodedWireTransaction,
  getSignatureFromTransaction,
} from "@solana/kit";
import { WRAPPED_SOL_ROUTE } from "../../work/upstream/packages/shared/src/utils/balance";
import {
  getCreateAccountInstruction,
  getTransferSolInstruction,
} from "@solana-program/system";
import {
  TOKEN_2022_PROGRAM_ADDRESS,
  getInitializeTransferFeeConfigInstruction,
  getInitializeScaledUiAmountMintInstruction,
  getInitializeNonTransferableMintInstruction,
  getInitializeAccount3Instruction,
  getCloseAccountInstruction,
  getSyncNativeInstruction,
  getTokenSize,
  getMintSize,
  getInitializeTokenMetadataInstruction,
  getSetAuthorityInstruction,
  getPreInitializeInstructionsForMintExtensions,
  getPauseInstruction,
  getInitializeTransferHookInstruction,
  getInitializeMint2Instruction,
  findAssociatedTokenPda,
  getCreateAssociatedTokenIdempotentInstruction,
  getMintToInstruction,
} from "@solana-program/token-2022";
import { SPL } from "../../work/upstream/packages/shared/src/direct/solana";
const opts = { version: 0, review: true };
await assert.rejects(
  createTransfer(r, sender, receiver.address, SOL_ADDRESS, 0.01, opts),
  /direct.simulation/,
);
await estimateFee(r, sender, receiver.address, SOL_ADDRESS, 0.01, opts);
await assert.rejects(
  createTransfer(r, sender, receiver.address, SOL_ADDRESS, 0.02, opts),
  /direct.simulation/,
);
await assert.rejects(
  estimateFee(r, sender, receiver.address, SOL_ADDRESS, 50, opts),
  /direct.simulation/,
);
assert.equal(transfers.size, 1);
console.log(
  "PASS prevent replay, changed intent and failed simulation before signing",
);
const dropped = stream[Symbol.asyncIterator]()
  .next()
  .catch(() => ({ done: true }));
for (const socket of sockets) socket.destroy();
assert(
  (await Promise.race([dropped, sleep(4000).then(() => ({ done: false }))]))
    .done,
);
const reopened = await provider.subscriptions
  .accountNotifications(sender.address, {
    encoding: "base64",
    commitment: "confirmed",
  })
  .subscribe({ abortSignal: AbortSignal.timeout(12000) });
const back = reopened[Symbol.asyncIterator]().next();
async function submit(ix) {
  const latest = (await r.getLatestBlockhash().send()).value;
  const msg = pipe(
    createTransactionMessage({ version: 0 }),
    (m) => setTransactionMessageFeePayerSigner(sender, m),
    (m) => setTransactionMessageLifetimeUsingBlockhash(latest, m),
    (m) => appendTransactionMessageInstructions(ix, m),
  );
  const signed = await signTransactionMessageWithSigners(msg);
  const sig = getSignatureFromTransaction(signed);
  const session = await provider.subscriptions
    .signatureNotifications(sig, { commitment: "confirmed" })
    .subscribe({ abortSignal: AbortSignal.timeout(15000) });
  const report = session[Symbol.asyncIterator]().next();
  const result = await r
    .sendTransaction(getBase64EncodedWireTransaction(signed), {
      encoding: "base64",
      preflightCommitment: "confirmed",
    })
    .send();
  assert.equal(sig, result);
  await settled(sig);
  assert.equal((await report).value.value.err, null);
  return sig;
}
for (const [program, mode] of [
  [SPL, "plain"],
  [TOKEN_2022_PROGRAM_ADDRESS, "plain"],
  [TOKEN_2022_PROGRAM_ADDRESS, "fee"],
  [TOKEN_2022_PROGRAM_ADDRESS, "scaled"],
  [TOKEN_2022_PROGRAM_ADDRESS, "blocked"],
  [TOKEN_2022_PROGRAM_ADDRESS, "stock"],
  [TOKEN_2022_PROGRAM_ADDRESS, "hook"],
]) {
  const stock = mode === "stock",
    hook = mode === "hook";
  const blocked = mode === "blocked",
    charged = mode === "fee",
    scaled = mode === "scaled" || stock;
  const schedule = {
    epoch: 0n,
    maximumFee: 100000n,
    transferFeeBasisPoints: 100,
  };
  const ext = blocked
    ? [{ __kind: "NonTransferable" }]
    : charged
      ? [
          {
            __kind: "TransferFeeConfig",
            transferFeeConfigAuthority: sender.address,
            withdrawWithheldAuthority: sender.address,
            withheldAmount: 0n,
            olderTransferFee: schedule,
            newerTransferFee: schedule,
          },
        ]
      : scaled
        ? [
            {
              __kind: "ScaledUiAmountConfig",
              authority: sender.address,
              multiplier: 2,
              newMultiplier: 2,
              newMultiplierEffectiveTimestamp: 0n,
            },
          ]
        : undefined;
  const mint = await generateKeyPairSigner();
  const issuer = stock
    ? [
        { __kind: "PausableConfig", authority: sender.address, paused: false },
        { __kind: "DefaultAccountState", state: 1 },
        {
          __kind: "ConfidentialTransferMint",
          authority: sender.address,
          autoApproveNewAccounts: true,
          auditorElgamalPubkey: null,
        },
        { __kind: "PermanentDelegate", delegate: sender.address },
        {
          __kind: "MetadataPointer",
          authority: sender.address,
          metadataAddress: mint.address,
        },
      ]
    : [];
  const transferHook = {
    __kind: "TransferHook",
    authority: sender.address,
    programId: hook ? receiver.address : "11111111111111111111111111111111",
  };
  const mintExtensions =
    stock || hook ? [...(ext ?? []), ...issuer, transferHook] : ext;
  const space = BigInt(getMintSize(mintExtensions));
  const rent = await r.getMinimumBalanceForRentExemption(space).send();
  const [ata] = await findAssociatedTokenPda({
    owner: sender.address,
    mint: mint.address,
    tokenProgram: program,
  });
  const notify = await provider.subscriptions
    .programNotifications(program, {
      encoding: "base64",
      commitment: "confirmed",
    })
    .subscribe({ abortSignal: AbortSignal.timeout(14000) });
  const change = notify[Symbol.asyncIterator]().next();
  await submit([
    getCreateAccountInstruction({
      payer: sender,
      newAccount: mint,
      lamports: rent,
      space,
      programAddress: program,
    }),
    ...getPreInitializeInstructionsForMintExtensions(mint.address, issuer),
    ...(stock || hook
      ? [
          getInitializeTransferHookInstruction({
            mint: mint.address,
            authority: sender.address,
            programId: hook ? receiver.address : null,
          }),
        ]
      : []),
    ...(blocked
      ? [getInitializeNonTransferableMintInstruction({ mint: mint.address })]
      : []),
    ...(charged
      ? [
          getInitializeTransferFeeConfigInstruction({
            mint: mint.address,
            transferFeeConfigAuthority: sender.address,
            withdrawWithheldAuthority: sender.address,
            transferFeeBasisPoints: 100,
            maximumFee: 100000n,
          }),
        ]
      : []),
    ...(scaled
      ? [
          getInitializeScaledUiAmountMintInstruction({
            mint: mint.address,
            authority: sender.address,
            multiplier: 2,
          }),
        ]
      : []),
    getInitializeMint2Instruction(
      {
        mint: mint.address,
        decimals: stock ? 8 : 6,
        mintAuthority: sender.address,
      },
      { programAddress: program },
    ),
    getCreateAssociatedTokenIdempotentInstruction({
      payer: sender,
      ata,
      owner: sender.address,
      mint: mint.address,
      tokenProgram: program,
    }),
    getMintToInstruction(
      {
        mint: mint.address,
        token: ata,
        mintAuthority: sender,
        amount: 5_000_000n,
      },
      { programAddress: program },
    ),
  ]);
  assert.equal((await change).value.value.account.owner, program);
  assert((await back).value.value.lamports > 0n);
  const before = posts,
    unique = transfers.size;
  let costs;
  const requested = stock ? "0.02469134" : scaled ? "2.469134" : "1.234567";
  const transferOptions = {
    ...opts,
    decimals: stock ? 8 : 6,
    amountText: requested,
    onCosts: (value) => {
      costs = value;
    },
  };
  const quote = () =>
    estimateFee(
      r,
      sender,
      receiver.address,
      mint.address,
      Number(requested),
      transferOptions,
    );
  if (blocked || hook) {
    await assert.rejects(
      quote(),
      hook ? /direct.hook/ : /direct.nonTransferable/,
    );
    assert.equal(posts, before);
    console.log(
      "PASS on-chain " +
        (hook ? "active transfer hook" : "NonTransferable") +
        " refused before signing",
    );
    continue;
  }
  assert((await quote()) > 0);
  const transfer = await createTransfer(
    r,
    sender,
    receiver.address,
    mint.address,
    Number(requested),
    transferOptions,
  );
  await confirmed(transfer);
  assert.equal(transfers.size, unique + 1);
  const [dest] = await findAssociatedTokenPda({
    owner: receiver.address,
    mint: mint.address,
    tokenProgram: program,
  });
  const actualRent = (
    await r
      .getAccountInfo(dest, { encoding: "base64", commitment: "confirmed" })
      .send()
  ).value.lamports;
  assert.equal(costs.rentLamports, actualRent.toString());
  if (stock) assert.equal(costs.permanentDelegate, sender.address);
  assert.equal(costs.rawUnits, "1234567");
  assert.equal(costs.withheldUnits, charged ? "12346" : "0");
  const net = charged ? 1222221 : 1234567;
  assert.equal(
    (await r.getTokenAccountBalance(dest, { commitment: "confirmed" }).send())
      .value.amount,
    String(net),
  );
  const balances = await solanaBalances(chain, receiver.address);
  assert.equal(balances.find((b) => b.mint === mint.address).amount, net);
  if (scaled)
    assert.equal(
      Number(balances.find((b) => b.mint === mint.address).uiAmount),
      Number(requested),
    );
  const rows = await solanaHistory(chain, receiver.address);
  assert(
    rows.transactions.some(
      (t) =>
        t.signature === transfer.txId &&
        t.inputs.some(
          (i) => i.contract === mint.address && i.amount === String(net),
        ),
    ),
  );
  // The recipient owner is not among this transaction's account metas.
  const tokenOnly = await submit([
    getMintToInstruction(
      { mint: mint.address, token: dest, mintAuthority: sender, amount: 11n },
      { programAddress: program },
    ),
  ]);
  const ownerHistory = await r
    .getSignaturesForAddress(receiver.address, { commitment: "confirmed" })
    .send();
  assert(!ownerHistory.some((row) => row.signature === tokenOnly));
  const indexed = await solanaHistory(chain, receiver.address, { limit: 1 });
  assert.equal(indexed.transactions[0].signature, tokenOnly);
  assert(
    indexed.transactions[0].inputs.some(
      (i) => i.contract === mint.address && i.amount === "11",
    ),
  );
  assert(indexed.hasMore && indexed.oldestSignature);
  const next = await solanaHistory(chain, receiver.address, {
    limit: 1,
    before: indexed.oldestSignature,
  });
  assert.equal(next.transactions[0].signature, transfer.txId);
  console.log(
    "PASS token-only history missing from main address, exact delta and pagination",
  );
  if (stock) {
    await submit([
      getPauseInstruction({ mint: mint.address, authority: sender }),
    ]);
    await sleep(500);
    const count = posts;
    await assert.rejects(quote(), /direct.paused/);
    assert.equal(posts, count);
    console.log(
      "PASS scaled 8-decimal transparent transfer with issuer controls, exact ATA rent, delegate disclosure and live pause refusal",
    );
  }
  if (mode === "plain" || charged) {
    // Auxiliary accounts belong to the receiver but are not their ATA.
    const aux = await generateKeyPairSigner();
    const size = BigInt(
      getTokenSize(
        charged
          ? [{ __kind: "TransferFeeAmount", withheldAmount: 0n }]
          : undefined,
      ),
    );
    await submit([
      getCreateAccountInstruction({
        payer: sender,
        newAccount: aux,
        lamports: await r.getMinimumBalanceForRentExemption(size).send(),
        space: size,
        programAddress: program,
      }),
      getInitializeAccount3Instruction(
        { account: aux.address, mint: mint.address, owner: receiver.address },
        { programAddress: program },
      ),
    ]);
    const hidden = await submit([
      getMintToInstruction(
        {
          mint: mint.address,
          token: aux.address,
          mintAuthority: sender,
          amount: 1_000_001n,
        },
        { programAddress: program },
      ),
    ]);
    const sum = net + 11 + 1000001;
    const all = (sum / 1e6).toFixed(6);
    assert.equal(
      (await solanaBalances(chain, receiver.address)).find(
        (i) => i.mint === mint.address,
      ).amount,
      sum,
    );
    const fromBoth = { ...transferOptions, amountText: all };
    const readRaw = async (a) =>
      BigInt(
        (await r.getTokenAccountBalance(a, { commitment: "confirmed" }).send())
          .value.amount,
      );
    const beforeRaw = await readRaw(ata);
    assert(
      (await estimateFee(
        r,
        receiver,
        sender.address,
        mint.address,
        Number(all),
        fromBoth,
      )) > 0,
    );
    const totalFee = charged
      ? Math.ceil((net + 11) / 100) + Math.ceil(1000001 / 100)
      : 0;
    assert.equal(costs.withheldUnits, String(totalFee));
    await confirmed(
      await createTransfer(
        r,
        receiver,
        sender.address,
        mint.address,
        Number(all),
        fromBoth,
      ),
    );
    assert.equal(await readRaw(dest), 0n);
    assert.equal(await readRaw(aux.address), 0n);
    assert.equal((await readRaw(ata)) - beforeRaw, BigInt(sum - totalFee));
    await submit([
      getCloseAccountInstruction(
        {
          account: aux.address,
          destination: receiver.address,
          owner: receiver,
        },
        { programAddress: program },
      ),
    ]);
    assert.equal(
      (
        await r
          .getAccountInfo(aux.address, {
            encoding: "base64",
            commitment: "confirmed",
          })
          .send()
      ).value,
      null,
    );
    assert(
      !(
        await r
          .getSignaturesForAddress(receiver.address, {
            commitment: "confirmed",
          })
          .send()
      ).some((i) => i.signature === hidden),
    );
    let cursor;
    const visited = new Set<string>();
    for (let n = 0; n < 8; n++) {
      const slice = await solanaHistory(chain, receiver.address, {
        limit: 1,
        before: cursor,
      });
      const row = slice.transactions[0];
      assert(row && !visited.has(row.signature));
      visited.add(row.signature);
      if (row.signature === hidden) {
        assert(
          row.inputs.some(
            (i) => i.contract === mint.address && i.amount === "1000001",
          ),
        );
        break;
      }
      assert(slice.hasMore && slice.oldestSignature);
      cursor = slice.oldestSignature;
    }
    assert(visited.has(hidden));
    console.log(
      "PASS non-ATA + ATA atomic transfer, independent fee rounding and closed-account history pagination",
      program === SPL ? "SPL" : "Token-2022",
      mode,
    );
  }
  console.log(
    "PASS " +
      (program === SPL ? "SPL" : "Token-2022") +
      " " +
      mode +
      " ATA creation and exact rent, transfer checked, exact balance and history",
  );
}

const [wrapped] = await findAssociatedTokenPda({
  owner: sender.address,
  mint: SOL_ADDRESS,
  tokenProgram: SPL,
});
await submit([
  getCreateAssociatedTokenIdempotentInstruction({
    payer: sender,
    ata: wrapped,
    owner: sender.address,
    mint: SOL_ADDRESS,
    tokenProgram: SPL,
  }),
  getTransferSolInstruction({
    source: sender,
    destination: wrapped,
    amount: 5_000_000n,
  }),
  getSyncNativeInstruction({ account: wrapped }, { programAddress: SPL }),
]);
const nativeBefore = await checkBalance(receiver.address);
const wrappedOpts = { ...opts, amountText: "0.002", decimals: 9 };
assert(
  (await estimateFee(
    r,
    sender,
    receiver.address,
    WRAPPED_SOL_ROUTE,
    0.002,
    wrappedOpts,
  )) > 0,
);
await confirmed(
  await createTransfer(
    r,
    sender,
    receiver.address,
    WRAPPED_SOL_ROUTE,
    0.002,
    wrappedOpts,
  ),
);
const mixed = await solanaBalances(chain, receiver.address);
assert.equal(mixed[0].amount, nativeBefore);
assert.equal(mixed.find((i) => i.mint === SOL_ADDRESS).amount, 2000000);
assert.equal(
  (await r.getTokenAccountBalance(wrapped, { commitment: "confirmed" }).send())
    .value.amount,
  "3000000",
);
console.log(
  "PASS independent wrapped SOL balance, checked SPL transfer, native balance unchanged",
);
console.log(
  "PASS WebSocket disconnect, resubscribe, programSubscribe, signatureSubscribe",
);
const { getStakeAccounts } =
  await import("../../work/upstream/packages/shared/src/api/services/staking");
const { StakeProgram, PublicKey, Authorized } = await import("@solana/web3.js");
const stake = await generateKeyPairSigner();
const stakeOwner = new PublicKey(sender.address);
const principal = 50000000;
const stakeTx = StakeProgram.createAccount({
  fromPubkey: stakeOwner,
  stakePubkey: new PublicKey(stake.address),
  authorized: new Authorized(stakeOwner, stakeOwner),
  lamports: principal,
});
await submit(
  stakeTx.instructions.map((ix) => ({
    programAddress: ix.programId.toBase58(),
    data: ix.data,
    accounts: ix.keys.map((k) => ({
      address: k.pubkey.toBase58(),
      role: (k.isWritable ? 1 : 0) + (k.isSigner ? 2 : 0),
      ...(k.isSigner
        ? { signer: k.pubkey.equals(stakeOwner) ? sender : stake }
        : {}),
    })),
  })),
);
const readStake = await getStakeAccounts(chain, sender.address);
const firstStake = readStake.data.find((s) => s.address === stake.address);
assert.equal(firstStake?.lamports, String(principal));
assert.equal(firstStake.state, "inactive");
assert.equal((await getStakeAccounts(chain, receiver.address)).data.length, 0);
console.log(
  "PASS real initialized stake account, withdrawer filter, balance and epoch read",
);
const nft = await generateKeyPairSigner();
const pointer = {
  __kind: "MetadataPointer",
  authority: sender.address,
  metadataAddress: nft.address,
};
const original = BigInt(getMintSize([pointer]));
const [token] = await findAssociatedTokenPda({
  owner: sender.address,
  mint: nft.address,
  tokenProgram: TOKEN_2022_PROGRAM_ADDRESS,
});
await submit([
  getCreateAccountInstruction({
    payer: sender,
    newAccount: nft,
    space: original,
    lamports: await r.getMinimumBalanceForRentExemption(original + 512n).send(),
    programAddress: TOKEN_2022_PROGRAM_ADDRESS,
  }),
  ...getPreInitializeInstructionsForMintExtensions(nft.address, [pointer]),
  getInitializeMint2Instruction({
    mint: nft.address,
    decimals: 0,
    mintAuthority: sender.address,
  }),
  getInitializeTokenMetadataInstruction({
    metadata: nft.address,
    updateAuthority: sender.address,
    mint: nft.address,
    mintAuthority: sender,
    name: "Agave local collectible",
    symbol: "LOCAL",
    uri: "https://example.invalid/test-collectible",
  }),
  getCreateAssociatedTokenIdempotentInstruction({
    payer: sender,
    ata: token,
    owner: sender.address,
    mint: nft.address,
    tokenProgram: TOKEN_2022_PROGRAM_ADDRESS,
  }),
  getMintToInstruction({
    mint: nft.address,
    token,
    mintAuthority: sender,
    amount: 1n,
  }),
  getSetAuthorityInstruction({
    owned: nft.address,
    owner: sender,
    authorityType: 0,
    newAuthority: null,
  }),
]);
const { getSolanaNfts } =
  await import("../../work/upstream/packages/shared/src/api/services/solana-nft");
const { createBurnTransaction } =
  await import("../../work/upstream/packages/shared/src/api/services/nft-burn");
const { createNftTransferTransaction } =
  await import("../../work/upstream/packages/shared/src/api/services/nft-transfer");
const view = await getSolanaNfts(chain, sender.address, false);
assert.equal(view.nfts.length, 1);
assert.equal(view.nfts[0].mint.address, nft.address);
assert.equal(view.nfts[0].name, "Agave local collectible");
assert.equal(
  (await getSolanaNfts(chain, receiver.address, false)).nfts.length,
  0,
);
await assert.rejects(
  createBurnTransaction(
    { mintAddress: nft.address, ownerAddress: receiver.address },
    chain,
  ),
);
await assert.rejects(
  createNftTransferTransaction(
    {
      mintAddress: nft.address,
      ownerAddress: receiver.address,
      destinationAddress: sender.address,
    },
    chain,
  ),
);
console.log(
  "PASS Token-2022 collectible with on-chain metadata, supply one, revoked mint authority and wrong-owner refusal",
);

// Refusal is exercised through the actual REST interceptors. The loopback server
// would see a URL if a legacy request escaped.
const { apiClient, staticApiClient } =
  await import("../../work/upstream/packages/shared/src/api/client");
for (const client of [apiClient, staticApiClient]) {
  await assert.rejects(
    client.get(root + "/forbidden"),
    (e) => e.code === "OFFICIAL_SERVICE_DISABLED",
  );
}
assert(!traffic.has("/forbidden"));
console.log(
  "PASS both legacy REST clients rejected absolute URLs without network",
);
const { optionalPrices } =
  await import("../../work/upstream/packages/shared/src/direct/market");
const originalPolicy = endpoints.current;
const originalItems = await solanaBalances(chain, receiver.address);
const deniedPrices = new Set<string>();
await endpoints.init(store, async (url, init) => {
  if (
    typeof url === "string" &&
    /^https:\/\/api\.(jup\.ag|coingecko\.com)\//.test(url)
  ) {
    assert(!url.includes(receiver.address) && !url.includes(sender.address));
    deniedPrices.add(new URL(url).host);
    return fetch(root + "/500", init);
  }
  return fetch(url, init);
});
for (const prices of ["jupiter", "coingecko"]) {
  await endpoints.save({ ...originalPolicy, customOnly: false, prices });
  assert.deepEqual(
    await optionalPrices("solana-mainnet", originalItems),
    originalItems,
  );
  assert.equal(await checkBalance(receiver.address), nativeBefore);
}
assert.equal(deniedPrices.size, 2);
console.log(
  "PASS pricing HTTP failures keep actual test balances intact without disclosing wallet addresses",
);
await endpoints.save(originalPolicy);
await estimateFee(r, sender, receiver.address, SOL_ADDRESS, 0.01, opts);
const revisionPosts = posts;
await endpoints.save({
  ...policy(),
  customOnly: true,
  prices: "jupiter",
  images: true,
  merchants: true,
});
assert.equal(endpoints.optional, null);
await assert.rejects(r.getBalance(sender.address).send(), /restricted/);
await assert.rejects(
  createTransfer(r, sender, receiver.address, SOL_ADDRESS, 0.01, opts),
  /direct.simulation/,
);
assert.equal(posts, revisionPosts);
await endpoints.save(originalPolicy);
console.log(
  "PASS policy change invalidates pending review and disables all optional providers",
);
import { signTransaction, getTransactionDecoder } from "@solana/kit";
import { buildPowerup } from "../../work/upstream/packages/shared/src/powerups/backend/api";
import { getPowerupAvailability } from "../../work/upstream/packages/shared/src/api/services/powerups";
import {
  parsePowerupSwitches,
  toPowerupAllowlist,
} from "../../work/upstream/packages/shared/src/utils/powerup-switches";
const catalog = async (network) =>
  toPowerupAllowlist(
    parsePowerupSwitches(await getPowerupAvailability(network)),
  );
assert((await catalog("solana-mainnet")).enabled.includes("skr"));
assert(!(await catalog("solana-devnet")).enabled.includes("skr"));
assert(!(await catalog("solana-mainnet")).enabled.includes("swap"));
console.log(
  "PASS local catalogue exposes SKR only on mainnet with optional swap off",
);
const note = "Agave · 公開測試 ✨";
const envelope = await buildPowerup("memo", chain, {
  publicKey: sender.address,
  note,
});
assert.equal(envelope.noteBytes, Buffer.byteLength(note));
assert.equal(envelope.note, note);
assert.equal(envelope.salmonFee, null);
await assert.rejects(
  buildPowerup("memo", chain, {
    publicKey: sender.address,
    note: "測".repeat(86),
  }),
);
await assert.rejects(
  buildPowerup("unknown", chain, { publicKey: sender.address, note }),
);
const wire = getTransactionDecoder().decode(
  Buffer.from(envelope.transaction, "base64"),
);
const signedMemo = await signTransaction([sender.keyPair], wire);
const memoSig = await r
  .sendTransaction(getBase64EncodedWireTransaction(signedMemo), {
    encoding: "base64",
    preflightCommitment: "confirmed",
  })
  .send();
assert.equal(memoSig, getSignatureFromTransaction(signedMemo));
await settled(memoSig);
const recorded = await r
  .getTransaction(memoSig, {
    encoding: "jsonParsed",
    maxSupportedTransactionVersion: 0,
    commitment: "confirmed",
  })
  .send();
assert.equal(recorded.meta.err, null);
assert.equal(recorded.transaction.message.instructions.length, 1);
const [memoIx] = recorded.transaction.message.instructions;
assert.equal(memoIx.programId, "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr");
assert.equal(memoIx.parsed, note);
assert.equal(
  recorded.meta.preBalances[0] - recorded.meta.postBalances[0],
  recorded.meta.fee,
);
console.log(
  "PASS device-built UTF-8 Memo, exact content on Agave, only fee debited and oversized input refused",
);
if (process.env.METADATA_TEST === "true") {
  const { classic, compressed } = await import("./classic");
  await classic({ r, sender, receiver, submit, settled, chain, genesisHash: id });
  await classic({ r, sender, receiver, submit, settled, chain, genesisHash: id }, true);
  await compressed({ r, sender, receiver, submit, settled, chain, genesisHash: id });
}
const previous = posts;
const expired = await r.getLatestBlockhash().send();
await estimateFee(r, sender, receiver.address, SOL_ADDRESS, 0.01, opts);
const end = Date.now() + 160000;
while (
  (await r.getBlockHeight({ commitment: "confirmed" }).send()) <
  expired.value.lastValidBlockHeight + 12n
) {
  assert(Date.now() < end);
  await sleep(1500);
}
await assert.rejects(
  createTransfer(r, sender, receiver.address, SOL_ADDRESS, 0.01, opts),
  /direct.simulation/,
);
assert.equal(posts, previous);
console.log(
  "PASS expired ledger blockhash refused without submission or replacement",
);
server.close();
process.exit(0);

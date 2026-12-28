// Copied into a clean, pinned checkout after frozen installation. Never echo
// the worker's environment, RPC responses, test credentials or raw Vitest output.
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';
import assert from 'node:assert/strict';
import { Keypair } from '@solana/web3.js';

const endpoint = 'http://127.0.0.1:18899';
async function rpc(method, ...params) {
  const res = await fetch(endpoint, {
    redirect: 'error', method: 'POST', signal: AbortSignal.timeout(10000),
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({jsonrpc:'2.0',id:1,method,params}),
  });
  if (!res.ok) throw Error(method);
  const body = await res.json();
  if (body.id !== 1 || body.jsonrpc !== '2.0' || body.error || !('result' in body)) throw Error(method);
  return body.result;
}
async function funding(pubkey) {
  await rpc('requestAirdrop', pubkey, 1000000000);
  for (let i=0;i<80;i++) {
    if ((await rpc('getBalance',pubkey,{commitment:'finalized'})).value===1000000000) return;
    await sleep(500);
  }
  throw Error('funding');
}
async function execute() {
  assert(['refs/heads/codex/direct-rpc','refs/heads/main'].includes(process.env.GITHUB_REF));
  const hash = await rpc('getGenesisHash');
  assert(/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(hash));
  assert(!['5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d',
    'EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG',
    '4uhcVJyU9pJkvQyS88uRDiswHXSCkY3zQawwpjk2NsNY'].includes(hash));
  const peers=await rpc('getClusterNodes');
  assert(peers.length===1 && peers[0].rpc==='127.0.0.1:18899');
  console.log('PASS single local validator, fresh private genesis and loopback RPC');
  const payer=Keypair.generate();
  const owner=payer.publicKey.toBase58();
  // This is the upstream simulation's fixed public recipient on our local ledger.
  const recipient='9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM';
  await Promise.all([funding(owner),funding(recipient)]);
  console.log('PASS finalized local faucet funding, no external account');
  const suites=[
    'src/blockchain/solana/simulation.live.test.ts',
    'src/blockchain/solana/transfer.devnet.test.ts',
    existsSync('packages/shared/src/core/dapp-approval.live.test.ts')
      ? 'src/core/dapp-approval.live.test.ts' : 'src/utils/dapp-approval.live.test.ts',
  ];
  const child=spawnSync(process.execPath, ['../../node_modules/vitest/vitest.mjs', 'run',
    '--maxWorkers=1','--no-file-parallelism', '--reporter=verbose', ...suites], {
    cwd:'packages/shared',timeout:280000,encoding:'utf8',maxBuffer:4000000,
    env:{ CI:'true', HOME:process.env.HOME, PATH:process.env.PATH, NODE_NO_WARNINGS:'1',
      RUN_SOLANA_LIVE:'1',SOLANA_LIVE_RPC_URL:endpoint,SOLANA_LIVE_PAYER:owner,
      SOLANA_LIVE_SIGNER_SEED:JSON.stringify([...payer.secretKey.slice(0,32)]),
      SOLANA_LIVE_RECIPIENT:recipient, RUN_DEVNET:'1',DEVNET_RPC_URL:endpoint,
      DEVNET_TEST_SECRET_KEY:JSON.stringify([...payer.secretKey]) },
  });
  const log=(child.stdout+'\n'+child.stderr).replace(/\x1b\[[0-9;]*m/g,'');
  for(const suite of suites) {
    if (!log.includes(suite)) throw Error('missing suite');
    console.log('Observed upstream file',suite);
  }
  for(const row of log.split('\n')) {
    if (/^\s*(Test Files|Tests) [\d \w|()]+$/.test(row)) console.log(row.trim());
  }
  if(child.status!==0 || !/Tests\s+5 passed \(5\)/.test(log)) {
    for(const s of ['VERSION_NUMBER_NOT_SUPPORTED','VersionedTransaction','timed out','Transaction simulation failed',
      'SolanaError','AssertionError','RPC restricted','TypeError','ReferenceError','fetch failed','transport',
      'Transaction version','block height exceeded','direct.simulation','insufficient funds','skipped','failed to load'])
      if(log.includes(s)) console.log('Observed diagnostic',s);
    for(const f of new Set(log.match(/src\/(?:blockchain\/solana|core|utils)\/[\w.-]+\.ts:\d+:\d+/g))) console.log('Frame',f);
    throw Error('upstream test');
  }
  console.log('PASS two unsigned previews including v1, a v1 SOL transfer and a >1232-byte v1 dApp approval and network table isolation');
  assert.equal(await rpc('getGenesisHash'),hash);
  const paid=(await rpc('getSignaturesForAddress',owner,{commitment:'confirmed'})).filter(x=>!x.err);
  assert.equal(paid.length,3); // one faucet and two sends
  let total=0;
  for (const row of paid.slice(0,2)) {
    const tx=await rpc('getTransaction',row.signature,{encoding:'json',commitment:'confirmed',maxSupportedTransactionVersion:1});
    assert.equal(tx.version,1);
    assert.equal(tx.meta.err,null);
    assert.equal(tx.transaction.message.accountKeys[0],owner);
    const cost=tx.meta.preBalances[0]-tx.meta.postBalances[0]-tx.meta.fee;
    assert.equal(cost,1000000);
    total+=cost;
  }
  assert.equal(total,2000000);
  console.log('PASS independent RPC readback, exactly two confirmed v1 sends, 1000000 lamports each excluding fees');
}
try { await execute(); }
catch(error) {
  const step=['requestAirdrop','getClusterNodes','getGenesisHash','getTransaction','getBalance','funding','getSignaturesForAddress',
    'upstream test','missing suite'].includes(error.message)?error.message:'validation';
  console.error('Local v1 acceptance stopped',step,error.name,String(error.stack).match(/\.v1-test\.mjs:\d+/)?.[0]);
  process.exitCode=1;
}

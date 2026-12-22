import { Transaction, address as bitcoinAddress, networks } from 'bitcoinjs-lib';
import { endpoints, TransportFailure } from './endpoints';
import type { BitcoinNetworkId } from '../types/blockchain';
import type { AccountTransaction, TransactionPaging, UTXO } from '../types/transfer';

function check(value: unknown): asserts value {
  if (!value) throw new TransportFailure('invalid');
}
function txid(value: string) {
  check(typeof value === 'string' && /^[0-9a-f]{64}$/.test(value));
  return value;
}
function sat(value: number) {
  check(Number.isSafeInteger(value) && value >= 0 && value <= 2100000000000000);
  return value;
}
type Status = { confirmed: boolean; block_height?: number; block_time?: number };
type Output = { scriptpubkey_address?: string; value: number };
type Tx = {
  txid: string;
  status: Status;
  fee: number;
  vin: { txid: string; vout: number; prevout?: Output }[];
  vout: Output[];
};
export interface BitcoinProvider {
  utxos(owner: string): Promise<UTXO[]>;
  history(
    owner: string,
    paging?: TransactionPaging
  ): Promise<{ items: AccountTransaction[]; nextPageToken?: string }>;
  hex(id: string): Promise<string>;
  status(id: string): Promise<Status>;
  broadcast(raw: string): Promise<string>;
}
// Esplora endpoints only. Bitcoin Core and Electrum have different trust and wire models.
export class EsploraProvider implements BitcoinProvider {
  private readonly chain: BitcoinNetworkId;
  constructor(id: string) {
    if (id !== 'bitcoin-mainnet' && id !== 'bitcoin-testnet' && id !== 'bitcoin-regtest')
      throw new TransportFailure('restricted');
    this.chain = id;
  }
  private account(owner: string) {
    bitcoinAddress.toOutputScript(
      owner,
      this.chain === 'bitcoin-mainnet'
        ? networks.bitcoin
        : this.chain === 'bitcoin-regtest'
          ? networks.regtest
          : networks.testnet
    );
    return '/address/' + encodeURIComponent(owner);
  }
  private read<T>(path: string, parse: (s: string) => T) {
    return endpoints.run(this.chain, async (node, epoch) =>
      parse(await endpoints.request(node.http.replace(/\/+$/, '') + path, {}, [epoch]))
    );
  }
  async utxos(owner: string) {
    return this.read(this.account(owner) + '/utxo', (raw) => {
      const list = JSON.parse(raw);
      check(Array.isArray(list));
      const used = new Set<string>();
      return list.map((v): UTXO => {
        const key = txid(v.txid) + ':' + sat(v.vout);
        check(v.vout <= 0xffffffff && !used.has(key));
        used.add(key);
        return { txid: v.txid, vout: v.vout, satoshis: sat(v.value) };
      });
    });
  }
  async hex(id: string) {
    return this.read('/tx/' + txid(id) + '/hex', (raw) => {
      const hex = raw.trim();
      check(/^(?:[a-fA-F0-9]{2})+$/.test(hex) && Transaction.fromHex(hex).getId() === id);
      return hex;
    });
  }
  async status(id: string) {
    return this.read('/tx/' + txid(id) + '/status', (raw) => {
      const result: Status = JSON.parse(raw);
      check(typeof result.confirmed === 'boolean');
      if (result.confirmed) sat(result.block_height!);
      return result;
    });
  }
  async broadcast(raw: string) {
    const id = Transaction.fromHex(raw).getId();
    try {
      await endpoints.run(
        this.chain,
        async (node, epoch) => {
          const text = await endpoints.request(
            node.http.replace(/\/+$/, '') + '/tx',
            { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: raw },
            [epoch],
            20000
          );
          check(text.trim() === id);
        },
        true
      );
    } catch {
      // Never re-post or rebuild after an ambiguous failure. Prove admission by txid.
      try {
        await this.hex(id);
      } catch {
        throw new Error('transaction.errors.broadcastUnknown');
      }
    }
    return id;
  }
  async history(owner: string, paging?: TransactionPaging) {
    const path =
      this.account(owner) +
      '/txs' +
      (paging?.nextPageToken ? '/chain/' + txid(paging.nextPageToken) : '');
    const list = await this.read(path, (raw) => {
      const rows: Tx[] = JSON.parse(raw);
      check(Array.isArray(rows));
      rows.forEach((row) => {
        txid(row.txid);
        check(
          typeof row.status?.confirmed === 'boolean' &&
            Array.isArray(row.vin) &&
            Array.isArray(row.vout)
        );
      });
      return rows;
    });
    const confirmed = list.filter((row) => row.status.confirmed);
    const tip = confirmed.length
      ? await this.read('/blocks/tip/height', (raw) => sat(Number(raw)))
      : 0;
    const items = list.map((row): AccountTransaction => {
      const inputs = row.vin.map((v) => ({
        txid: txid(v.txid),
        vout: v.vout,
        address: v.prevout?.scriptpubkey_address,
        value: v.prevout ? sat(v.prevout.value) : 0,
      }));
      const outputs = row.vout.map((v, n) => ({
        n,
        address: v.scriptpubkey_address,
        value: sat(v.value),
      }));
      const sum = (entries: typeof outputs | typeof inputs) =>
        entries.reduce((s, v) => s + (v.address === owner ? v.value : 0), 0);
      const delta = sum(outputs) - sum(inputs);
      const blockHeight = row.status.confirmed ? sat(row.status.block_height!) : undefined;
      return {
        id: row.txid,
        hash: row.txid,
        inputs,
        outputs,
        amount: Math.abs(delta),
        type: delta < 0 ? 'send' : 'receive',
        fee: sat(row.fee),
        blockHeight,
        confirmations: blockHeight === undefined ? 0 : Math.max(0, tip - blockHeight + 1),
        timestamp: row.status.block_time,
      };
    });
    return {
      items,
      nextPageToken: confirmed.length >= 25 ? confirmed[confirmed.length - 1].txid : undefined,
    };
  }
}
export function bitcoinProvider(chain: string): BitcoinProvider {
  return new EsploraProvider(chain);
}

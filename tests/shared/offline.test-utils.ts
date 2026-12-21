// Exercise production restrictions with the real filesystem and no network permission.
import { afterAll, beforeAll, afterEach, expect } from 'vitest';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { endpoints, initialPolicy } from './endpoints';

export function offline() {
  let directory: string;
  const attempted: string[] = [];
  beforeAll(async () => {
    directory = await mkdtemp(join(tmpdir(), 'wallet-offline-'));
    function location(key: string) {
      if (!/^[\w.:-]+$/.test(key) || key === '.' || key === '..')
        throw Error('Invalid storage key');
      return join(directory, key);
    }
    await endpoints.init(
      {
        read: async (key) =>
          readFile(location(key), 'utf8').catch((e: NodeJS.ErrnoException) => {
            if (e.code === 'ENOENT') return null;
            throw e;
          }),
        write: async (key, value) => writeFile(location(key), value, { mode: 0o600 }),
        remove: async (key) => rm(location(key), { force: true }),
      },
      async (target) => {
        attempted.push(new URL(String(target)).host);
        throw Error('Unexpected HTTP request in offline test');
      }
    );
    const policy = { ...initialPolicy(), customOnly: true };
    await endpoints.save(policy);
    expect(endpoints.current).toEqual(policy);
    expect(endpoints.list('solana-mainnet')).toEqual([]);
    expect(endpoints.list('bitcoin-mainnet')).toEqual([]);
    expect(endpoints.optional).toBeNull();
  });
  afterEach(() => expect(attempted).toEqual([]));
  afterAll(async () => {
    if (directory) await rm(directory, { recursive: true, force: true });
  });
}

import { endpoints } from './endpoints';

// React roots share one JS runtime. Serialize index-before-data writes with
// deletions, so even an interrupted write leaves a discoverable encrypted key.
let generation = 0;
let pending = Promise.resolve();
const listeners = new Set<() => void>();
const index = 'direct_snapshots_v1';
const valid = /^balance_[0-9a-f]{64}$/;
function enqueue(action: () => Promise<void>) {
  const result = pending.then(action);
  pending = result.catch(() => undefined);
  return result;
}
function parse(raw: string | null): string[] {
  const list = raw === null ? [] : JSON.parse(raw);
  if (!Array.isArray(list) || list.some((k) => typeof k !== 'string' || !valid.test(k)))
    throw Error('Invalid snapshot index');
  return list;
}
export const snapshots = {
  generation: () => generation,
  subscribe: (listener: () => void) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  async read(key: string, epoch: number) {
    if (!valid.test(key)) throw Error('Invalid snapshot key');
    await pending;
    const store = endpoints.storage;
    if (epoch !== generation || !store) return null;
    const keys = parse(await store.read(index));
    if (!keys.includes(key)) return null;
    const data = await store.read(key);
    return epoch === generation ? data : null;
  },
  write(key: string, value: string, epoch: number) {
    return enqueue(async () => {
      if (!valid.test(key)) throw Error('Invalid snapshot key');
      const store = endpoints.storage;
      if (!store || epoch !== generation) return;
      const keys = parse(await store.read(index));
      if (!keys.includes(key)) {
        if (keys.length >= 256) throw Error('Snapshot storage is full');
        await store.write(index, JSON.stringify([...keys, key]));
      }
      if (epoch === generation) await store.write(key, value);
    });
  },
  // A wallet may have Solana, BTC, and multiple derived addresses. Evict
  // all balance views on removal rather than assume an address maps 1:1.
  clear() {
    generation++;
    const result = enqueue(async () => {
      const store = endpoints.storage;
      if (!store) return;
      const keys = parse(await store.read(index));
      for (const key of keys) await store.remove(key);
      await store.remove(index);
    });
    listeners.forEach((listener) => listener());
    return result;
  },
};

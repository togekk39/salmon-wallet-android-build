import React from 'react';
import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { endpoints } from '@salmon/shared';
import { RpcSettings } from './RpcSettings';

// Separate process, ephemeral filesystem. Use the real policy manager and
// React components. No requests, API credentials or production wallet state.
it('persists the privacy controls and enforces custom-only across reloads', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'rpc-preferences-'));
  const store = {
    read: async (key: string) => readFile(join(dir, key), 'utf8').catch((error) => {
      if (error.code === 'ENOENT') return null;
      throw error;
    }),
    write: async (key: string, value: string) => writeFile(join(dir, key), value),
    remove: async (key: string) => rm(join(dir, key), { force: true }),
  };
  try {
    await endpoints.init(store, globalThis.fetch);
    expect(endpoints.current).toMatchObject({ images: false, merchants: false, swaps: false, prices: 'off' });
    const view = render(<RpcSettings />);
    fireEvent.press(view.getByTestId('rpc-endpoints'));
    const toggle = (field: string, value: boolean) =>
      fireEvent(view.getByLabelText('direct.' + field), 'valueChange', value);
    for (const field of ['images','merchants','swaps'] as const) {
      toggle(field, true);
      await waitFor(() => expect(endpoints.current?.[field]).toBe(true));
    }
    for (const source of ['Jupiter','CoinGecko']) {
      fireEvent.press(view.getByText(source));
      await waitFor(() => expect(endpoints.current?.prices).toBe(source.toLowerCase()));
    }
    fireEvent.press(view.getByText('direct.optionalOff'));
    await waitFor(() => expect(endpoints.current).toMatchObject({ images: false, merchants: false, swaps: false, prices: 'off' }));
    toggle('customOnly',true);
    await waitFor(() => expect(endpoints.current?.customOnly).toBe(true));
    expect(view.queryByText('CoinGecko')).toBeNull();
    expect(view.queryByText('Jupiter')).toBeNull();
    expect(view.getByText('direct.services')).toBeTruthy();
    expect(view.getByLabelText('direct.images').props.disabled).toBe(true);
    expect(endpoints.list('solana-mainnet')).toEqual([]);
    fireEvent.press(view.getByTestId('rpc-done'));
    view.unmount();
    await endpoints.init(store, globalThis.fetch);
    expect(endpoints.current).toMatchObject({customOnly:true, images:false, merchants:false, swaps:false, prices:'off'});
    expect(endpoints.list('bitcoin-mainnet')).toEqual([]);
  } finally {
    await rm(dir, { recursive:true, force:true });
  }
});

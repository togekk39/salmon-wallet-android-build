// Keep the wallet and Node Buffers in the same realm. Only React needs a DOM.
import { JSDOM } from 'jsdom';
import { describe, it, expect } from 'vitest';
import { act, cleanup, renderHook, waitFor } from '@testing-library/react/pure';
import { useState } from 'react';
import { entropyToMnemonic } from '@scure/bip39';
import { wordlist } from '@scure/bip39/wordlists/english.js';
import { createBitcoinAccount, BITCOIN_NETWORKS } from '../blockchain/bitcoin';
import { bitcoinApiFunctions } from '../api/services/bitcoin';
import { useAddressValidation } from './useAddressValidation';
import { useValidationDirty } from './useValidationDirty';

describe('Send to a real Bitcoin address without a network lookup', () => {
  it('does not retain a stale destination or block a completed local verdict', async () => {
    const account = await createBitcoinAccount({
      network: BITCOIN_NETWORKS['bitcoin-regtest'],
      mnemonic: entropyToMnemonic(new Uint8Array(16), wordlist),
      index: 0,
      apiFunctions: bitcoinApiFunctions,
    });
    const recipient = 'mkMruXbJUAWWaBbsLmA5JNeVksMiwruoY9';
    expect((await account.validateDestinationAccount(recipient)).type).toBe('SUCCESS');
    const dom = new JSDOM('<!doctype html>');
    Object.defineProperties(globalThis, {
      window: { configurable: true, value: dom.window },
      document: { configurable: true, value: dom.window.document },
    });
    const { result, unmount } = renderHook(() => {
      const [address, set] = useState('');
      const verdict = useAddressValidation(address, account, { debounceMs: 500 });
      const { dirty, markDirty } = useValidationDirty(verdict.isValidating);
      return {
        type: verdict.validationResult?.type,
        canContinue: verdict.isValid && !verdict.isValidating && !dirty,
        enter(next: string) { markDirty(); set(next); },
      };
    });
    const edit = (value: string) => act(() => result.current.enter(value));
    try {
      edit(recipient);
      expect(result.current.canContinue).toBe(false);
      await waitFor(() => expect(result.current.type).toBe('SUCCESS'), { timeout: 4000 });
      await waitFor(() => expect(result.current.canContinue).toBe(true), { timeout: 1500 });
      edit(recipient + 'a');
      expect(result.current.canContinue).toBe(false);
      await waitFor(() => expect(result.current.type).toBe('ERROR'), { timeout: 4000 });
      expect(result.current.canContinue).toBe(false);
      edit(recipient);
      edit('unvalidated');
      await act(() => new Promise<void>((resolve) => setTimeout(resolve, 750)));
      expect(result.current.canContinue).toBe(false);
      edit(recipient);
      await waitFor(() => expect(result.current.canContinue).toBe(true), { timeout: 4000 });
    } finally {
      unmount();
      cleanup();
      dom.window.close();
      Reflect.deleteProperty(globalThis, 'document');
      Reflect.deleteProperty(globalThis, 'window');
    }
  });
});

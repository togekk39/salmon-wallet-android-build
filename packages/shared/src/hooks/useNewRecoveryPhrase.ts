import { useState } from 'react';
import { generateMnemonic } from '../crypto';

/**
 * A new 12- or 24-word recovery phrase for the create screens. Generated once, on
 * arrival, so the phrase shown and the phrase handed on are the same one
 * however the steps are re-entered.
 */
export function useNewRecoveryPhrase(strength: 128 | 256 = 128): string {
  const [mnemonic] = useState<string>(() => generateMnemonic(strength));
  return mnemonic;
}

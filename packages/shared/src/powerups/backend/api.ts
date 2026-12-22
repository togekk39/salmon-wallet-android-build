/** Preserve the extension interface. Only the device's memo builder is available here. */
import {
  address,
  appendTransactionMessageInstruction,
  compileTransaction,
  createNoopSigner,
  createTransactionMessage,
  getBase64EncodedWireTransaction,
  pipe,
  setTransactionMessageFeePayer,
  setTransactionMessageLifetimeUsingBlockhash,
} from '@solana/kit';
import { getAddMemoInstruction } from '@solana-program/memo';
import { MEMO_PROGRAM } from '../../core/verify/solana-programs';
import { assertSolanaTransactionMatches } from '../../core/verify/solana-transaction';
import { endpoints } from '../../direct/endpoints';
import { directSolana } from '../../direct/rpc';
import type { PowerupBuildEnvelope } from './types';

export async function buildPowerup(
  id: string,
  networkId: string,
  params: Record<string, string | number>
): Promise<PowerupBuildEnvelope & { note: string; noteBytes: number }> {
  if (
    id !== 'memo' ||
    (networkId !== 'solana-mainnet' &&
      networkId !== 'solana-devnet' &&
      networkId !== 'solana-localnet') ||
    typeof params.note !== 'string' ||
    typeof params.publicKey !== 'string'
  )
    throw Error('Unsupported powerup');
  const note = params.note;
  const noteBytes = new TextEncoder().encode(note).length;
  // Reject unpaired UTF-16 surrogates instead of publishing replacement text.
  if (!note.trim() || noteBytes > 256 || /[\uD800-\uDFFF]/u.test(note))
    throw Error('Invalid public note');
  const payer = address(params.publicKey),
    revision = endpoints.version();
  const { value: lifetime } = await directSolana(networkId)
    .rpc.getLatestBlockhash({ commitment: 'confirmed' })
    .send();
  const instruction = getAddMemoInstruction(
    { memo: note, signers: [createNoopSigner(payer)] },
    { programAddress: address(MEMO_PROGRAM) }
  );
  const message = pipe(
    createTransactionMessage({ version: 0 }),
    (m) => setTransactionMessageFeePayer(payer, m),
    (m) => setTransactionMessageLifetimeUsingBlockhash(lifetime, m),
    (m) => appendTransactionMessageInstruction(instruction, m)
  );
  const transaction = getBase64EncodedWireTransaction(compileTransaction(message));
  assertSolanaTransactionMatches(transaction, { feePayer: payer, allowedPrograms: [MEMO_PROGRAM] });
  if (revision !== endpoints.version()) throw Error('Network settings changed');
  return {
    provider: null,
    providerDisplayName: 'SPL Memo',
    attribution: null,
    transaction,
    expiresAt: new Date(Date.now() + 20000).toISOString(),
    salmonFee: null,
    routeFee: null,
    contributor: null,
    note,
    noteBytes,
  };
}

export type BuildPowerupFn = typeof buildPowerup;

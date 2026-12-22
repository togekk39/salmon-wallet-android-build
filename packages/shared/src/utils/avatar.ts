import { Buffer } from 'buffer';
export const AVATAR_BASE_URL = 'data:image/svg+xml;base64,';
export const PRESET_AVATAR_COUNT = 25;
export function getAvatar(index: number): string {
  const n = Math.abs(Math.floor(index)) % PRESET_AVATAR_COUNT;
  const art = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="hsl(${(n * 137) % 360},54%,38%)"/><circle cx="32" cy="23" r="12" fill="#fff"/><circle cx="32" cy="62" r="23" fill="#fff"/></svg>`;
  return 'data:image/svg+xml;base64,' + Buffer.from(art).toString('base64');
}
export const PRESET_AVATAR_URLS = Array.from({ length: PRESET_AVATAR_COUNT }, (_, i) =>
  getAvatar(i)
);
export function getRandomAvatar(): string {
  const randomIndex = Math.floor(Math.random() * PRESET_AVATAR_COUNT);
  return getAvatar(randomIndex);
}

/**
 * Gets the initials from a name for avatar fallback display.
 *
 * - Single word: returns first 2 characters uppercased
 * - Multiple words: returns first letter of first two words uppercased
 * - Empty/falsy: returns '?'
 *
 * @param name - The name to extract initials from
 * @returns Up to 2 characters for initials
 *
 * @example
 * getInitials('Account 1')  // 'A1'
 * getInitials('My Wallet')  // 'MW'
 * getInitials('Savings')    // 'SA'
 * getInitials('')           // '?'
 */
export function getInitials(name: string): string {
  if (!name) return '?';
  const words = name.trim().split(/\s+/);
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[1][0]).toUpperCase();
}

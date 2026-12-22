import type { DappMetadata } from '../../types/trusted-app';

// Derive a label from the canonical HTTPS origin. Never send the URL or
// a request to an untrusted dApp just to obtain an icon or a display name.
export async function getMetadata(url: string): Promise<DappMetadata | null> {
  try {
    const origin = new URL(url);
    if (origin.protocol !== 'https:' || origin.username || origin.password) return null;
    return { name: origin.hostname, url: origin.origin };
  } catch {
    return null;
  }
}

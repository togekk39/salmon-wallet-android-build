import { Buffer } from 'buffer';
import { endpoints, isOfficial } from './endpoints';

const maxBytes = 2 * 1024 * 1024;
export async function remoteImage(uri: string, signal: AbortSignal, fetcher: typeof fetch) {
  const epoch = endpoints.signal;
  const url = new URL(uri);
  if (
    !endpoints.optional?.images ||
    uri.length > 2048 ||
    url.protocol !== 'https:' ||
    url.username ||
    url.password ||
    isOfficial(url.hostname)
  )
    throw Error('Image restricted');
  const stop = new AbortController();
  const abort = () => stop.abort();
  const timer = setTimeout(abort, 6000);
  signal.addEventListener('abort', abort);
  epoch.addEventListener('abort', abort);
  try {
    if (signal.aborted || epoch.aborted) throw Error('Image restricted');
    const res = await fetcher(url.href, {
      signal: stop.signal,
      redirect: 'error',
      credentials: 'omit',
      cache: 'no-store',
      referrerPolicy: 'no-referrer',
    });
    if (
      !res.ok ||
      res.redirected ||
      !res.body ||
      (res.url && new URL(res.url).origin !== url.origin) ||
      Number(res.headers.get('content-length')) > maxBytes
    )
      throw Error('Image refused');
    const type = res.headers.get('content-type')?.split(';')[0].trim().toLowerCase();
    if (!type || !['image/jpeg', 'image/png', 'image/webp', 'image/gif'].includes(type))
      throw Error('Unsupported image');
    const reader = res.body.getReader();
    let length = 0;
    const blocks: Uint8Array[] = [];
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.byteLength;
      if (length > maxBytes || stop.signal.aborted) throw Error('Image refused');
      blocks.push(value);
    }
    const bytes = Buffer.concat(blocks);
    if (
      stop.signal.aborted ||
      bytes.length < 12 ||
      !(
        (type === 'image/png' && bytes.subarray(0, 8).toString('hex') === '89504e470d0a1a0a') ||
        (type === 'image/jpeg' && bytes.subarray(0, 3).toString('hex') === 'ffd8ff') ||
        (type === 'image/gif' && /^GIF8[79]a$/.test(bytes.subarray(0, 6).toString())) ||
        (type === 'image/webp' &&
          bytes.subarray(0, 4).toString() === 'RIFF' &&
          bytes.subarray(8, 12).toString() === 'WEBP')
      )
    )
      throw Error('Invalid image');
    return 'data:' + type + ';base64,' + bytes.toString('base64');
  } finally {
    clearTimeout(timer);
    signal.removeEventListener('abort', abort);
    epoch.removeEventListener('abort', abort);
    stop.abort();
  }
}

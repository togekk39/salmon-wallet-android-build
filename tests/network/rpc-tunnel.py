"""Allow only the three public Solana RPCs on this test AVD. Never terminate TLS."""
import asyncio
import json
import os
import sys
from pathlib import Path

directory = Path(sys.argv[1]).parent
allowed = {x + '.solana.com' for x in ('api.mainnet-beta', 'api.devnet', 'api.testnet')}
if os.getenv('DIRECT_PAYMENT') == 'true':
    allowed = {'api.devnet.solana.com'}
counts = {'blocked': 0, 'salmon': 0, **dict.fromkeys(allowed, 0)}


def save():
    tmp = directory / 'summary.new'
    tmp.write_text(json.dumps(counts, sort_keys=True))
    tmp.replace(directory / 'summary')


async def relay(src, dst, host=None):
    try:
        while data := await asyncio.wait_for(src.read(65536), 45):
            dst.write(data)
            await dst.drain()
            if host:
                counts[host] += 1
                save()
                host = None
    except (OSError, asyncio.TimeoutError):
        pass
    finally:
        dst.close()


async def connect(reader, writer):
    try:
        data = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 8)
        first = data.split(b'\r\n', 1)[0]
        host = next((h for h in allowed if first in {
            f'CONNECT {h}:443 HTTP/1.1'.encode(), f'CONNECT {h}:443 HTTP/1.0'.encode()}), None)
        if not host:
            counts['blocked'] += 1
            if any(marker in first.lower() for marker in (
                    b'salmonwallet.io', b'te4x28v8e0', b'vdlgzf8qjd', b'd1fh2pwo7kzely')):
                counts['salmon'] += 1
            save()
            writer.write(b'HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n')
            await writer.drain()
            return
        upstream, remote = await asyncio.wait_for(asyncio.open_connection(host, 443), 12)
        writer.write(b'HTTP/1.1 200 Connection established\r\n\r\n')
        await writer.drain()
        await asyncio.gather(relay(reader, remote), relay(upstream, writer, host))
    except (OSError, asyncio.TimeoutError, asyncio.LimitOverrunError, asyncio.IncompleteReadError):
        pass
    finally:
        writer.close()


async def serve():
    server = await asyncio.start_server(connect, '127.0.0.1', 0, limit=8192)
    save()
    Path(sys.argv[1]).write_text(str(server.sockets[0].getsockname()[1]))
    async with server:
        await server.serve_forever()


if __name__ == '__main__':
    asyncio.run(serve())

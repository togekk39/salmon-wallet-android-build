"""Serve only the CI job's own loopback Agave RPC and subscriptions over TLS."""
import asyncio
import json
from pathlib import Path
import ssl
import sys

directory = Path(sys.argv[1])
counts = {"rpc": 0, "ws": 0}
def save():
    path = directory / "local-counts.tmp"
    path.write_text(json.dumps(counts))
    path.replace(directory / "local-counts")


async def copy(src, dest):
    while data := await asyncio.wait_for(src.read(65536), 90):
        dest.write(data)
        await dest.drain()


async def accept(reader, writer):
    target = None
    pending = set()
    try:
        # There is no external host, proxy resolution, CONNECT or target parameter.
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 8)
        if head.startswith(b"POST / HTTP/1.1\r\n"):
            service, port = "rpc", 18899
        elif head.startswith(b"GET / HTTP/1.1\r\n") and b"upgrade: websocket" in head.lower():
            service, port = "ws", 18900
        else:
            return
        source, target = await asyncio.open_connection("127.0.0.1", port)
        target.write(head)
        counts[service] += 1
        save()
        pending = {asyncio.create_task(copy(reader, target)), asyncio.create_task(copy(source, writer))}
        await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
    except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, TimeoutError):
        pass
    finally:
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        if target:
            target.close()
        writer.close()


async def main():
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(directory / "server.pem", directory / "server.key")
    save()
    async with await asyncio.start_server(accept, "127.0.0.1", 18898, ssl=tls) as listener:
        await listener.serve_forever()


asyncio.run(main())

"""Loopback-only, fixed-destination CONNECT handler for an Android integration test.
No TLS interception, header forwarding or application data logging.
"""
import asyncio
from pathlib import Path
import sys

HOST = "te4x28v8e0.execute-api.us-east-1.amazonaws.com"
TARGET = f"CONNECT {HOST}:443 HTTP/1.".encode()


async def copy(src, dst, verify_relay=False):
    try:
        while data := await asyncio.wait_for(src.read(65536), 45):
            dst.write(data)
            await dst.drain()
            if verify_relay:
                # Only persist a count, no TLS payload / identity / request data.
                count = Path(sys.argv[1]).with_name("relayed")
                tmp = count.with_suffix(".new")
                tmp.write_text(str(int(count.read_text()) + 1))
                tmp.replace(count)
                verify_relay = False
                print("Catalog host responded through the HTTPS tunnel", flush=True)
    except (OSError, asyncio.TimeoutError):
        pass
    finally:
        dst.close()


async def connect(reader, writer):
    try:
        headers = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
        if headers.split(b"\r\n", 1)[0] not in (TARGET + b"1", TARGET + b"0"):
            writer.write(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
            await writer.drain()
            return
        upstream, remote = await asyncio.wait_for(asyncio.open_connection(HOST, 443), 15)
        writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        await writer.drain()
        print("Catalog HTTPS tunnel established", flush=True)
        await asyncio.gather(copy(reader, remote), copy(upstream, writer, verify_relay=True))
    except (OSError, ValueError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        pass
    finally:
        writer.close()


async def serve():
    server = await asyncio.start_server(connect, "127.0.0.1", 0, limit=8192)
    Path(sys.argv[1]).with_name("relayed").write_text("0")
    Path(sys.argv[1]).write_text(str(server.sockets[0].getsockname()[1]))
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(serve())

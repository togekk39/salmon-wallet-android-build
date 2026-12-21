"""Read only public chain metadata and published issuer documentation."""
import json
import re
import time
import urllib.request


def read(url, payload=None):
    data = json.dumps(payload).encode() if payload else None
    headers = {"Content-Type": "application/json"} if payload else {}
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=15) as r:
        return r.read(5_000_000).decode()


def info(cluster, mint):
    body = {"jsonrpc": "2.0", "id": 1, "method": "getAccountInfo",
            "params": [mint, {"encoding": "jsonParsed", "commitment": "finalized"}]}
    response = json.loads(read("https://api." + cluster + ".solana.com", body))
    account = response["result"]["value"]
    if account["data"]["parsed"]["type"] != "mint" or account["executable"]:
        raise ValueError("Invalid mint")
    return account["owner"], account["data"]["parsed"]["info"]


usdc = {"mainnet-beta": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
        "devnet": "4zMMC9srt5Ri5X14GAgXhaHii3GnPAEERYPJgZJDncDU"}
for cluster, mint in usdc.items():
    program, metadata = info(cluster, mint)
    if program != "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA" or metadata["decimals"] != 6 or not metadata["isInitialized"]:
        raise ValueError("Unexpected USDC")
    print("PASS live public USDC mint", cluster, mint, "SPL 6 decimals, read only")

stock = None
try:
    findings = json.loads(read("https://api.jup.ag/tokens/v2/search?query=AAPLx"))
    addresses = {t["id"] for t in findings if t.get("symbol", "").lower() == "aaplx"
                 and t.get("isVerified") and re.fullmatch("[1-9A-HJ-NP-Za-km-z]{32,44}", t["id"])}
    if len(addresses) != 1:
        raise ValueError("Ambiguous stock match")
    stock = addresses.pop()
    program, metadata = info("mainnet-beta", stock)
    if program != "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb" or not metadata["isInitialized"]:
        raise ValueError("Not an initialized Token-2022 mint")
    extensions = sorted(e["extension"] for e in metadata.get("extensions", []))
    print("READ Jupiter-listed AAPLx", stock, "decimals", metadata["decimals"])
    print("READ extensions", extensions)
    for item in metadata["extensions"]:
        state = item.get("state", {})
        if item["extension"] == "transferHook":
            print("READ transfer hook installed", bool(state.get("programId")))
        if item["extension"] == "pausableConfig":
            print("READ paused", state.get("paused"))
except Exception as e:
    print("Unavailable stock read", type(e).__name__, getattr(e, "code", ""))

for url in ("https://developers.circle.com/stablecoins/usdc-contract-addresses",
            "https://xstocks.com/products/aaplx", "https://assets.backed.fi/products/apple-xstock",
            "https://api.backed.fi/api/v1/tokens", "https://docs.coingecko.com/docs/attribution",
            "https://docs.coingecko.com/reference/authentication",
            "https://www.coingecko.com/en/api_terms", "https://docs.coingecko.com/llms.txt"):
    try:
        page = read(url)
        print("DOCUMENT", url, len(page), "mints found",
              [v for v in [*usdc.values(), stock] if v and v in page])
        if url.endswith("llms.txt"):
            for line in page.splitlines():
                if re.search(r"terms of|attribut|licens", line, re.I):
                    print("GUIDE", re.sub("[^A-Za-z0-9 :/.-]", "", line)[:170])
    except Exception as e:
        print("DOCUMENT unavailable", url, type(e).__name__, getattr(e, "code", ""))
    time.sleep(0.25)

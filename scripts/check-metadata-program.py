"""Read the standard Metaplex Token Metadata program from finalized Solana accounts."""
import base64
import hashlib
import json
import urllib.request
import sys
from pathlib import Path

PROGRAM = "metaqbxxUerdq28cj1RbAWkYQm3ybzjb6a8bt518x1s"
LOADER = "BPFLoaderUpgradeab1e11111111111111111111111"
MAINNET = "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d"


def get(method, params):
    req = urllib.request.Request("https://api.mainnet-beta.solana.com",
                                 data=json.dumps(dict(jsonrpc="2.0", id=1, method=method, params=params)).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=45) as reply:
        return json.load(reply)["result"]


def account(key, executable, owner=LOADER):
    row = get("getAccountInfo", [key, {"encoding": "base64", "commitment": "finalized"}])["value"]
    if row["owner"] != owner or row["executable"] is not executable or row["data"][1] != "base64":
        raise ValueError("invalid program owner or state")
    return base64.b64decode(row["data"][0], validate=True)


def metadata(program=PROGRAM):
    if get("getGenesisHash", []) != MAINNET:
        raise ValueError("unexpected cluster")
    data = account(program, True)
    if len(data) != 36 or int.from_bytes(data[:4], "little") != 2:
        raise ValueError("not an upgradeable program")
    digits = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    n, key = int.from_bytes(data[4:], "big"), ""
    while n:
        n, i = divmod(n, 58)
        key = digits[i] + key
    key = "1" * (32 - len(data[4:].lstrip(b"\0"))) + key
    row = account(key, False)
    if int.from_bytes(row[:4], "little") != 3 or row[45:49] != b"\x7fELF":
        raise ValueError("missing ELF")
    code = row[45:]
    print("Solana program", program, "slot", int.from_bytes(row[4:12], "little"),
          "bytes", len(code), "SHA256", hashlib.sha256(code).hexdigest())
    return code


if __name__ == "__main__":
    if sys.argv[1:] == ["--inventory"]:
        for program in ("BGUMAp9Gq7iTEuizy4pqaxsTyUCBK68MDfK752saRPUY",
                        "cmtDvXumGCrqC1Age74AVPhSRVXJMd8PJS91L8KbNCK",
                        "noopb9bkMVfRPU8AsbpTUg8AQkHtKwMYZiFUjNRtMmV"):
            row = get("getAccountInfo", [program, {"encoding":"base64","commitment":"finalized","dataSlice":{"length":0,"offset":0}}])["value"]
            if row["owner"] == LOADER:
                metadata(program)
            elif row["owner"] == "BPFLoader2111111111111111111111111111111111":
                data = account(program, True, row["owner"])
                print("Legacy loader",program,len(data),hashlib.sha256(data).hexdigest())
            else:
                raise ValueError("Unknown owner")
        raise SystemExit()
    code = metadata()
    if len(sys.argv) > 1:
        if hashlib.sha256(code).hexdigest() != "31f0a627dba051a938de650464e55cc5397a4be0fd496929c1f9cf02fe5e9011":
            raise SystemExit("Program update requires review")
        with Path(sys.argv[1]).open("xb") as output:
            output.write(code)

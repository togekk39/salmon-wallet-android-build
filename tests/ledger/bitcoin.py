"""Read the disposable Bitcoin regtest from Core and the same HTTPS Esplora as Android."""
from decimal import Decimal
from pathlib import Path
import json
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.request

# Public BIP39 all-zero test vector used by ImportVector. Legacy Salmon path
# m/44'/0'/i'/0/0, P2PKH encoded for Regtest, indices 0, 1 and 2.
SOURCE = "n1M8ZVQtL7QoFvGMg24D6b2ojWvFXCGpoS"
DEST = "mkMruXbJUAWWaBbsLmA5JNeVksMiwruoY9"
MINER = "mkXDPUVjWsC7pYaCMHqCoCTYKGogiZ7LwQ"
GENESIS = "0f9188f13cb7b2c71f2a335e3a4fc328bf5beb436012afca590b1a11466e2206"
if not (os.environ["DIRECT_BTC"] == os.environ["DIRECT_LOCAL"] == "true"
        and re.fullmatch("[a-f0-9]{64}", os.environ["BTC_TEST_CORE"])):
    raise SystemExit("No isolated regtest")
directory = Path(os.environ["LEDGER_DIR"])


def cli(*args):
    return subprocess.check_output(
        ["docker", "exec", os.environ["BTC_TEST_CORE"], "bitcoin-cli", "-regtest",
         "-datadir=/home/bitcoin/.bitcoin", *args], text=True, timeout=30).strip()


tls = ssl.create_default_context(cafile=str(directory / "ca.pem"))
http = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=tls))


def read(path):
    with http.open("https://127.0.0.1:18898/" + path, timeout=8) as response:
        return response.read(100000).decode().strip()


def check(ok, msg):
    if not ok:
        raise SystemExit(msg)


def wait(read_value, check_value):
    for _ in range(75):
        result = read_value()
        if check_value(result):
            return result
        time.sleep(0.6)
    raise SystemExit("Bitcoin test data unavailable")


check(json.loads(cli("getblockchaininfo"))["chain"] == "regtest" and cli("getconnectioncount") == "0",
      "Bitcoin Core not isolated")
check(cli("getblockhash", "0") == GENESIS == read("block-height/0"), "unexpected chain")
if sys.argv[1:] == ["prepare"]:
    check(cli("getblockcount") == "0", "unexpected prior regtest activity")
    cli("generatetoaddress", "1", SOURCE)
    cli("generatetoaddress", "100", MINER)
    rows = wait(lambda: json.loads(read("address/" + SOURCE + "/utxo")), bool)
    check(len(rows) == 1 and rows[0]["value"] == 5_000_000_000 and rows[0]["status"]["confirmed"],
          "unfunded fixture")
    print("PASS independent Bitcoin Core and Esplora, public test address at original path, one mature 50 regtest BTC output")
elif sys.argv[1:] == ["verify"]:
    pending = wait(lambda: json.loads(cli("getrawmempool")), bool)
    check(len(pending) == 1 and re.fullmatch("[a-f0-9]{64}", pending[0]), "unexpected mempool")
    txid = pending[0]
    tx = json.loads(cli("getrawtransaction", txid, "true"), parse_float=Decimal)
    check(len(tx["vin"]) == 1 and len(tx["vout"]) == 2, "unexpected transfer shape")
    parent = json.loads(cli("getrawtransaction", tx["vin"][0]["txid"], "true"), parse_float=Decimal)
    coin = parent["vout"][tx["vin"][0]["vout"]]
    check(coin["scriptPubKey"]["address"] == SOURCE and coin["value"] == 50, "wrong source")
    paid = {v["scriptPubKey"]["address"]: v["value"] * 100_000_000 for v in tx["vout"]}
    fee = 5_000_000_000 - sum(paid.values())
    check(set(paid) == {SOURCE, DEST} and paid[DEST] == 100_000 and fee == 446, "wrong debit")
    cli("generatetoaddress", "1", MINER)
    status = wait(lambda: json.loads(read("tx/" + txid + "/status")), lambda row: row.get("confirmed"))
    received = json.loads(read("address/" + DEST + "/utxo"))
    check(status["block_height"] == 102 and len(received) == 1 and received[0]["value"] == 100_000
          and received[0]["txid"] == txid and json.loads(cli("getrawmempool")) == [], "wrong settlement")
    print("PASS exact regtest payer, 100000 sat received, 446 sat fee, change and one mined transaction via Esplora")
else:
    raise SystemExit("Expected prepare or verify")

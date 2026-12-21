"""Read the public Anchor IDL, never use a user address or a signing key."""
import base64
import hashlib
import json
import re
import urllib.request
import zlib

def rpc(method, params):
    body = json.dumps(dict(jsonrpc="2.0", method=method, params=params, id=1)).encode()
    req = urllib.request.Request("https://api.mainnet-beta.solana.com", body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=16) as response:
        result = json.loads(response.read(500000))
    if result["id"] != 1 or "error" in result:
        raise RuntimeError("RPC unavailable")
    return result["result"]


program = "SKRskrmtL83pcL4YqLWt6iPefDqwXQWHSw9S9vz94BZ"
idl_account = "4aAEUKCcju9iAEAgdeaNz4RC7sCPv63q5g714nw4QY68"
if rpc("getGenesisHash", []) != "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d":
    raise RuntimeError("Wrong network")
data, executable = rpc("getMultipleAccounts", [[idl_account, program], {"encoding":"base64"}])["value"]
if not (executable["executable"] and not data["executable"] and data["owner"] == program):
    raise RuntimeError("Verify SKR program and IDL owner")
raw = base64.b64decode(data["data"][0], validate=True)
size = int.from_bytes(raw[40:44], "little")
if size > len(raw)-44:
    raise RuntimeError("Bad IDL length")
content = zlib.decompressobj().decompress(raw[44:44+size], 1500000)
idl = json.loads(content)
if idl.get("address", idl.get("metadata", {}).get("address")) != program:
    raise RuntimeError("Cannot verify Anchor address")
print("PASS SKR executable, Anchor IDL owner, network and program. IDL SHA-256",hashlib.sha256(content).hexdigest())
for account in idl["accounts"]:
    name = account["name"]
    if name in ("UserStake", "StakeConfig", "GuardianDelegationPool"):
        print(name, "discriminator", bytes(account["discriminator"]).hex())
for account in idl.get("types", []):
    if account["name"] in ("UserStake", "StakeConfig", "GuardianDelegationPool"):
        for row in account["type"]["fields"]:
            text = " ".join(row.get("docs", []))
            print("FIELD", account["name"], row["name"], row["type"],
                  re.sub(r"[^a-zA-Z0-9.,* ()/_+-]","",text)[:185])
for row in idl.get("events", []):
    print("EVENT", row["name"])
for item in idl.get("types", []):
    if "event" in item["name"].lower():
        print("DETAIL",item["name"]," ".join(f["name"] for f in item["type"]["fields"]))
for item in idl.get("instructions", []):
    print("IX",item["name"],bytes(item["discriminator"]).hex())
    if item["name"] in ("stake","unstake","claim","request_unstake"):
        print("INSTRUCTION",item["name"]," ".join(" ".join(item.get("docs",[])).split())[:380])
for item in idl.get("constants",[]):
    if "scale" in item["name"].lower():
        print("SCALE",item["name"], item["value"])

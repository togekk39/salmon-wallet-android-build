#!/usr/bin/env python3
"""Reproduce the exact signed test APKs for the emulator, without access to a signing key."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "tests/mwa-proof"
BUILD = json.loads((ROOT / "config/mwa-test.json").read_text())
POLICY = json.loads((ROOT / "config/mwa-signer.json").read_text())
WHEEL = ROOT / "work/mwa/apksigcopier.whl"
WHEEL_HASH = "0834bb7d6f3607bb0994cf8cd2e26b8f0c9d481e13b75872e0fa9cec052e519b"
NAMES = ("first", "second")


def require(value, reason):
    if not value:
        raise SystemExit(reason)


def digest(path):
    require(path.is_file() and not path.is_symlink(), "Invalid input file")
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(path, code):
    result = subprocess.check_output([
        sys.executable, "-I", ROOT / "scripts/verify-apk.py", "mwa-signed", path, BUILD["applicationId"],
        BUILD["version"], str(code), POLICY["certificateSha256"],
    ])
    return json.loads(result)["sha256"]


def reproduce(args):
    require(digest(WHEEL) == WHEEL_HASH, "Unexpected apksigcopier wheel")
    sys.path.insert(0, str(WHEEL))
    import apksigcopier as asc

    codes = (BUILD["versionCode"], BUILD["upgradeVersionCode"])
    require(codes[1] == codes[0] + 1 and POLICY["applicationId"] == BUILD["applicationId"],
            "Wrong update sequence")
    if args.record:
        EVIDENCE.mkdir(exist_ok=False)
        recipe = {"buildRun": args.run, "recipe": args.recipe, "upstream": BUILD["sha"]}
    else:
        recipe = json.loads((EVIDENCE / "inputs.json").read_text())
        # The last verified pair and the next candidate may have different codes.
        codes = tuple(recipe[key]["versionCode"] for key in NAMES)
        require(codes[0] > 0 and codes[0] + 1 == codes[1] <= POLICY["lastSignedCode"],
                "Unrecorded APK sequence")
    require(recipe["upstream"] == BUILD["sha"] and re.fullmatch("[0-9a-f]{40}", recipe["recipe"])
            and recipe["buildRun"] > 0, "Unexpected source")
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    sums = []
    for i, unsigned in enumerate([args.first, args.second]):
        name, code = NAMES[i], codes[i]
        target = out / (name + ".apk")
        metadata = EVIDENCE / (name + ".bin")
        if args.record:
            # Only use an already signed, validated test APK. No keystore is read by this script.
            signed = args.record[i]
            expected = verify(signed, code)
            offset, public_block = asc.extract_v2_sig(str(signed))
            metadata.write_bytes(public_block)
            recipe[name] = {"artifact": args.ids[i], "versionCode": code, "unsigned": digest(unsigned),
                            "signed": expected, "offset": offset}
        row = recipe[name]
        require(row["versionCode"] == code and row["artifact"] > 0 and row["unsigned"] == digest(unsigned),
                "Unexpected build input")
        with zipfile.ZipFile(unsigned) as z:
            require(0 <= row["offset"] - z.start_dir < 4096, "Unexpected signing block position")
        require(not metadata.is_symlink() and 0 < metadata.stat().st_size <= 65536, "Invalid public APK block")
        shutil.copyfile(unsigned, target)
        asc.patch_v2_sig((row["offset"], metadata.read_bytes()), str(target))
        require(digest(target) == row["signed"] == verify(target, code), "Signed file mismatch")
        sums.append(f"{row['signed']}  {name}.apk\n")
        print(f"PASS verified exact signed APK versionCode {code} SHA256 {row['signed']}", flush=True)
    (out / "SHA256SUMS.txt").write_text("".join(sums))
    if args.record:
        (EVIDENCE / "inputs.json").write_text(json.dumps(recipe, indent=2) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--first", type=Path, default=Path("work/input/unsigned.apk"))
    cli.add_argument("--second", type=Path, default=Path("work/upgrade/upgrade.apk"))
    cli.add_argument("--output", type=Path, default=Path("work/mwa-signed"))
    cli.add_argument("--record", nargs=2, type=Path, metavar=("SIGNED_1", "SIGNED_2"))
    cli.add_argument("--run", type=int)
    cli.add_argument("--ids", type=int, nargs=2)
    cli.add_argument("--recipe")
    args = cli.parse_args()
    if args.record and not (args.run and args.ids and args.recipe):
        cli.error("--record requires --run, --ids and --recipe")
    reproduce(args)

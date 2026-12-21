"""Replay the pinned c7 recipe without running code from the upstream application."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

import direct_lock

ROOT = Path(__file__).resolve().parents[1]
PIN = "7400656b72a9a9bd58364e3165eb5b5c24dd8bcb"


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-zip", type=Path, help="Export the reviewed prebuild source and test adjustments to a new file")
    parser.add_argument("--source", type=Path, default=ROOT / "work/upstream")
    args = parser.parse_args()
    os.environ.update(CHANNEL="mwa-test", MWA_AUTOMATIC="true", CODE="7")
    with tempfile.TemporaryDirectory(prefix="direct-replay-") as directory:
        checkout = Path(directory)
        subprocess.run(["git", "clone", "--no-hardlinks", "-q", args.source, checkout], check=True)

        def git(*args, data=None):
            return subprocess.check_output(["git", *args], input=data, cwd=checkout)

        check(git("rev-parse", "HEAD").decode().strip() == PIN, "wrong source ref")
        direct_lock.install(checkout)
        direct_lock.verify(checkout)
        print("PASS reviewed lock applied before any other changes")
        pkg = checkout / "package.json"
        original = pkg.read_bytes()
        pkg.write_bytes(original + b" ")
        try:
            direct_lock.verify(checkout)
        except ValueError:
            print("PASS one extra byte on package input rejected")
        else:
            raise ValueError("Drift accepted")
        pkg.write_bytes(original)
        direct_lock.verify(checkout)
        for name in ("patches/01-community.patch", "patches/mwa/04-seed-length.patch",
                     "patches/mwa/05-direct-rpc.patch", "patches/mwa/07-direct-recovery.patch",
                     "tests/mwa/identity.patch",
                     "tests/direct/upstream-unit.patch"):
            patch = (ROOT / name).read_bytes()
            if name in ("patches/01-community.patch", "tests/mwa/identity.patch"):
                patch = patch.replace(b'"versionCode": 1,', b'"versionCode": 7,')
            git("apply", "--whitespace=error", "-", data=patch)
        git("add", "-N", ".")
        git("diff", "--check", "HEAD")
        for name in ("LICENSE", "NOTICE"):
            check((ROOT / name).read_bytes() == (checkout / name).read_bytes(), "License mismatch")
        print("PASS patch replay and license verification")
        for name in ("package.json", "pnpm-lock.yaml"):
            print(hashlib.sha256((checkout / name).read_bytes()).hexdigest(), name)
        diff = git("diff", "--name-status", "HEAD").decode().strip().splitlines()
        print(len(diff), "changed application, dependency and test paths")
        print("\n".join(diff))
        if args.source_zip is not None:
            # The checkout has never executed an install or prebuild. Use the
            # index of this private clone so neither .git nor host files ship.
            git("add", "-A", "--", ".")
            check(git("diff", "--cached", "--name-status", "HEAD").decode().strip().splitlines() == diff,
                  "Unexpected staged source delta")
            tree = git("write-tree").decode().strip()
            with args.source_zip.expanduser().open("xb") as target:
                subprocess.run(["git", "archive", "--format=zip", "--prefix=salmon-direct-source/", tree],
                               cwd=checkout, stdout=target, check=True)
            print("Source tree", tree)


if __name__ == "__main__":
    main()

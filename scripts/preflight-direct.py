"""Replay the direct Android patch sequence on exact commits before installing dependencies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
POLICY = runpy.run_path(str(ROOT / "scripts/check-mwa-source.py"))
SEQUENCE = (
    "patches/mwa/06-reviewed-lock.patch", "patches/01-community.patch",
    "patches/mwa/04-seed-length.patch", "patches/mwa/05-direct-rpc.patch",
    "patches/mwa/07-direct-recovery.patch", "patches/mwa/08-android-access.patch",
    "patches/mwa/09-return-grace.patch", "tests/mwa/identity.patch",
)


def snapshot(directory, pin):
    if not re.fullmatch("[a-f0-9]{40}", pin):
        raise ValueError("Expected full Git commit id")
    actual = subprocess.check_output(["git", "-C", directory, "rev-parse", "HEAD"]).decode().strip()
    if actual != pin:
        raise ValueError("Ref changed")
    items = subprocess.check_output(["git", "-C", directory, "ls-tree", "-r", "-z", pin]).split(b"\0")
    if items[-1] or len(items) < 2:
        raise ValueError("Invalid inventory")
    POLICY["check_index"](items[:-1])
    result = {path: entry for entry, path in (item.split(b"\t", 1) for item in items[:-1])}
    print(pin, len(result), "tracked paths, file policy accepted")
    return result


def preflight(args):
    current = snapshot(args.source, args.sha)
    if args.base is not None:
        old = snapshot(args.base, args.previous)
        changed = {p for p in old.keys() | current.keys() if old.get(p) != current.get(p)}
        print("Changed", len(changed), "added", len(current.keys() - old.keys()),
              "removed", len(old.keys() - current.keys()),
              "paths-sha256", hashlib.sha256(b"\0".join(sorted(changed))).hexdigest())
    # The private index and object directory ignore worktree edits and never
    # stage, checkout or change objects in the caller's source repository.
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        objects = subprocess.check_output(
            ["git", "-C", args.source, "rev-parse", "--path-format=absolute", "--git-path", "objects"],
            text=True).strip()
        (temp / "objects").mkdir()
        env = dict(os.environ, GIT_INDEX_FILE=str(temp / "index"), GIT_OBJECT_DIRECTORY=str(temp / "objects"),
                   GIT_ALTERNATE_OBJECT_DIRECTORIES=objects)

        def git(*command, data=None, optional=False):
            return subprocess.run(["git", "-C", args.source, "-c", "core.hooksPath=/dev/null", *command],
                                  env=env, input=data, capture_output=True, check=not optional, timeout=90)

        git("read-tree", args.sha)
        for name in ("pnpm-workspace.yaml", ".npmrc", "package.json"):
            (temp / name).write_bytes(git("show", ":" + name).stdout)
        POLICY["check_config"](temp)
        version = json.loads(git("show", ":apps/mobile/app.json").stdout)["expo"]["version"]
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or not 7 <= args.code <= 2100000000:
            raise ValueError("Review version or code")
        print("Checked pnpm policy. Android", version, "code", args.code)
        failed = set()
        for name in SEQUENCE:
            number = Path(name).name[:2]
            if (number == "08" and args.code < 9) or (number == "09" and args.code < 10):
                continue
            if (number == "07" and "05" in failed) or (name.endswith("identity.patch") and "01" in failed):
                print("BLOCKED by previous patch", name)
                continue
            data = (ROOT / name).read_bytes()
            if number == "01" or name.endswith("identity.patch"):
                data = data.replace(b'"versionCode": 1,', f'"versionCode": {args.code},'.encode())
                data = data.replace(b'"version": "1.5.0",', f'"version": "{version}",'.encode())
            result = git("apply", "--cached", "--whitespace=error", "-", data=data, optional=True)
            if result.returncode:
                failed.add(number)
                print("FAIL", name, "did not apply")
                for line in result.stderr.decode("utf-8", "replace").splitlines():
                    if line.startswith("error: ") and "patch failed:" not in line:
                        print(" ", json.dumps(line[7:]))
            elif number == "06" and git("diff", "--cached", "--binary", "--no-ext-diff",
                                         "--no-color", "HEAD").stdout != data:
                failed.add(number)
                print("FAIL", name, "applied but canonical dependency diff changed")
            else:
                print("PASS", name)
        if failed:
            raise SystemExit("STOP before installation. Incompatible with the reviewed recipe.")
        git("diff", "--cached", "--check", "HEAD")
        print("PASS prebuild patch sequence. No APK, runtime or release claim.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("sha")
    parser.add_argument("--base", type=Path)
    parser.add_argument("--previous")
    parser.add_argument("--code", type=int, required=True)
    opts = parser.parse_args()
    if bool(opts.previous) != bool(opts.base):
        parser.error("--previous and --base must be supplied together")
    preflight(opts)

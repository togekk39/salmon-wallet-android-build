"""Before any upstream install, review changes to the MWA build input policy."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

SOURCE = Path("work/upstream")
WORKSPACE = "1ea9b9869295196b4d1190db3c1f167d23340155f7e4659b77a5a9d3598ab5e9"
BINARY = (".aar", ".aab", ".apk", ".jar", ".class", ".so", ".dex", ".dylib", ".exe", ".dll",
          ".wasm", ".node", ".zip", ".tgz", ".tar", ".gz", ".7z", ".jks", ".keystore", ".p12",
          ".pfx", ".key", ".pem", ".der")


def check_index(rows):
    for row in rows:
        meta, path = row.split(b"\t", 1)
        name = path.lower().decode("utf-8")
        base = name.split("/")[-1]
        if (meta.split()[:2] not in ([b"100644", b"blob"], [b"100755", b"blob"])
                or any(ord(c) < 32 for c in name) or name.endswith(BINARY)
                or base.startswith((".pnpmfile.", "pnpmfile."))
                or base in (".gitmodules", ".lfsconfig")
                or (base == ".npmrc" and name != ".npmrc")):
            raise ValueError("Unexpected upstream file type, path or package manager configuration")


def check_config(root):
    if (hashlib.sha256((root / "pnpm-workspace.yaml").read_bytes()).hexdigest() != WORKSPACE
            or (root / ".npmrc").read_text().strip() != "node-linker=hoisted"
            or json.loads((root / "package.json").read_text())["pnpm"]["onlyBuiltDependencies"] !=
            ["bufferutil", "esbuild", "utf-8-validate"]):
        raise ValueError("Review upstream installation policy changes")


def main():
    files = subprocess.check_output(
        ["git", "-C", SOURCE, "ls-tree", "-r", "-z", "HEAD"], timeout=45).split(b"\0")
    if len(files) < 2 or files[-1]:
        raise ValueError("Incomplete source inventory")
    check_index(files[:-1])
    check_config(SOURCE)
    print(f"MWA install policy and {len(files) - 1} tracked source paths checked")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, RecursionError, subprocess.SubprocessError):
        sys.exit("MWA source policy changed. Review tracked files and pnpm settings before installation.")

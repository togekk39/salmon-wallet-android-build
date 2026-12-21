"""Compare security-sensitive original files with the actual patched Android source export."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import zipfile

BASE = Path(__file__).resolve().parents[1]
PIN = "7400656b72a9a9bd58364e3165eb5b5c24dd8bcb"
M = "apps/mobile/"
S = "packages/shared/src/"
GROUPS = {
    "crypto and vault storage": (S+"crypto/", S+"storage/"),
    "hardware bridge and signer": (M+"plugins/withSeedVault.js", M+"src/seed-vault/",
                                    M+"app/(auth)/seed-vault.tsx", S+"blockchain/solana/seed-vault-signer.ts"),
    "secure storage and biometric": (M+"src/security/", M+"app/(auth)/biometric-setup.tsx",
                                     M+"src/contexts/BiometricContext.tsx"),
    "mobile wallet adapter": (M+"plugins/withMobileWalletAdapter.js", M+"src/mwa/",
                              S+"utils/mwa.ts", S+"utils/mwa-sign.ts"),
    "payment and QR views": (M+"src/components/QRCode/", M+"src/components/QRScanner/",
                             M+"src/components/SolanaPayRequestSheet/"),
    "licenses": ("LICENSE", "NOTICE"),
}


def verify(path, source):
    git = ["git", "-C", source]
    if subprocess.check_output(git + ["rev-parse", "HEAD"], text=True).strip() != PIN:
        raise ValueError("Wrong source")
    with path.open("rb") as raw:
        print(hashlib.file_digest(raw, "sha256").hexdigest(), "source archive")
    paths = subprocess.check_output(git + ["ls-tree", "--name-only", "-r", "-z", PIN]).decode().split("\0")
    print("Upstream", PIN)
    prefix = "salmon-direct-source/"
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or archive.testzip() is not None:
            raise ValueError("Invalid archive")
        exported = [p[len(prefix):] for p in names if p.startswith(prefix) and not p.endswith("/")]
        for group, roots in GROUPS.items():
            def select(files):
                return {p for p in files if ".test." not in p and ".spec." not in p
                        and any(p == root or (root.endswith("/") and p.startswith(root)) for root in roots)}
            original = select(paths)
            if not all(any(p == r or (r.endswith("/") and p.startswith(r)) for p in original) for r in roots):
                raise ValueError("Unmatched source path in " + group)
            if original != select(exported):
                raise ValueError("Review file additions or removals in " + group)
            digest = hashlib.sha256()
            for name in sorted(original):
                content = subprocess.check_output(git + ["show", PIN + ":" + name])
                if archive.read(prefix + name) != content:
                    raise ValueError("Review changed file " + name)
                digest.update(name.encode() + b"\0" + hashlib.sha256(content).digest())
            print("PASS", group, len(original), "unchanged files", digest.hexdigest())
    print("Static file comparison only. External callers, compiled APK and hardware behavior require separate tests.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_zip", type=Path)
    parser.add_argument("--source", type=Path, default=BASE / "work/upstream")
    args = parser.parse_args()
    verify(args.source_zip, args.source)

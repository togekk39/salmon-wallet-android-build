"""Bind automatic direct builds to one reviewed lockfile delta, before audit and install."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patches/mwa/06-reviewed-lock.patch"


def active():
    return os.getenv("CHANNEL") == "pr" or (os.getenv("CHANNEL") == "mwa-test" and os.getenv("MWA_AUTOMATIC") == "true"
            and int(os.environ["CODE"]) >= 7)


def verify(folder):
    if os.getenv("FORK_SOURCE"):
        sys.path.insert(0, str(ROOT / "scripts"))
        import fork_input
        fork_input.verify(folder)
        return
    expected = PATCH.read_bytes() if active() else b""
    actual = subprocess.check_output(
        ["git", "diff", "--binary", "--no-ext-diff", "--no-color", "HEAD"], cwd=folder)
    if actual != expected:
        raise ValueError("Unexpected source changes or lockfile drift")
    if expected:
        files = subprocess.check_output(
            ["git", "diff", "--name-only", "-z", "HEAD"], cwd=folder).split(b"\0")
        if files != [b"package.json", b"pnpm-lock.yaml", b""]:
            raise ValueError("Dependency overlay touches unrelated files")


def install(folder):
    if os.getenv("FORK_SOURCE"):
        verify(folder)
        return
    subprocess.run(["git", "diff", "--quiet", "--exit-code", "HEAD"], cwd=folder, check=True)
    if active():
        subprocess.run(["git", "apply", "--whitespace=error", PATCH], cwd=folder, check=True)
    verify(folder)


if __name__ == "__main__":
    {"install": install, "verify": verify}[sys.argv[1]](ROOT / "work/upstream")

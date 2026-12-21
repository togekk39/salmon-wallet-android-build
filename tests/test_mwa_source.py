import runpy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

policy = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/check-mwa-source.py"))


class SourceReview(unittest.TestCase):
    def test_index(self):
        policy["check_index"]([b"100755 blob a\tscripts/check.sh", b"100644 blob b\t.npmrc"])
        for path in (b"100644 blob b\tnative/extra.DEX", b"100644 blob x\tapps/mobile/.npmrc",
                     b"120000 blob c\tlink", b"160000 commit d\tsubmodule", b"100644 blob e\t.pnpmfile.cjs"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                policy["check_index"]([path])

    def test_install_policy(self):
        f = policy["check_config"]
        with TemporaryDirectory() as tmp:
            src = Path(tmp)
            (src / "pnpm-workspace.yaml").write_bytes(b"")
            (src / ".npmrc").write_text("node-linker=hoisted\n")
            manifest = src / "package.json"
            manifest.write_text('{"pnpm":{"onlyBuiltDependencies":["bufferutil","esbuild","utf-8-validate"]}}')
            with self.assertRaises(ValueError):
                f(src)
            with patch.dict(f.__globals__, WORKSPACE=policy["hashlib"].sha256(b"").hexdigest()):
                f(src)
                manifest.write_text('{"pnpm":{"onlyBuiltDependencies":["other"]}}')
                with self.assertRaises(ValueError):
                    f(src)

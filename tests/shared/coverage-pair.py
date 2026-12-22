"""Check the official test-only V8 reporter byte-for-byte before the isolated coverage job."""
import argparse
from pathlib import Path
import json
import os
import shutil

root = Path(__file__).resolve().parents[2]
modules = root / "work/upstream/node_modules"
old = modules / "@vitest/coverage-v8"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("download", type=Path)
parser.add_argument("--install-on-runner", action="store_true")
args = parser.parse_args()
new = args.download.resolve() / "package"


def files(folder):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Missing or symlinked reporter")
    data = {}
    for path in folder.rglob("*"):
        relative = path.relative_to(folder)
        if relative.parts[0] == 'node_modules' and folder == old:
            continue
        if path.is_symlink():
            raise ValueError("Unexpected link")
        if path.is_file():
            data[str(relative)] = path.read_bytes()
    return data


def version(folder):
    return json.loads((folder / 'package.json').read_text())['version']


if version(old) != '4.1.11' or version(new) != '4.1.12':
    raise ValueError('Review coverage version')
if any(version(modules / p) != '4.1.12' for p in ('vitest', '@vitest/utils')):
    raise ValueError('Review Vitest packages')
expected = files(old)
for name in ('package.json', 'dist/provider.js'):
    expected[name] = expected[name].replace(b'4.1.11', b'4.1.12')
if expected != files(new):
    raise ValueError('Unexpected differences in official reporter')
print("PASS official reporter file list and all bytes except expected version references")
if args.install_on_runner:
    if (os.environ.get('GITHUB_ACTIONS') != 'true' or
            os.environ.get('GITHUB_REF') not in ('refs/heads/codex/direct-rpc', 'refs/heads/main') or
            not new.is_relative_to(Path(os.environ['RUNNER_TEMP']).resolve())):
        raise ValueError('Only replace the reporter in the disposable test job')
    shutil.move(str(old), str(new.parent / 'previous'))
    shutil.copytree(new, old)
    if files(old) != expected:
        raise ValueError("Unexpected copy")

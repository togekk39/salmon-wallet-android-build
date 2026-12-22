"""Use a pinned, already integrated source tree. Do not replay the application patches."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config/mwa-fork.json').read_text())
FOLDER = ROOT / 'work/upstream'


def sha(value):
    if not re.fullmatch('[a-f0-9]{40}', value):
        raise ValueError('Invalid fork pin')
    return value


def verify(folder):
    source = sha(os.environ['FORK_SOURCE'])
    snapshot = sha(os.environ['FORK_SNAPSHOT'])
    original = os.getenv('FORK_ORIGINAL') == 'true'
    head = snapshot if original else source
    if subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=folder, text=True).strip() != head:
        raise ValueError('Wrong fork revision')
    for name, expected in CONFIG['dependencies'].items():
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
            raise ValueError('Review new fork dependency inputs')
    # Upstream source tests use the reviewed workspace manifests and their matching lock.
    subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--', '.',
                    *(':(exclude)' + name for name in CONFIG['dependencies'])], cwd=folder, check=True)


def checkout():
    if os.environ['CHANNEL'] != 'mwa-test' or os.environ['MWA_AUTOMATIC'] != 'true' or int(os.environ['CODE']) < 11:
        raise ValueError('Invalid fork build')
    source = sha(os.environ['FORK_SOURCE'])
    snapshot = sha(os.environ['FORK_SNAPSHOT'])
    pin = sha(os.environ['PIN'])
    url = 'https://github.com/' + CONFIG['repository'] + '.git'
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=FOLDER)
    git('fetch', '--no-tags', '--depth=1', url, source, snapshot)
    if git('log', '-1', '--format=%s', snapshot).decode().strip() != (
            'Snapshot Salmon-HQ/salmon-wallet-frontend ' + pin + ' (upstream workflows archived)'):
        raise ValueError('Snapshot origin mismatch')
    original = os.getenv('FORK_ORIGINAL') == 'true'
    git('checkout', '--detach', snapshot if original else source)
    if original:
        git('restore', '--source=' + source, '--worktree', '--', *CONFIG['dependencies'])
    verify(FOLDER)
    print('Pinned upstream, snapshot, fork:', pin, snapshot, source)


if __name__ == '__main__':
    checkout()

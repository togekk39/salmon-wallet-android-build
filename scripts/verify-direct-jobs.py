"""Read-only check of public Actions job links in the second Android test report.

Requires git history and gh. This verifies run identity and reported conclusions,
not individual log messages, ledger inclusion, user signatures or release eligibility.
"""
from collections import defaultdict
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / 'docs/direct-evidence'
REPO = 'togekk39/salmon-wallet-android-build'
SOURCE = '87e04d2f521dd5310f2939a14783d3df11a7a5a7'
CASES = {'network', 'upgrade', 'settings', 'accounts', 'payment', 'bitcoin', 'migration', 'biometric'}
URL = re.compile(r'https://github\.com/' + re.escape(REPO) + r'/actions/runs/([0-9]+)/job/([0-9]+)')


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def api(path):
    return json.loads(subprocess.check_output(
        ['gh', 'api', f'repos/{REPO}/actions/runs/{path}'], timeout=60, cwd=ROOT))


def main():
    runs = defaultdict(dict)
    for path in sorted(EVIDENCE.glob('rc7-*.txt')):
        first = path.read_text().splitlines()[0]
        if not first.startswith('https://'):
            continue
        pair = URL.fullmatch(first)
        check(pair, f'Unexpected URL in {path.name}')
        run, job = map(int, pair.groups())
        check(job not in runs[run], 'Duplicate job evidence')
        runs[run][job] = path
    check({p.stem[4:] for p in runs[50876802553].values()} == CASES, 'Missing device evidence')
    seen = set()
    print('Read-only Actions check. Includes earlier failures. No release ledger or signing changes.')
    for run, refs in sorted(runs.items()):
        record = api(run)
        sha = record['head_sha']
        check(record['id'] == run and record['head_repository']['full_name'] == REPO
              and record['head_branch'] == 'codex/direct-rpc' and record['event'] == 'push'
              and record['status'] == 'completed' and re.fullmatch(r'[0-9a-f]{40}', sha)
              and re.fullmatch(r'\.github/workflows/direct-[a-z0-9-]+\.yml', record['path']),
              f'Unexpected run origin {run}')
        subprocess.run(['git', 'merge-base', '--is-ancestor', sha, 'HEAD'], cwd=ROOT, check=True)
        subprocess.run(['git', 'diff', '--no-ext-diff', '--quiet', SOURCE, sha, '--', 'patches',
                        'tests/mwa/identity.patch', 'config', '.github/actions/source',
                        'scripts/assemble.sh', 'scripts/prepare.py', 'scripts/install.sh',
                        'scripts/direct_lock.py'], cwd=ROOT, check=True)
        jobs = api(f'{run}/jobs?per_page=100')
        check(len(jobs['jobs']) == jobs['total_count'], 'Incomplete Actions result')
        observed = {row['id']: row for row in jobs['jobs']}
        print(run, record['path'], sha, record['conclusion'])
        for job, path in sorted(refs.items()):
            row = observed[job]
            check(row['run_id'] == run and row['head_sha'] == sha and row['status'] == 'completed',
                  f'Unexpected job {job}')
            expected = 'failure' if path.stem[4:] in HISTORICAL_FAILURES else 'success'
            check(row['conclusion'] == expected and record['conclusion'] == expected,
                  f'Check job conclusion for {path.name}')
            if run == 50876802553:
                check(row['name'] == f'device / traffic ({path.stem[4:]})', 'Unexpected device job')
            print(' ', job, path.name, row['conclusion'])
            seen.add(path.stem[4:])
    check(CASES | HISTORICAL_FAILURES | {'build', 'mwa', 'c8-compile', 'c8-upgrade', 'phone-inputs',
          'quality', 'recipe', 'chains', 'mobile', 'v1', 'sendbitcoin-final', 'shared-bitcoin'} <= seen,
          'Evidence collection incomplete')
    print('PASS job identity, run conclusions and selected Android source inputs for', len(seen), 'job links')


HISTORICAL_FAILURES = {'shared-unit', 'shared-first-ledger', 'shared-bitcoin-attempt'}

if __name__ == '__main__':
    main()

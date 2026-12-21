"""Read-only check of public Actions job links in the Android test reports.

Requires git history and gh. This verifies run identity and reported conclusions,
not individual log messages, ledger inclusion, user signatures or release eligibility.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / 'docs/direct-evidence'
REPO = 'togekk39/salmon-wallet-android-build'
SOURCES = {2: '87e04d2f521dd5310f2939a14783d3df11a7a5a7',
           3: '93b786daa9f2f67d0ee7dc7adc6b6fdeea9bfc58'}
CASES = {'network', 'upgrade', 'settings', 'accounts', 'payment', 'bitcoin', 'migration', 'biometric'}
URL = re.compile(r'https://github\.com/' + re.escape(REPO) + r'/actions/runs/([0-9]+)/job/([0-9]+)')


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def api(path):
    return json.loads(subprocess.check_output(
        ['gh', 'api', f'repos/{REPO}/actions/runs/{path}'], timeout=60, cwd=ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--round', type=int, choices=sorted(SOURCES), default=2)
    revision = parser.parse_args().round
    source = SOURCES[revision]
    prefix = {2: 'rc7-', 3: 'rc8-'}[revision]
    failures = HISTORICAL_FAILURES if revision == 2 else set()
    runs = defaultdict(dict)
    for path in sorted(EVIDENCE.glob(prefix + '*.txt')):
        first = path.read_text().splitlines()[0]
        if not first.startswith('https://'):
            continue
        pair = URL.fullmatch(first)
        check(pair, f'Unexpected URL in {path.name}')
        run, job = map(int, pair.groups())
        check(job not in runs[run], 'Duplicate job evidence')
        runs[run][job] = path
    device_runs = {run for run, jobs in runs.items()
                   if any(p.stem[4:] in CASES for p in jobs.values())}
    check(len(device_runs) == 1, 'Require one consistent Android device matrix')
    device = device_runs.pop()
    check(revision != 2 or device == 50876802553, 'Unexpected archived matrix')
    check({p.stem[4:] for p in runs[device].values()} == CASES, 'Missing device evidence')
    if revision == 3:
        # Bind every category to the respective workflow and the exact test binary pair.
        required = {'build': 'build', 'mwa': 'build', 'c8-compile': 'step', 'recipe': 'step',
                    'c8-quality': 'step', 'c8-upgrade': 'step', 'phone-inputs': 'readback',
                    'quality': 'quality', 'mobile': 'mobile', 'screens': 'screens',
                    'chains': 'integration', 'v1': 'v1', 'shared': 'shared', 'public': 'check',
                    **{case: 'device' for case in CASES}}
        check({p.stem[4:] for jobs in runs.values() for p in jobs.values()} == required.keys(),
              'Incomplete or unexpected third-round evidence')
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
        subprocess.run(['git', 'diff', '--no-ext-diff', '--quiet', source, sha, '--', 'patches',
                        'tests/mwa/identity.patch', 'config', '.github/actions/source',
                        'scripts/assemble.sh', 'scripts/retry-gradle.sh', 'scripts/prepare.py', 'scripts/install.sh',
                        'scripts/direct_lock.py'], cwd=ROOT, check=True)
        if revision == 3:
            check(record['run_attempt'] == (2 if run == 50906357397 else 1), 'Unexpected run attempt')
            for evidence in refs.values():
                workflow = required[evidence.stem[4:]]
                check(record['path'] == f'.github/workflows/direct-{workflow}.yml', 'Mismatched workflow')
                if workflow in ('build', 'step'):
                    expected_run, expected_sha = {
                        'build': (50906309194, source),
                        'step': (50906357397, '245e78f00e3e8f31ac9a398987c2d3a13074c282'),
                    }[workflow]
                    check((run, sha) == (expected_run, expected_sha), 'Different build pair')
                if workflow in ('device', 'readback'):
                    inputs = subprocess.check_output(
                        ['git', 'show', sha + ':' + record['path']], text=True, cwd=ROOT)
                    check(source in inputs and '50906309194' in inputs, 'Wrong c7 input')
                    if workflow == 'readback':
                        check('245e78f00e3e8f31ac9a398987c2d3a13074c282' in inputs and '50906357397' in inputs,
                              'Wrong c8 input')
        jobs = api(f'{run}/jobs?per_page=100' + ('&filter=all' if revision == 3 else ''))
        check(len(jobs['jobs']) == jobs['total_count'], 'Incomplete Actions result')
        observed = {row['id']: row for row in jobs['jobs']}
        print(run, record['path'], sha, record['conclusion'])
        for job, path in sorted(refs.items()):
            row = observed[job]
            if revision == 3:
                key = path.stem[4:]
                if run == 50906357397:
                    check(job == {'c8-compile': 157139463543, 'c8-upgrade': 157174588712,
                                  'recipe': 157139462570, 'c8-quality': 157139462928}[key],
                          'Wrong isolated c8 evidence')
                check(row['run_attempt'] == (2 if key == 'c8-upgrade' else 1), 'Wrong job attempt')
            check(row['run_id'] == run and row['head_sha'] == sha and row['status'] == 'completed',
                  f'Unexpected job {job}')
            expected = 'failure' if path.stem[4:] in failures else 'success'
            check(row['conclusion'] == expected and record['conclusion'] == expected,
                  f'Check job conclusion for {path.name}')
            if run == device:
                check(row['name'] == f'device / traffic ({path.stem[4:]})', 'Unexpected device job')
            print(' ', job, path.name, row['conclusion'])
            seen.add(path.stem[4:])
    if revision == 2:
        check(CASES | failures | {'build', 'mwa', 'c8-compile', 'c8-upgrade', 'phone-inputs',
              'quality', 'recipe', 'chains', 'mobile', 'v1', 'sendbitcoin-final', 'shared-bitcoin'} <= seen,
              'Evidence collection incomplete')
    print('PASS job identity, run conclusions and selected Android source inputs for', len(seen), 'job links')


HISTORICAL_FAILURES = {'shared-unit', 'shared-first-ledger', 'shared-bitcoin-attempt'}

if __name__ == '__main__':
    main()

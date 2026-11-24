#!/usr/bin/env python3
"""Build and test an explicit frozen grid job, resumably, in the project venv.

Usage: python scripts/complete-compatibility.py JOB_DIRECTORY [--workers 4]
The directory must contain job.json (catalog, image_manifest, jobs). Each job
names a system, target profile, RID, line and SDK tracks. Nothing is published.
Completed attempts, including failures, are retained; use a new job to retry.
"""
import argparse
import concurrent.futures
import datetime as dt
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vault.catalog import digest, select
from vault.compatibility import STAGES, report, run_case
from vault.components import build_components
from vault.packaging import build_integration
from vault.sources import local_archive


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(path)


def build(job, catalog, output):
    inputs = []
    for track in ('baseline', 'feature'):
        if any(r['product'] == 'sdk' and r['line'] == job['line'] and
               r.get('track', 'baseline') == track for r in catalog['products']):
            row, artifact = select(catalog, 'sdk', job['line'], job['rid'], None, track)
            inputs.append((row, artifact, local_archive(artifact)))
    # Historical 1.x SDKs bundle multiple runtime/host identities. Preserve the
    # bundle intact; standalone runtime host bytes can conflict with that SDK.
    if not job['line'].startswith('1.'):
        row, artifact = select(catalog, 'runtime', job['line'], job['rid'])
        inputs.append((row, artifact, local_archive(artifact)))
    paths = build_components(inputs, job['target'], job['profile'], output,
                             'Dotnet Vault <dotnet-vault@fis.bm>', job['revision'])
    paths.append(build_integration(job['target'], job['profile'],
                                  sorted({r['line'] for r in catalog['products']}),
                                  output, 'Dotnet Vault <dotnet-vault@fis.bm>', job['revision']))
    return [{'path': str(p), 'sha256': digest(p, 'sha256')} for p in paths]


def build_job(base, job):
    directory = base / 'builds' / job['id']
    directory.mkdir(parents=True, exist_ok=True)
    receipt = directory / 'result.json'
    if receipt.exists():
        result = read(receipt)
        for package in result.get('packages', []):
            if digest(package['path'], 'sha256') != package['sha256']:
                raise ValueError('Built package changed: ' + package['path'])
        return result
    attempt = directory / ('attempt-' + dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%f'))
    attempt.mkdir()
    with (attempt / 'build.log').open('x') as log:
        process = subprocess.run([sys.executable, __file__, str(base), '--build', job['id'],
                                  '--destination', str(attempt)], stdout=log, stderr=subprocess.STDOUT)
    result = {'status': 'pass' if process.returncode == 0 else 'failed',
              'log': str(attempt / 'build.log'), 'exit_code': process.returncode,
              'packages': read(attempt / 'packages.json') if process.returncode == 0 else []}
    write(receipt, result)
    return result


def cases_for(job, result):
    for track in job['tracks']:
        packages = {'id': job['id'] + '-' + track, 'line': job['line'], 'track': track,
                    'architecture': 'amd64', 'online_restore': job['line'].startswith('2.'),
                    'aspnet_http_tls': int(job['line'].split('.')[0]) >= 6,
                    'files': [p['path'] for p in result['packages']],
                    'experimental_profile': True}
        yield {'id': job['system']['id'] + '--' + packages['id'],
               'system': job['system'], 'packages': packages}


def test_case(case, build_result, output, manifest, timeout):
    previous = output / case['id'] / 'result.json'
    if previous.exists():
        result = read(previous)
        if result['packages'] != case['packages']:
            raise ValueError('Case inputs changed on resume')
        return result
    if previous.parent.exists():
        # An interrupted attempt is evidence; keep it outside the active case.
        previous.parent.rename(previous.parent.with_name(case['id'] + '.interrupted-' +
                               dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%f')))
    if build_result['status'] == 'pass':
        return run_case(case, output, timeout, manifest)
    previous.parent.mkdir()
    result = {**case, 'status': 'failed', 'scope': 'package-build',
              'started': dt.datetime.now(dt.timezone.utc).isoformat(),
              'stages': {**dict.fromkeys(STAGES, 'not-run'), 'package-build': 'failed'},
              'error': 'Package construction failed; OS execution was not reached.'}
    (previous.parent / 'probe.log').write_text(Path(build_result['log']).read_text())
    write(previous, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--build')
    parser.add_argument('--destination', type=Path)
    args = parser.parse_args()
    if sys.prefix == sys.base_prefix:
        parser.error('Activate the project Python venv first')
    if not 1 <= args.workers <= 4:
        parser.error('Use between one and four Docker workers')
    base = args.directory.resolve()
    config = read(base / 'job.json')
    if args.build:
        job = next(j for j in config['jobs'] if j['id'] == args.build)
        write(args.destination / 'packages.json', build(job, read(config['catalog']), args.destination))
        return
    with (base / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        inputs = [base / 'job.json', Path(config['catalog']), Path(config['image_manifest']),
                  Path(__file__), *sorted((ROOT / 'vault').glob('*.py')),
                  *sorted((ROOT / 'vault/data').glob('*.*')),
                  *sorted((ROOT / 'tests/compatibility').glob('*'))]
        hashes = {str(p): digest(p, 'sha256') for p in inputs if p.is_file()}
        frozen = base / 'inputs.json'
        if frozen.exists() and read(frozen) != hashes:
            raise ValueError('Inputs changed: use a new job directory')
        if not frozen.exists():
            write(frozen, hashes)
        output = Path(config['output'])
        output.mkdir(parents=True, exist_ok=True)
        rows, cases, tests = [], [], []
        count = sum(len(j['tracks']) for j in config['jobs'])
        print(f"Building {len(config['jobs'])} OS/line sets; testing {count} cells", flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as builders, \
                concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as runners:
            pending = {builders.submit(build_job, base, job): job for job in config['jobs']}
            for future in concurrent.futures.as_completed(pending):
                job = pending[future]
                result = future.result()
                for case in cases_for(job, result):
                    cases.append(case)
                    tests.append(runners.submit(test_case, case, result, output,
                                                Path(config['image_manifest']), config.get('timeout', 900)))
                write(output / 'plan.json', cases)
                print('Built', job['id'], result['status'], flush=True)
            for future in concurrent.futures.as_completed(tests):
                rows.append(future.result())
                report(rows, output)
                if len(rows) % 10 == 0 or len(rows) == count:
                    counts = {s: sum(r['status'] == s for r in rows) for s in sorted({r['status'] for r in rows})}
                    print(len(rows), '/', count, counts, flush=True)
        if len(rows) != count:
            raise ValueError('Incomplete result set')
        print(output / 'MATRIX.md', flush=True)


if __name__ == '__main__':
    main()

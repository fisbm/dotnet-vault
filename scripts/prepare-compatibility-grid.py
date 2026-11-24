#!/usr/bin/env python3
"""Freeze explicit experimental profiles for the manual amd64 Docker grid."""
import argparse
import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vault.catalog import digest


def read(path):
    return json.loads(Path(path).read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--images', type=Path, required=True)
    parser.add_argument('--catalog', type=Path, default=Path('catalog/releases.json'))
    parser.add_argument('--systems', type=Path, default=Path('config/compatibility.json'))
    parser.add_argument('--targets', type=Path, default=Path('config/targets.json'))
    parser.add_argument('--previous-site-config', type=Path,
                        help='Skip current package sets already supplied in this reviewed site config')
    parser.add_argument('--revision', default='15')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if sys.prefix == sys.base_prefix:
        parser.error('Activate the project venv first')
    if not args.revision.isdigit():
        parser.error('Revision must be a positive integer')
    catalog, profiles = read(args.catalog), read(args.targets)
    systems = read(args.systems)['systems']
    if any(s['architecture'] != 'amd64' for s in systems):
        parser.error('This experimental profile generator is amd64 only; native ARM is deferred')
    covered = set()
    if args.previous_site_config:
        previous = read(args.previous_site_config)
        sets = {p['id']: p for p in previous['package_sets']}
        covered = {(m['target'], sets[k]['line'], sets[k].get('track', 'baseline'))
                   for k, m in previous['site_package_sets'].items()
                   if m.get('current') and sets[k]['files']}
    tracks = {}
    for row in catalog['products']:
        if row['product'] == 'sdk':
            tracks.setdefault(row['line'], []).append(row.get('track', 'baseline'))
    jobs = []
    for system in systems:
        target = system['id'].removesuffix('-amd64')
        for line, selected_tracks in tracks.items():
            missing = [t for t in selected_tracks if (system['id'], line, t) not in covered]
            if not missing:
                continue
            profile = copy.deepcopy(profiles[target])
            profile['lines'] = {p: sorted(set([line] + (['1.0', '1.1'] if line.startswith('1.') else [])))
                                for p in ('sdk', 'runtime', 'aspnetcore-runtime')}
            profile.pop('excluded_lines_by_rid', None)
            rid = 'linux-x64'
            if line in ('1.0', '1.1'):
                rid = ('debian-x64' if line == '1.0' else 'debian.9-x64') if target.startswith('debian') else 'ubuntu.16.04-x64'
            profile.update(rids=[rid], experimental=True,
                           notes='Explicit grid experiment; matching OS libraries only. Probe success is not general support.')
            if line in ('1.0', '1.1', '2.0'):
                profile['depends'] = [d for d in profile['depends'] if not d.startswith(('libssl', 'libcurl'))]
                profile['depends'] += ['libcurl3', 'libssl1.0.2' if target.startswith('debian') else 'libssl1.0.0']
                for dep in ('libunwind8', 'libuuid1'):
                    if dep not in profile['depends']:
                        profile['depends'].append(dep)
            elif int(line.split('.')[0]) < 6:
                if 'libunwind8' not in profile['depends']:
                    profile['depends'].append('libunwind8')
                if not any(d.startswith('libcurl') for d in profile['depends']):
                    profile['depends'].append('libcurl4')
            jobs.append({'id': f'{target}-sdk{line}-r{args.revision}', 'target': target,
                         'system': system, 'line': line, 'tracks': missing, 'rid': rid,
                         'revision': args.revision, 'profile': profile})
    images = read(args.images)
    images['derived_from'] = {'path': str(args.images), 'sha256': digest(args.images, 'sha256'),
                             'reason': 'Explicit signed distro archive-source recipes; image bytes unchanged'}
    for system in systems:
        matches = [r for r in images['images'] if r['system']['id'] == system['id']]
        if len(matches) != 1:
            parser.error('Missing or ambiguous frozen image: ' + system['id'])
        record = matches[0]
        if any(record['system'][k] != system[k] for k in ('image', 'architecture')):
            parser.error('Frozen image/platform changed: ' + system['id'])
        record['system'] = system
    args.directory.mkdir(parents=True, exist_ok=False)
    for name, data in [('catalog.json', catalog), ('images.json', images),
                       ('job.json', {'catalog': str(args.directory / 'catalog.json'),
                                     'image_manifest': str(args.directory / 'images.json'),
                                     'output': str(args.output), 'timeout': 900, 'jobs': jobs})]:
        (args.directory / name).write_text(json.dumps(data, indent=2) + '\n')
    print(len(jobs), 'build sets;', sum(len(j['tracks']) for j in jobs), 'cells; no builds or Docker execution yet')


if __name__ == '__main__':
    main()

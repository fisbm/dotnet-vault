#!/usr/bin/python3
"""Manage the shared installation. Python 3.5+; never executes upstream code.

Package payloads are immutable dpkg-owned inputs. Only paths recorded in our
journal may be replaced or removed. The journal also makes interrupted updates
retryable. --root is solely for isolated filesystem tests.
"""
from __future__ import print_function
import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

BASE = 'usr/lib/dotnet'
STATE = 'var/lib/dotnet-integration'
PACKAGE = r'^(dotnet-(sdk|runtime|runtime-store|host|hostfxr|apphost-pack|targeting-pack|templates)|aspnetcore-(runtime|targeting-pack)|netstandard-targeting-pack)-[0-9]+\.[0-9]+(-feature)?$'


def version(value):
    main, sep, pre = value.partition('-')
    numbers = tuple(int(n) for n in main.split('.'))
    return numbers + (0 if sep else 1, tuple((0, int(p)) if p.isdigit() else (1, p) for p in pre.split('.')) if sep else ())


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=str(path.parent), delete=False) as stream:
        json.dump(data, stream, sort_keys=True)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
        temporary = stream.name
    os.replace(temporary, str(path))


def valid_relative(value):
    return bool(value) and not value.startswith('/') and all(p not in ('', '.', '..') for p in value.split('/'))


def read_manifest(path):
    with path.open() as stream:
        data = json.load(stream)
    if not re.match(PACKAGE, data['package']):
        raise ValueError('Invalid package in manifest')
    if not re.match(r'^[0-9]+\.[0-9]+$', data['line']):
        raise ValueError('Invalid line in manifest')
    version(data['version'])
    version(data['host_version'])
    for rel in data['files']:
        if not valid_relative(rel) or rel.split('/')[0].startswith('.'):
            raise ValueError('Unsafe payload path: ' + rel)
    return data


def desired_layout(root, packages):
    if len({m['architecture'] for m in packages.values()}) > 1:
        raise ValueError('A shared .NET root cannot mix CPU architectures')
    desired = {}
    providers = {}
    hosts = {}
    ordered = sorted(packages.values(), key=lambda m: (version(m['host_version']), version(m['version']), m['package']))
    for manifest in ordered:
        package = manifest['package']
        source = BASE + '/.packages/' + package
        for rel in manifest['files']:
            if rel in ('dotnet', 'dnx'):
                continue
            if rel.split('/')[0] in ('.packages', '.hosts') or rel.startswith('dotnet-vault-'):
                raise ValueError('Reserved payload path: ' + rel)
            providers[BASE + '/' + rel] = source + '/' + rel
        if 'dotnet' in manifest['files']:
            hosts[manifest['line']] = manifest
    for path, source in providers.items():
        desired[path] = {'kind': 'link', 'target': os.path.relpath(source, os.path.dirname(path))}
    for line, manifest in hosts.items():
        source = BASE + '/.packages/' + manifest['package']
        hostdir = BASE + '/.hosts/' + line
        desired[hostdir + '/dotnet'] = {'kind': 'copy', 'source': source + '/dotnet', 'sha256': sha(root / source / 'dotnet')}
        # Keep this line's hostfxr, while SDKs, frameworks and packs remain shared.
        for shared_path, provider in providers.items():
            rel = shared_path[len(BASE) + 1:]
            if rel.startswith('host/fxr/' + line + '.'):
                path = hostdir + '/' + rel
                desired[path] = {'kind': 'link', 'target': os.path.relpath(provider, os.path.dirname(path))}
        topdirs = {p[len(BASE) + 1:].split('/')[0] for p in providers if '/' in p[len(BASE) + 1:]}
        for directory in topdirs - {'host'}:
            desired[hostdir + '/' + directory] = {'kind': 'link', 'target': '../../' + directory}
        launcher = '#!/bin/sh\nexport DOTNET_ROOT=/' + hostdir + '\nexport DOTNET_MULTILEVEL_LOOKUP=0\nexec "$DOTNET_ROOT/dotnet" "$@"\n'
        desired['usr/bin/dotnet-vault-' + line] = {'kind': 'text', 'text': launcher, 'mode': 0o755}
    # Managed assemblies resolve their SDK installation root through the
    # dpkg-owned original path. Supply journaled links for split dependencies;
    # each SDK sees its own templates while packs/frameworks remain common.
    for manifest in ordered:
        if not manifest.get('component') or not manifest['package'].startswith('dotnet-sdk-'):
            continue
        source = BASE + '/.packages/' + manifest['package']
        own = {rel.split('/')[0] for rel in manifest['files']}
        template_name = manifest['package'].replace('dotnet-sdk-', 'dotnet-templates-', 1)
        # Apphost creation resolves file symlinks relative to the SDK root.
        # A directory alias to the shared pack tree would give its relative
        # file links the wrong base. Register direct per-file pack links here.
        if 'packs' not in own:
            for shared_path, provider in providers.items():
                rel = shared_path[len(BASE) + 1:]
                if rel.startswith('packs/'):
                    path = source + '/' + rel
                    desired[path] = {'kind': 'link', 'target': os.path.relpath(provider, os.path.dirname(path))}
        for directory in ('shared', 'host', 'templates', 'dotnet', 'store', 'additionalDeps'):
            if directory in ('store', 'additionalDeps') and not any(
                    p.startswith(BASE + '/' + directory + '/') for p in providers):
                continue
            if directory in own:
                continue
            if directory == 'templates':
                if template_name not in packages:
                    continue
                target = BASE + '/.packages/' + template_name + '/templates'
            else:
                target = BASE + '/' + directory
            path = source + '/' + directory
            desired[path] = {'kind': 'link', 'target': os.path.relpath(target, os.path.dirname(path))}
    host_manifests = [m for m in ordered if 'dotnet' in m['files']]
    if host_manifests:
        source = BASE + '/.packages/' + host_manifests[-1]['package'] + '/dotnet'
        if any('dnx' in m['files'] for m in ordered):
            # Upstream root scripts vary across SDK bands; the integration entry
            # point uses the ordinary SDK resolver, including user global.json.
            desired['usr/bin/dnx'] = {'kind': 'text', 'mode': 0o755,
                'text': '#!/bin/sh\nexec /usr/bin/dotnet dnx "$@"\n'}
        desired[BASE + '/dotnet'] = {'kind': 'copy', 'source': source, 'sha256': sha(root / source)}
        desired['usr/bin/dotnet'] = {'kind': 'link', 'target': '../lib/dotnet/dotnet'}
        desired['etc/dotnet/install_location'] = {'kind': 'text', 'text': '/' + BASE + '\n', 'mode': 0o644}
        architectures = {m['architecture'] for m in ordered}
        for architecture in architectures:
            arch = {'amd64': 'x64', 'arm64': 'arm64', 'armhf': 'arm'}[architecture]
            desired['etc/dotnet/install_location_' + arch] = {'kind': 'text', 'text': '/' + BASE + '\n', 'mode': 0o644}
    return desired


def matches(path, entry):
    if entry['kind'] == 'link':
        return path.is_symlink() and os.readlink(str(path)) == entry['target']
    if path.is_symlink() or not path.is_file():
        return False
    if entry['kind'] == 'copy':
        return sha(path) == entry['sha256']
    return path.read_bytes() == entry['text'].encode('utf-8')


def check_parents(root, path):
    parent = path.parent
    while parent != root:
        if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
            raise ValueError('Refusing non-directory parent: ' + str(parent))
        parent = parent.parent


def reconcile(root, packages, statepath, state):
    desired = desired_layout(root, packages)
    previous = state.get('owned', {})
    # Validate the whole change before touching any installation paths.
    for rel in set(previous) | set(desired):
        path = root / rel
        check_parents(root, path)
        if os.path.lexists(str(path)) and not any(matches(path, e) for e in previous.get(rel, [])):
            raise ValueError('Unmanaged or modified path; migrate/review before retrying: ' + str(path))
    owned = dict(previous)
    for rel, entry in desired.items():
        owned[rel] = previous.get(rel, []) + ([entry] if entry not in previous.get(rel, []) else [])
    directories = set(state.get('directories', []))
    for rel in desired:
        parent = (root / rel).parent
        while parent != root and not parent.exists():
            directories.add(str(parent.relative_to(root)))
            parent = parent.parent
    # Write intent before mutation so a killed maintainer script can be retried.
    journal = {'packages': packages, 'owned': owned, 'directories': sorted(directories)}
    atomic_json(statepath, journal)
    for rel, entry in sorted(desired.items()):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if matches(path, entry):
            continue
        fd, temporary = tempfile.mkstemp(prefix='.dotnet-layout-', dir=str(path.parent))
        os.close(fd)
        try:
            if entry['kind'] == 'link':
                os.unlink(temporary)
                os.symlink(entry['target'], temporary)
            elif entry['kind'] == 'copy':
                shutil.copyfile(str(root / entry['source']), temporary)
                os.chmod(temporary, 0o755)
            else:
                with open(temporary, 'w') as stream:
                    stream.write(entry['text'])
                os.chmod(temporary, entry['mode'])
            os.replace(temporary, str(path))
        finally:
            if os.path.lexists(temporary):
                os.unlink(temporary)
    for rel in sorted(set(previous) - set(desired), reverse=True):
        path = root / rel
        if os.path.lexists(str(path)):
            path.unlink()
    for rel in sorted(directories, key=lambda p: (p.count('/'), p), reverse=True):
        try:
            (root / rel).rmdir()
        except OSError:
            pass  # Never recursively remove a shared directory or user content.
    journal['owned'] = {rel: [entry] for rel, entry in desired.items()}
    journal['directories'] = [rel for rel in directories if (root / rel).is_dir()]
    atomic_json(statepath, journal)


def installed_manifest(root, package):
    if not package or not re.match(PACKAGE, package):
        raise ValueError('Invalid package argument')
    path = root / BASE / '.packages' / package / '.manifest.json'
    check_parents(root, path)
    if path.is_symlink():
        raise ValueError('Refusing symlinked manifest')
    manifest = read_manifest(path)
    if manifest['package'] != package:
        raise ValueError('Manifest identity mismatch')
    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', default='/')
    parser.add_argument('action', choices=['register', 'unregister', 'refresh', 'purge'])
    parser.add_argument('package', nargs='?')
    args = parser.parse_args()
    root = Path(args.root).resolve()
    statepath = root / STATE / 'state.json'
    statepath.parent.mkdir(parents=True, exist_ok=True)
    with (statepath.parent / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads(statepath.read_text()) if statepath.exists() else {}
        packages = dict(state.get('packages', {}))
        if args.action in ('register', 'refresh'):
            # dpkg can unpack replacement payloads before configuring either
            # integration or another component. Reload registered identities
            # only; newly unpacked packages still need explicit registration.
            packages = {name: installed_manifest(root, name) for name in packages}
        if args.action == 'register':
            packages[args.package] = installed_manifest(root, args.package)
        elif args.action == 'unregister':
            packages.pop(args.package, None)
        elif args.action == 'purge' and packages:
            raise ValueError('Cannot purge integration while payloads remain registered')
        reconcile(root, packages, statepath, state)
        if args.action == 'purge':
            statepath.unlink()
    if args.action == 'purge':
        (statepath.parent / 'lock').unlink()
        try:
            statepath.parent.rmdir()
        except OSError:
            pass


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        print('dotnet integration: ' + str(error), file=sys.stderr)
        sys.exit(1)

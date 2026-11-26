"""Split unmodified upstream archives into coinstallable Debian components.

Planning is performed over the complete selected SDK pair. Common pack paths
come from the newest SDK; runtime/host paths must agree byte for byte whenever
upstream gives them the same identity. No upstream executable is run here.
"""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
from pathlib import Path

from .catalog import debian_version, digest, version, write_json
from .packaging import COMPONENT_REVISION, SHARED_POOL_REVISION, field, package_version
from .policy import admitted_row, archive_integrity


COMPONENT_NAME = r"(?:dotnet-(?:sdk|runtime|runtime-deps|runtime-store|host|hostfxr|apphost-pack|targeting-pack|templates)|aspnetcore-(?:runtime|targeting-pack)|netstandard-targeting-pack)-[0-9]+\.[0-9]+(?:-feature)?"


def extract_input(row, artifact, archive, target_name, target, directory):
    if not admitted_row(row) or row['product'] not in ('sdk', 'runtime', 'aspnetcore-runtime'):
        raise ValueError('An admitted upstream product is required')
    if version(row['version']) is None or row['line'] != '.'.join(row['version'].split('.')[:2]):
        raise ValueError('Invalid upstream version/line')
    if target.get('status') != 'candidate' or row['line'] not in target['lines'].get(row['product'], []):
        raise ValueError(f"No candidate profile for {row['product']} {row['line']} on {target_name}")
    if artifact['rid'] not in target['rids'] or artifact['architecture'] not in ('amd64', 'arm64', 'armhf'):
        raise ValueError('Unsupported RID/architecture for target')
    if row['line'] in target.get('excluded_lines_by_rid', {}).get(artifact['rid'], []):
        raise ValueError('Known ABI incompatibility on target')
    if Path(archive).is_symlink() or digest(archive) != archive_integrity(artifact)['sha512']:
        raise ValueError('Archive does not match its admitted integrity hash')
    directory.mkdir()
    with tarfile.open(archive, 'r:gz') as tar:
        tar.extractall(directory, filter='data')
    files = {}
    for path in directory.rglob('*'):
        if path.is_symlink() and (not path.exists() or not path.resolve().is_relative_to(directory.resolve())):
            raise ValueError('Broken or external archive symlink')
        if not (path.is_file() or path.is_symlink()):
            continue
        rel = path.relative_to(directory).as_posix()
        if rel.split('/')[0].startswith('.') or rel.startswith('dotnet-vault-'):
            raise ValueError('Reserved integration path in archive')
        files[rel] = path
    if 'dotnet' not in files or not os.access(files['dotnet'], os.X_OK):
        raise ValueError('Archive lacks executable dotnet host')
    notices = {k: v for k, v in files.items() if '/' not in k and
               ('license' in k.lower() or 'thirdpartynotice' in k.lower())}
    if not notices:
        raise ValueError('Archive lacks root license/notice files')
    hosts = {p.split('/')[2] for p in files if p.startswith('host/fxr/')}
    legacy_bundle = (row['product'] == 'sdk' and row['version'] == '1.1.14'
                     and artifact['rid'] == 'ubuntu.16.04-x64'
                     and hosts == {'1.0.1', '1.1.13'})
    legacy_bundle = legacy_bundle or (row['product'] == 'sdk' and row['version'] == '1.0.4'
                     and artifact['rid'] in ('debian-x64', 'ubuntu.16.04-x64')
                     and hosts == {'1.0.1', '1.1.0'})
    if not hosts or any(version(h) is None for h in hosts) or (len(hosts) != 1 and not legacy_bundle):
        raise ValueError('Expected one versioned host/fxr in archive')
    return files, notices, max(hosts, key=version)


def shared_variant(root):
    """Identify the complete package tree, including its control and provenance."""
    fingerprint = hashlib.sha256()
    for path in sorted(root.rglob('*')):
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            content = os.readlink(path)
        elif stat.S_ISREG(mode):
            content = digest(path, 'sha256')
        else:
            content = None
        entry = [path.relative_to(root).as_posix(), mode, content]
        fingerprint.update(json.dumps(entry).encode() + b'\n')
    return fingerprint.hexdigest()[:24]


def build_components(inputs, target_name, target, output, maintainer, revision=None, *, shared_pool=False):
    """inputs: explicit (catalog row, artifact, locally verified archive) tuples.

    All SDK tracks for the requested lines must be planned together to produce one canonical
    common pack set. The CLI supplies every selected track; runtime-only input
    is also supported. Returned packages contain no production signing material.
    """
    if target_name == 'shared':
        raise ValueError('Shared is a reserved package target')
    if revision is None:
        revision = SHARED_POOL_REVISION if shared_pool else COMPONENT_REVISION
    package_version('1', revision, target_name)
    if not inputs or len({a['architecture'] for _, a, _ in inputs}) != 1:
        raise ValueError('Inputs must have one architecture')
    sdk_rows = [r for r, _, _ in inputs if r['product'] == 'sdk']
    if len({(r['line'], r.get('track', 'baseline')) for r in sdk_rows}) != len(sdk_rows):
        raise ValueError('Duplicate SDK track')
    for row in sdk_rows:
        track = row.get('track', 'baseline')
        if track not in ('baseline', 'feature'):
            raise ValueError('Invalid SDK track')
        parsed = version(row['version'])
        if parsed and parsed[0] >= 3 and (parsed[2] // 100 == 1) != (track == 'baseline'):
            raise ValueError('SDK track does not match feature band; regenerate catalog')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    architecture = inputs[0][1]['architecture']
    specs = {}
    sdk_dependencies = {}
    overlap = []
    with tempfile.TemporaryDirectory(prefix='.components-', dir=output) as tmp:
        temporary = Path(tmp)

        def spec(name, upstream, row, host, artifact):
            if not re.fullmatch(COMPONENT_NAME, name) or version(upstream) is None:
                raise ValueError('Invalid component identity: ' + name)
            item = specs.setdefault(name, {'name': name, 'version': upstream, 'row': row,
                'host': host, 'files': {}, 'sources': [], 'depends': set(), 'file_versions': {}})
            if version(upstream) > version(item['version']):
                item.update(version=upstream, row=row, host=host)
            source = {'product': row['product'], 'version': row['version'],
                      'track': row.get('track'), 'url': artifact['url'], 'sha512': artifact['sha512'],
                      'integrity': archive_integrity(artifact)}
            if source not in item['sources']:
                item['sources'].append(source)
            return item

        # Highest SDK supplies shared targeting-pack paths on overlap. Runtime
        # archives sort first; conflicting runtime bytes fail regardless of order.
        ordered = sorted(inputs, key=lambda i: (i[0]['product'] == 'sdk', version(i[0]['version'])))
        for index, (row, artifact, archive) in enumerate(ordered):
            files, notices, host = extract_input(row, artifact, archive, target_name, target, temporary / str(index))
            hostline = '.'.join(host.split('.')[:2])
            if hostline not in target['lines'].get('runtime', []):
                raise ValueError('Bundled runtime requires its own target profile: ' + hostline)
            suffix = '-feature' if row.get('track') == 'feature' else ''
            sdkname = 'dotnet-sdk-' + row['line'] + suffix
            templates = 'dotnet-templates-' + row['line'] + suffix
            encountered = set()
            hostpkg = 'dotnet-host-' + hostline
            fxrpkg = 'dotnet-hostfxr-' + hostline
            depspkg = 'dotnet-runtime-deps-' + hostline
            for rel, path in files.items():
                parts = rel.split('/')
                if rel in notices:
                    continue
                component_version = host
                if rel == 'dotnet':
                    name = hostpkg
                elif rel == 'dnx' and row['product'] == 'runtime':
                    # .NET 11 runtime archives also supply this launcher. Keep
                    # its original bytes; the layout helper generates the public entry.
                    name = hostpkg
                elif rel.startswith('host/fxr/'):
                    name = fxrpkg
                elif rel.startswith('shared/Microsoft.NETCore.App/'):
                    component_version = parts[2]
                    runtime_line = '.'.join(component_version.split('.')[:2])
                    if runtime_line not in target['lines'].get('runtime', []):
                        raise ValueError('Bundled runtime requires its own target profile: ' + runtime_line)
                    name = 'dotnet-runtime-' + runtime_line
                elif row['product'] == 'sdk' and row['line'] == '2.0' and parts[0] in ('store', 'additionalDeps'):
                    name = 'dotnet-runtime-store-2.0'
                    component_version = row['version']
                elif rel.startswith('shared/Microsoft.AspNetCore.App/') or (
                        row['line'] in ('2.1', '2.2') and rel.startswith('shared/Microsoft.AspNetCore.All/')):
                    component_version = parts[2]
                    if '.'.join(component_version.split('.')[:2]) not in target['lines'].get('aspnetcore-runtime', []):
                        raise ValueError('Bundled ASP.NET runtime requires a target profile')
                    name = 'aspnetcore-runtime-' + '.'.join(component_version.split('.')[:2])
                elif rel.startswith('packs/'):
                    if len(parts) < 4 or version(parts[2]) is None:
                        raise ValueError('Unknown pack layout: ' + rel)
                    component_version = parts[2]
                    packline = '.'.join(component_version.split('.')[:2])
                    if parts[1] == 'Microsoft.NETCore.App.Ref':
                        name = 'dotnet-targeting-pack-' + packline
                    elif parts[1] == 'Microsoft.AspNetCore.App.Ref':
                        name = 'aspnetcore-targeting-pack-' + packline
                    elif parts[1] == 'NETStandard.Library.Ref':
                        name = 'netstandard-targeting-pack-' + packline
                    elif parts[1].startswith('Microsoft.NETCore.App.Host.'):
                        name = 'dotnet-apphost-pack-' + packline
                    else:
                        raise ValueError('Unreviewed upstream pack: ' + parts[1])
                elif row['product'] == 'sdk' and parts[0] == 'templates':
                    name, component_version = templates, row['version']
                elif row['product'] == 'sdk' and parts[0] in ('sdk', 'sdk-manifests', 'metadata', 'dnx', 'sdk-packs'):
                    name, component_version = sdkname, row['version']
                    if parts[0] == 'sdk' and (len(parts) < 3 or parts[1] != row['version']):
                        raise ValueError('Unexpected SDK directory: ' + rel)
                else:
                    raise ValueError('Unclassified upstream payload: ' + rel)
                item = spec(name, component_version, row, host, artifact)
                old = item['files'].get(rel)
                if rel == 'dotnet' and old and version(host) < version(item['file_versions'][rel]):
                    continue
                if old and digest(old) != digest(path):
                    if not rel.startswith('packs/') and not (rel == 'dotnet' and host != item['file_versions'][rel]):
                        raise ValueError('Conflicting shared runtime/host bytes: ' + rel)
                    overlap.append({'package': name, 'path': rel, 'selected_sdk': row['version'],
                                    'previous_sha512': digest(old), 'selected_sha512': digest(path)})
                item['files'][rel] = path
                item['file_versions'][rel] = host
                item['files'].update(notices)
                encountered.add(name)
            native = spec(depspkg, host, row, host, artifact)
            native['depends'].update(target['depends'])
            for name in encountered:
                item = specs[name]
                if name == hostpkg:
                    item['depends'].add(depspkg)
                elif name == fxrpkg:
                    item['depends'].add(hostpkg)
                elif name.startswith('dotnet-runtime-store-'):
                    item['depends'].add('dotnet-runtime-' + hostline)
                elif name.startswith('dotnet-runtime-'):
                    item['depends'].update((fxrpkg, depspkg))
                elif name.startswith('aspnetcore-runtime-'):
                    item['depends'].add('dotnet-runtime-' + hostline)
            if row['product'] == 'sdk':
                if sdkname not in specs:
                    raise ValueError('SDK archive has no SDK payload')
                sdk_dependencies[sdkname] = encountered - {sdkname, hostpkg, fxrpkg}
                specs[sdkname]['depends'].update(sdk_dependencies[sdkname] | {'ca-certificates'})
        # Every packaged SDK references exactly the components from its archive;
        # dependencies are versioned against the final shared set.
        for item in specs.values():
            for dep in item['depends']:
                if dep.startswith(('dotnet-', 'aspnetcore-', 'netstandard-')) and dep not in specs:
                    raise ValueError('Missing component dependency: ' + dep)
            shared = shared_pool and not item['name'].startswith('dotnet-runtime-deps-')
            item['package_target'] = 'shared' if shared else target_name
            item['version_floor'] = package_version(debian_version(item['version']), revision, item['package_target'])
            if shared_pool and not shared:
                # One shared host/runtime can use the matching deps package in any suite.
                item['version_floor'] = item['version_floor'].removesuffix('+' + target_name)
        staged = []
        # Build templates first because SDK packages pin their complete version.
        for name, item in sorted(specs.items(), key=lambda pair: (
                not pair[0].startswith('dotnet-templates-'), pair[0])):
            package_target = item['package_target']
            shared = package_target == 'shared'
            deb_version = package_version(debian_version(item['version']), revision, package_target)
            root = temporary / ('package-' + name)
            control = root / 'DEBIAN'
            control.mkdir(parents=True)
            payload = root / 'usr/lib/dotnet/.packages' / name
            if item['files']:
                payload.mkdir(parents=True)
                for rel, path in item['files'].items():
                    destination = payload / rel
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    # Preserve symlinks as links; refuse cross-component links below.
                    if path.is_symlink():
                        destination.symlink_to(os.readlink(path))
                    else:
                        shutil.copy2(path, destination)
                for path in payload.rglob('*'):
                    if path.is_symlink() and (not path.exists() or not path.resolve().is_relative_to(payload.resolve())):
                        raise ValueError('Cross-component payload symlink requires review: ' + str(path))
                write_json(payload / '.manifest.json', {'package': name,
                    'line': name.removesuffix('-feature').rsplit('-', 1)[-1],
                    'version': item['version'], 'host_version': item['host'],
                    'architecture': architecture, 'files': sorted(item['files']), 'component': True})
                for script, action, cases in [('postinst', 'register', 'configure|abort-remove|abort-deconfigure'),
                                               ('postrm', 'unregister', 'remove|purge|disappear')]:
                    (control / script).write_text('#!/bin/sh\nset -eu\ncase "$1" in ' + cases +
                        ') if [ -x /usr/lib/dotnet-integration/layout ]; then /usr/lib/dotnet-integration/layout ' +
                        action + ' ' + name + '; fi ;; esac\n')
                    (control / script).chmod(0o755)
            documentation = root / 'usr/share/doc' / name
            documentation.mkdir(parents=True)
            provenance = {'sources': item['sources'], 'component': name,
                          'overlap_choices': [o for o in overlap if o['package'] == name]}
            if not shared:
                provenance.update(target=target_name, profile=target)
            write_json(documentation / 'provenance.json', provenance)
            for rel, path in item['files'].items():
                if '/' not in rel and ('license' in rel.lower() or 'thirdpartynotice' in rel.lower()):
                    shutil.copyfile(path, documentation / rel)
            integration = package_version('1', '1', target_name)
            if shared:
                integration = integration.removesuffix('+' + target_name)
            deps = [f'dotnet-integration (>= {integration})']
            for dep in sorted(item['depends']):
                if name in sdk_dependencies and dep.startswith('dotnet-templates-'):
                    deps.append(f"{dep} (= {specs[dep]['deb_version']})")
                elif dep in specs:
                    deps.append(f"{dep} (>= {specs[dep]['version_floor']})")
                else:
                    deps.append(dep)
            fields = {'Package': name, 'Version': deb_version, 'Architecture': architecture,
                'Section': 'devel', 'Priority': 'optional', 'Maintainer': field(maintainer),
                'Installed-Size': str((sum(p.stat().st_size for p in root.rglob('*') if p.is_file()) + 1023) // 1024),
                'Depends': ', '.join(deps), 'X-Dotnet-Vault-Target': package_target,
                'X-Dotnet-Vault-Status': 'candidate', 'X-Dotnet-Vault-Layout': 'shared-v1',
                'X-Dotnet-Vault-Admission': 'official-upstream', 'X-Dotnet-Vault-Component': 'split-v1',
                'X-Dotnet-Vault-Lifecycle': item['row']['lifecycle'],
                'Description': 'Microsoft upstream .NET ' + name + ' ' + item['version']}
            control_file = control / 'control'
            control_file.write_text(''.join(k + ': ' + field(v) + '\n' for k, v in fields.items()))
            if shared:
                deb_version += '.' + shared_variant(root)
                fields['Version'] = deb_version
                control_file.write_text(''.join(k + ': ' + field(v) + '\n' for k, v in fields.items()))
            item['deb_version'] = deb_version
            destination = output / f'{name}_{deb_version}_{architecture}.deb'
            if destination.exists():
                raise ValueError('Refusing to overwrite an existing package: ' + str(destination))
            built = temporary / destination.name
            # dpkg caps tar member times and stamps the archive from this value.
            env = dict(os.environ, SOURCE_DATE_EPOCH='0') if shared else None
            subprocess.run(['dpkg-deb', '--root-owner-group', '-Zgzip', '-z1', '--build', str(root), str(built)],
                           check=True, stdout=subprocess.PIPE, env=env)
            staged.append((built, destination))
            shutil.rmtree(root)
        for built, destination in staged:
            os.link(built, destination)  # create-only; never overwrite an identity
    return [destination for _, destination in sorted(staged)]

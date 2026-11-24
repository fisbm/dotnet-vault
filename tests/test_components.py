import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from vault.catalog import build_catalog, digest, select, write_json
from vault.components import build_components
from vault.packaging import build_integration, build_metapackage
from vault.repository import build_repository, build_suite_repository, control_fields

HELPER = Path(__file__).resolve().parents[1] / 'vault/data/layout.py'


class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.target = {'rids': ['linux-x64'], 'lines': {'sdk': ['10.0'], 'runtime': ['10.0'], 'aspnetcore-runtime': ['10.0']},
                       'depends': ['libc6', 'libicu76'], 'status': 'candidate'}

    def archive(self, sdk, track='baseline', runtime=b'runtime', runtime_only=False, extra_files=None):
        files = {'dotnet': b'#!/bin/sh\necho host\n', 'LICENSE.txt': b'fixture',
                 'host/fxr/10.0.14/libhostfxr.so': b'fxr',
                 'shared/Microsoft.NETCore.App/10.0.14/coreclr': runtime,
                 'shared/Microsoft.AspNetCore.App/10.0.14/asp.dll': b'asp',
                 'packs/Microsoft.NETCore.App.Ref/10.0.14/ref/core.dll': b'ref',
                 'packs/Microsoft.AspNetCore.App.Ref/10.0.14/ref/asp.dll': b'aspref',
                 'packs/Microsoft.NETCore.App.Host.linux-x64/10.0.14/apphost': b'apphost',
                 f'sdk/{sdk}/MSBuild.dll': sdk.encode(),
                 f'sdk-manifests/{sdk.rsplit(".", 1)[0]}.{int(sdk.split(".")[2]) // 100 * 100}/manifest': sdk.encode(),
                 'templates/10.0.14/common.nupkg': sdk.encode(), 'dnx': b'upstream script'}
        line = '.'.join(sdk.split('.')[:2])
        files = {k.replace('10.0.14', line + '.14'): v for k, v in files.items()}
        files['packs/NETStandard.Library.Ref/2.1.0/ref/netstandard.dll'] = b'netstandard'
        files.update(extra_files or {})
        if runtime_only:
            files = {k: v for k, v in files.items() if k in ('dotnet', 'dnx', 'LICENSE.txt')
                     or k.startswith(('host/', 'shared/Microsoft.NETCore.App/'))}
        archive = self.root / (sdk + '.tar.gz')
        with tarfile.open(archive, 'w:gz') as tar:
            for name, data in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755 if name == 'dotnet' else 0o644
                tar.addfile(info, io.BytesIO(data))
        row = {'product': 'sdk', 'line': line, 'version': sdk, 'track': track,
               'lifecycle': 'active', 'admission': 'official-upstream'}
        if runtime_only:
            row.update(product='runtime', version=line + '.14')
            row.pop('track')
        artifact = {'rid': 'linux-x64', 'architecture': 'amd64', 'sha512': digest(archive),
                    'url': 'https://example.invalid/' + archive.name}
        return row, artifact, archive

    def build(self, inputs):
        return build_components(inputs, 'debian13', self.target, self.root / 'debs', 'Test <test@example.invalid>')

    def fields(self, deb):
        return control_fields(subprocess.check_output(['dpkg-deb', '-f', str(deb)], text=True))

    def test_runtime_dnx_preserved_without_sdk_dependency(self):
        runtime = self.archive('10.0.114', runtime_only=True)
        debs = self.build([runtime])
        root = self.root / 'runtime-installed'
        for deb in debs:
            self.assertNotIn('sdk', self.fields(deb)['Depends'])
            subprocess.run(['dpkg-deb', '-x', str(deb), str(root)], check=True)
        payload = root / 'usr/lib/dotnet/.packages/dotnet-host-10.0'
        self.assertEqual((payload / 'dnx').read_bytes(), b'upstream script')
        for path in (root / 'usr/lib/dotnet/.packages').glob('*/.manifest.json'):
            subprocess.run(['python3', str(HELPER), '--root', str(root), 'register', path.parent.name], check=True)
        self.assertEqual((root / 'usr/bin/dnx').read_text(), '#!/bin/sh\nexec /usr/bin/dotnet dnx "$@"\n')
        self.assertFalse((root / 'usr/lib/dotnet/sdk').exists())

    def test_historical_aspnet_all_is_runtime_payload(self):
        self.target['lines'] = {product: ['2.1'] for product in ('sdk', 'runtime', 'aspnetcore-runtime')}
        rel = 'shared/Microsoft.AspNetCore.All/2.1.14/Legacy.dll'
        inputs = self.archive('2.1.818', extra_files={rel: b'legacy framework'})
        debs = self.build([inputs])
        asp = next(p for p in debs if p.name.startswith('aspnetcore-runtime-'))
        self.assertNotIn('sdk', self.fields(asp)['Depends'])
        root = self.root / 'installed'
        subprocess.run(['dpkg-deb', '-x', str(asp), str(root)], check=True)
        payload = root / 'usr/lib/dotnet/.packages/aspnetcore-runtime-2.1'
        self.assertEqual((payload / rel).read_bytes(), b'legacy framework')
        self.assertTrue((payload / 'shared/Microsoft.AspNetCore.App/2.1.14/asp.dll').exists())

    def test_unreviewed_aspnet_all_line_rejected(self):
        inputs = self.archive('10.0.114', extra_files={
            'shared/Microsoft.AspNetCore.All/10.0.14/Unexpected.dll': b'unknown'})
        with self.assertRaisesRegex(ValueError, 'Unclassified upstream payload'):
            self.build([inputs])

    def test_legacy_runtime_store_survives_sdk_removal(self):
        self.target['lines'] = {p: ['2.0'] for p in ('sdk', 'runtime', 'aspnetcore-runtime')}
        files = {'store/x64/netcoreapp2.0/example/1.0.0/lib/example.dll': b'stored assembly',
                 'additionalDeps/example/shared/Microsoft.NETCore.App/2.0.14/example.deps.json': b'{}'}
        debs = self.build([self.archive('2.0.3', extra_files=files)])
        store = next(p for p in debs if p.name.startswith('dotnet-runtime-store-'))
        fields = self.fields(store)
        self.assertIn('dotnet-integration (>= 1-1+dotnet-vault+', fields['Depends'])
        self.assertIn('dotnet-runtime-2.0 (>= ', fields['Depends'])
        self.assertNotIn('sdk', fields['Depends'])
        root = self.root / 'installed'
        for deb in debs:
            subprocess.run(['dpkg-deb', '-x', str(deb), str(root)], check=True)
        packages = [p.parent.name for p in (root / 'usr/lib/dotnet/.packages').glob('*/.manifest.json')]
        for name in packages:
            subprocess.run(['python3', str(HELPER), '--root', str(root), 'register', name], check=True)
        for rel, content in files.items():
            self.assertEqual((root / 'usr/lib/dotnet' / rel).read_bytes(), content)
            self.assertEqual((root / 'usr/lib/dotnet/.packages/dotnet-sdk-2.0' / rel).read_bytes(), content)
        subprocess.run(['python3', str(HELPER), '--root', str(root), 'unregister', 'dotnet-sdk-2.0'], check=True)
        for rel, content in files.items():
            self.assertEqual((root / 'usr/lib/dotnet' / rel).read_bytes(), content)
        for name in packages:
            if name != 'dotnet-sdk-2.0':
                subprocess.run(['python3', str(HELPER), '--root', str(root), 'unregister', name], check=True)
        self.assertFalse((root / 'usr/lib/dotnet/store').exists())

    def test_runtime_store_is_restricted_to_reviewed_sdk_line(self):
        inputs = self.archive('10.0.114', extra_files={'store/unexpected.dll': b'unknown'})
        with self.assertRaisesRegex(ValueError, 'Unclassified upstream payload'):
            self.build([inputs])

    def test_reviewed_ubuntu_legacy_bundle_preserves_both_runtimes(self):
        files = {'dotnet': b'host', 'LICENSE.txt': b'license',
                 'host/fxr/1.0.1/libhostfxr.so': b'old fxr',
                 'host/fxr/1.1.13/libhostfxr.so': b'new fxr',
                 'shared/Microsoft.NETCore.App/1.0.16/coreclr': b'old runtime',
                 'shared/Microsoft.NETCore.App/1.1.13/coreclr': b'new runtime',
                 'sdk/1.1.14/compiler.dll': b'compiler'}
        archive = self.root / 'legacy.tar.gz'
        with tarfile.open(archive, 'w:gz') as tar:
            for name, data in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755 if name == 'dotnet' else 0o644
                tar.addfile(info, io.BytesIO(data))
        row = {'product': 'sdk', 'line': '1.1', 'version': '1.1.14',
               'track': 'baseline', 'admission': 'official-upstream', 'lifecycle': 'eol'}
        artifact = {'rid': 'ubuntu.16.04-x64', 'architecture': 'amd64',
                    'sha512': digest(archive), 'url': 'https://example.invalid/legacy.tar.gz'}
        self.target['rids'] = ['ubuntu.16.04-x64']
        self.target['lines'] = {'sdk': ['1.1'], 'runtime': ['1.0', '1.1']}
        debs = self.build([(row, artifact, archive)])
        fields = {self.fields(p)['Package']: self.fields(p) for p in debs}
        self.assertIn('dotnet-runtime-1.0', fields)
        self.assertIn('dotnet-hostfxr-1.1', fields['dotnet-runtime-1.0']['Depends'])
        self.assertIn('dotnet-runtime-1.0', fields['dotnet-sdk-1.1']['Depends'])
        root = self.root / 'installed'
        for deb in debs:
            subprocess.run(['dpkg-deb', '-x', str(deb), str(root)], check=True)
        fxr = root / 'usr/lib/dotnet/.packages/dotnet-hostfxr-1.1/host/fxr'
        self.assertEqual((fxr / '1.0.1/libhostfxr.so').read_bytes(), b'old fxr')
        self.assertEqual((fxr / '1.1.13/libhostfxr.so').read_bytes(), b'new fxr')

    def test_split_coexistence_removal_and_runtime_only(self):
        debs = self.build([self.archive('10.0.114'), self.archive('10.0.403', 'feature')])
        fields = {self.fields(p)['Package']: self.fields(p) for p in debs}
        self.assertIn('dotnet-sdk-10.0-feature', fields)
        self.assertIn('dotnet-templates-10.0-feature', fields)
        self.assertEqual(fields['dotnet-runtime-deps-10.0']['Depends'].split(', ')[1:], ['libc6', 'libicu76'])
        for name, data in fields.items():
            self.assertFalse({'Breaks', 'Conflicts', 'Provides'} & data.keys())
            if name.startswith(('dotnet-runtime-', 'dotnet-host', 'aspnetcore-runtime-')):
                self.assertNotIn('sdk', data['Depends'])
                self.assertNotIn('templates', data['Depends'])
        root = self.root / 'installed'
        manifests = {}
        for deb in debs:
            subprocess.run(['dpkg-deb', '-x', str(deb), str(root)], check=True)
        for path in (root / 'usr/lib/dotnet/.packages').glob('*/.manifest.json'):
            manifests[path.parent.name] = json.loads(path.read_text())
        for name in sorted(manifests, reverse=True):
            subprocess.run(['python3', str(HELPER), '--root', str(root), 'register', name], check=True)
        shared = root / 'usr/lib/dotnet'
        self.assertEqual((shared / 'sdk/10.0.403/MSBuild.dll').read_bytes(), b'10.0.403')
        self.assertEqual((shared / 'templates/10.0.14/common.nupkg').read_bytes(), b'10.0.403')
        self.assertTrue((shared / '.hosts/10.0/host/fxr/10.0.14/libhostfxr.so').exists())
        self.assertEqual((root / 'usr/bin/dnx').read_text(), '#!/bin/sh\nexec /usr/bin/dotnet dnx "$@"\n')
        self.assertFalse(list(root.rglob('global.json')))
        self.assertEqual((shared / '.packages/dotnet-sdk-10.0/templates/10.0.14/common.nupkg').read_bytes(), b'10.0.114')
        self.assertEqual((shared / '.packages/dotnet-sdk-10.0-feature/templates/10.0.14/common.nupkg').read_bytes(), b'10.0.403')
        for name in ('dotnet-sdk-10.0-feature', 'dotnet-templates-10.0-feature'):
            subprocess.run(['python3', str(HELPER), '--root', str(root), 'unregister', name], check=True)
            manifests.pop(name)
        self.assertFalse((shared / 'sdk/10.0.403/MSBuild.dll').exists())
        self.assertEqual((shared / 'templates/10.0.14/common.nupkg').read_bytes(), b'10.0.114')
        for name in list(manifests):
            if not name.startswith(('dotnet-host-', 'dotnet-hostfxr-', 'dotnet-runtime-')):
                subprocess.run(['python3', str(HELPER), '--root', str(root), 'unregister', name], check=True)
                manifests.pop(name)
        self.assertTrue((shared / 'shared/Microsoft.NETCore.App/10.0.14/coreclr').exists())
        self.assertFalse((shared / 'sdk').exists())
        for name in manifests:
            subprocess.run(['python3', str(HELPER), '--root', str(root), 'unregister', name], check=True)
        self.assertFalse((root / 'usr/bin/dotnet').exists())

    def test_metadata_and_snapshot_dependency_closure(self):
        debs = self.build([self.archive('10.0.114'), self.archive('10.0.403', 'feature')])
        sdk = next(p for p in debs if p.name.startswith('dotnet-sdk-10.0-feature_'))
        meta = build_metapackage(sdk, None, self.root / 'debs', 'Test <test@example.invalid>', '5')
        data = self.fields(meta)
        self.assertEqual(data['Package'], 'dotnet10-feature')
        self.assertEqual(data['Version'], '10.0.403-5+dotnet-vault+debian13')
        self.assertEqual(data['Depends'], 'dotnet-sdk-10.0-feature (= 10.0.403-1+dotnet-vault+debian13)')
        integration = build_integration('debian13', self.target, ['10.0'], self.root / 'debs', 'Test <test@example.invalid>')
        self.assertEqual(self.fields(integration)['Conflicts'], 'dotnet-common, dotnet-host')
        incomplete = [p for p in debs if not p.name.startswith('dotnet-templates-10.0-feature_')]
        with self.assertRaisesRegex(ValueError, 'Missing component dependency'):
            build_repository(incomplete + [meta, integration], self.root / 'snapshot', 'debian13', 'A' * 40)

    def test_conflicting_runtime_fails_before_any_package_is_exposed(self):
        with self.assertRaisesRegex(ValueError, 'Conflicting shared runtime'):
            self.build([self.archive('10.0.114'), self.archive('10.0.403', 'feature', b'changed')])
        self.assertEqual(list((self.root / 'debs').glob('*.deb')), [])

    def test_no_feature_duplicates_and_refuse_rebuild(self):
        debs = self.build([self.archive('10.0.114')])
        self.assertFalse(any('-feature_' in p.name for p in debs))
        with self.assertRaisesRegex(ValueError, 'overwrite'):
            self.build([self.archive('10.0.114')])

    def test_catalog_tracks_all_entries_and_no_rid_fallback(self):
        metadata = self.root / 'upstream'
        write_json(metadata / 'releases-index.json', {'releases-index': [
            {'channel-version': '10.0', 'support-phase': 'active', 'releases.json': 'https://example.invalid/10.json'}]})
        def sdk(v, files=True):
            return {'version': v, 'files': [{'rid': 'linux-x64', 'name': 'sdk.tar.gz',
                'url': 'https://example.invalid/' + v + '.tar.gz', 'hash': 'a' * 128}] if files else []}
        write_json(metadata / '10.0.json', {'releases': [
            {'release-date': '2026-10-01', 'release-version': '10.0.14',
             'sdk': sdk('10.0.403'), 'sdks': [sdk('10.0.113'), sdk('10.0.114'), sdk('10.0.319')]},
            {'release-date': '2026-10-02', 'release-version': '10.0.15-preview.1', 'sdk': sdk('10.0.404-preview.1', False)},
            {'release-date': '2030-01-01', 'release-version': '10.0.16', 'sdk': sdk('10.0.999')}]})
        data = build_catalog(metadata, '2026-11-06')
        self.assertEqual([(r['track'], r['version']) for r in data['products']],
                         [('baseline', '10.0.114'), ('feature', '10.0.404-preview.1')])
        self.assertEqual(select(data, 'sdk', '10.0', 'linux-x64')[0]['version'], '10.0.114')
        with self.assertRaisesRegex(ValueError, 'found 0'):
            select(data, 'sdk', '10.0', 'linux-x64', track='feature')

    def test_signed_component_snapshot(self):
        debs = self.build([self.archive('10.0.114'), self.archive('10.0.403', 'feature')])
        for sdk in list(debs):
            if sdk.name.startswith('dotnet-sdk-'):
                debs.append(build_metapackage(sdk, None, self.root / 'debs', 'Test <test@example.invalid>'))
        debs.append(build_integration('debian13', self.target, ['10.0'], self.root / 'debs', 'Test <test@example.invalid>'))
        gpg = self.root / 'gnupg'
        gpg.mkdir(mode=0o700)
        with patch.dict(os.environ, {'GNUPGHOME': str(gpg)}):
            try:
                subprocess.run(['gpg', '--batch', '--pinentry-mode', 'loopback', '--passphrase', '',
                    '--quick-generate-key', 'Component Test <test@example.invalid>', 'rsa2048', 'sign', '1d'],
                    check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                keys = subprocess.check_output(['gpg', '--batch', '--with-colons', '--list-secret-keys'], text=True)
                fingerprint = next(line.split(':')[9] for line in keys.splitlines() if line.startswith('fpr:'))
                repo = build_repository(debs, self.root / 'snapshot', 'debian13', fingerprint)
                indexes = (repo / 'dists/debian13/main/binary-amd64/Packages').read_text()
                self.assertIn('Package: dotnet10-feature\n', indexes)
                self.assertIn('Package: dotnet-runtime-deps-10.0\n', indexes)
                self.assertIn('Package: dotnet-integration\n', indexes)
            finally:
                subprocess.run(['gpgconf', '--kill', 'gpg-agent'], check=False)

    def test_multiple_lines_share_one_netstandard_pack(self):
        for lines in self.target['lines'].values():
            lines.append('9.0')
        debs = self.build([self.archive('9.0.123'), self.archive('10.0.114')])
        names = [self.fields(p)['Package'] for p in debs]
        self.assertEqual(names.count('netstandard-targeting-pack-2.1'), 1)
        self.assertIn('dotnet-runtime-9.0', names)
        self.assertIn('dotnet-runtime-10.0', names)
        self.assertIn('dotnet-sdk-9.0', names)
        self.assertIn('dotnet-sdk-10.0', names)

    def test_signed_pool_shares_payloads_and_keeps_suite_dependencies(self):
        inputs = [self.archive('10.0.114'), self.archive('10.0.403', 'feature')]
        maintainer = 'Test <test@example.invalid>'
        suites = {}
        for suite, icu in [('debian13', 'libicu76'), ('ubuntu24.04', 'libicu74')]:
            target = dict(self.target, depends=['libc6', icu])
            output = self.root / suite
            debs = build_components(inputs, suite, target, output, maintainer, shared_pool=True)
            for sdk in list(debs):
                if sdk.name.startswith('dotnet-sdk-'):
                    debs.append(build_metapackage(sdk, None, output, maintainer, target=suite))
            debs.append(build_integration(suite, target, ['10.0'], output, maintainer))
            suites[suite] = debs

        debian_payloads = {p.name: digest(p) for p in suites['debian13'] if '+shared.' in p.name}
        self.assertTrue(debian_payloads)
        self.assertTrue(all('-1+dotnet-vault+shared.' in name for name in debian_payloads))
        self.assertEqual(debian_payloads,
                         {p.name: digest(p) for p in suites['ubuntu24.04'] if '+shared.' in p.name})
        alternate = build_components([self.archive('10.0.114', runtime=b'another artifact')],
                                     'ubuntu24.04', self.target, self.root / 'alternate',
                                     maintainer, shared_pool=True)
        runtime = next(p for p in alternate if p.name.startswith('dotnet-runtime-10.0_'))
        self.assertNotIn(runtime.name, debian_payloads)

        gpg = self.root / 'gnupg'
        gpg.mkdir(mode=0o700)
        with patch.dict(os.environ, {'GNUPGHOME': str(gpg)}):
            try:
                subprocess.run(['gpg', '--batch', '--pinentry-mode', 'loopback', '--passphrase', '',
                    '--quick-generate-key', 'Pool Test <test@example.invalid>', 'rsa2048', 'sign', '1d'],
                    check=True, capture_output=True)
                keys = subprocess.check_output(['gpg', '--batch', '--with-colons', '--list-secret-keys'], text=True)
                fingerprint = next(line.split(':')[9] for line in keys.splitlines() if line.startswith('fpr:'))
                repo = build_suite_repository(suites, self.root / 'snapshot', fingerprint)
                linked = []
                for suite, icu, other_icu in [('debian13', 'libicu76', 'libicu74'),
                                              ('ubuntu24.04', 'libicu74', 'libicu76')]:
                    indexes = (repo / f'dists/{suite}/main/binary-amd64/Packages').read_text()
                    self.assertIn(icu, indexes)
                    self.assertNotIn(other_icu, indexes)
                    linked.append({line for line in indexes.splitlines()
                                   if line.startswith('Filename:') and '+shared.' in line})
                self.assertEqual(linked[0], linked[1])
                self.assertEqual(len(list((repo / 'pool').rglob('*.deb'))),
                                 sum(map(len, suites.values())) - len(debian_payloads))

                mismatch = next(p for p in suites['ubuntu24.04'] if p.name.startswith('dotnet-runtime-deps-'))
                incomplete = dict(suites)
                incomplete['ubuntu24.04'] = [p for p in suites['ubuntu24.04'] if p != mismatch]
                with self.assertRaisesRegex(ValueError, 'Missing component dependency'):
                    build_suite_repository(incomplete, self.root / 'missing-deps', fingerprint)
                with self.assertRaisesRegex(ValueError, 'Suite must match'):
                    build_repository(suites['debian13'] + [mismatch], self.root / 'wrong-suite',
                                     'debian13', fingerprint)
                changed = next(p for p in suites['ubuntu24.04'] if '+shared.' in p.name)
                unpacked = self.root / 'unpacked'
                subprocess.run(['dpkg-deb', '-R', str(changed), str(unpacked)], check=True)
                (unpacked / 'usr/share/extra').write_text('changed package bytes')
                subprocess.run(['dpkg-deb', '--build', str(unpacked), str(changed)], check=True,
                               stdout=subprocess.PIPE)
                with self.assertRaisesRegex(ValueError, 'Conflicting pool package bytes'):
                    build_suite_repository(suites, self.root / 'collision', fingerprint)
                self.assertFalse((self.root / 'collision').exists())
            finally:
                subprocess.run(['gpgconf', '--kill', 'gpg-agent'], check=False)

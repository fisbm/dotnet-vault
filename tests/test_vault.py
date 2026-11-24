import contextlib
import datetime as dt
from email.utils import parsedate_to_datetime
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from vault.apt_publish import plan
from vault.catalog import build_catalog, digest, fetch, select, write_json, linux_artifact
from vault.mirror import preferred_artifact, mirror
from vault.packaging import build_deb, build_integration, build_metapackage, package_version
from vault.repository import build_repository, control_fields
from vault.policy import admitted, ADMISSION
from vault.catalog import version, debian_version


class CatalogTests(unittest.TestCase):
    def test_product_versions_are_independent_and_missing_rids_do_not_fall_back(self):
        artifact = {"rid": "linux-x64", "name": "sdk.tar.gz", "url": "https://example.org/sdk.tar.gz", "hash": "a" * 128}
        def release(date, runtime, sdk, files):
            return {"release-date": date, "release-version": runtime, "runtime": None,
                    "sdk": {"version": sdk, "files": files}, "aspnetcore-runtime": None}
        with tempfile.TemporaryDirectory() as temporary:
            p = Path(temporary)
            write_json(p / "releases-index.json", {"releases-index": [
                {"channel-version": "2.0", "releases.json": "https://example.org/2.0.json", "support-phase": "eol", "eol-date": "2018-10-01"}]})
            write_json(p / "2.0.json", {"releases": [
                release("2018-01-01", "2.0.1", "2.0.3", [artifact]),
                release("2018-02-01", "2.0.2", "2.1.100", [artifact]),
                release("2018-03-01", "2.0.3", "2.1.101", []),
                release("2018-04-01", "2.0.4-preview.1", "2.1.100-preview.1", [artifact]),
                release("2030-01-01", "2.0.9", "2.1.998", [artifact]),
            ]})
            result = build_catalog(p, "2026-11-03")
            rows = {r['line']: r for r in result['products']}
            self.assertEqual(rows['2.0']['version'], '2.0.3')
            self.assertEqual(rows['2.1']['version'], '2.1.101')
            self.assertEqual(rows['2.1']['artifacts'], [])

    def test_supported_unknown_and_preview_lines_are_admitted(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            channels = []
            for number, phase in [('6', 'eol'), ('8', 'maintenance'), ('10', 'active'), ('11', 'go-live'), ('12', 'unknown')]:
                line = number + '.0'
                channels.append({'channel-version': line, 'support-phase': phase,
                                 'releases.json': 'https://example.org/' + line + '.json'})
                versions = [line + '.0-preview.2', line + '.0-preview.10', line + '.0-rc.1'] if number in ('11', '12') else [line + '.1']
                write_json(root / (line + '.json'), {'releases': [
                    {'release-date': '2026-01-01', 'release-version': v,
                     'runtime': {'version': v, 'files': []}} for v in versions]})
            write_json(root / 'releases-index.json', {'releases-index': channels})
            result = build_catalog(root, '2026-11-04')
            rows = {r['line']: r for r in result['products']}
            self.assertEqual(set(rows), {'6.0', '8.0', '10.0', '11.0', '12.0'})
            self.assertEqual(rows['11.0']['version'], '11.0.0-rc.1')
            self.assertEqual(rows['11.0']['lifecycle'], 'go-live')
            self.assertEqual(rows['12.0']['lifecycle'], 'unknown')
            self.assertTrue(all(r['admission'] == ADMISSION for r in rows.values()))
            self.assertEqual(result['excluded_products'], [])

    def test_prerelease_order_and_debian_upgrade_order(self):
        releases = ['11.0.0-preview.2', '11.0.0-preview.10', '11.0.0-rc.1', '11.0.0-rc.2', '11.0.0', '11.0.1']
        self.assertEqual(sorted(reversed(releases), key=version), releases)
        for a, b in zip(releases, releases[1:]):
            self.assertEqual(subprocess.run(['dpkg', '--compare-versions', debian_version(a), 'lt', debian_version(b)]).returncode, 0)
        self.assertFalse(admitted('eol', '1.0'))  # stale private-layout catalogs need regeneration
        self.assertTrue(admitted('active', '10.0', ADMISSION))

    def test_reject_corrupt_cache_and_missing_checksums(self):
        with tempfile.TemporaryDirectory() as temporary:
            artifact = {'sha512': 'a' * 128, 'url': 'https://example.org/file'}
            Path(temporary, artifact['sha512'] + '.tar.gz').write_bytes(b'corrupt')
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                fetch(artifact, temporary)
            with self.assertRaisesRegex(ValueError, 'quarantined'):
                fetch({'sha512': None}, temporary)

    def test_exclude_non_glibc_and_auxiliary_packs(self):
        for rid, name in [('linux-musl-x64', 'runtime.tar.gz'), ('linux-bionic-x64', 'runtime.tar.gz'),
                          ('linux-x64', 'dotnet-apphost-pack-linux-x64.tar.gz')]:
            self.assertFalse(linux_artifact({'rid': rid, 'name': name, 'url': 'https://example.org/' + name}))
        self.assertTrue(linux_artifact({'rid': 'debian-x64', 'name': 'sdk.tar.gz', 'url': 'https://example.org/sdk.tar.gz'}))

    def test_mirror_prefers_debian_and_records_failure_without_losing_success(self):
        def artifact(rid, sha):
            return {'architecture': 'amd64', 'rid': rid, 'name': 'sdk.tar.gz',
                    'url': 'https://example.org/sdk.tar.gz', 'sha512': sha}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload = b'preserved archive'
            sha = hashlib.sha512(payload).hexdigest()
            (root / (sha + '.tar.gz')).write_bytes(payload)
            good = {'product': 'sdk', 'line': '1.1', 'version': '1.1.14', 'lifecycle': 'eol', 'admission': ADMISSION, 'admission': ADMISSION, 'artifacts': [
                artifact('ubuntu.18.04-x64', sha), artifact('debian.9-x64', sha)]}
            bad = {'product': 'sdk', 'line': '1.0', 'version': '1.0.4', 'lifecycle': 'eol', 'admission': ADMISSION, 'artifacts': [artifact('debian-x64', None)]}
            self.assertEqual(preferred_artifact(good, 'amd64')['rid'], 'debian.9-x64')
            receipt = root / 'receipt.json'
            with contextlib.redirect_stdout(io.StringIO()):
                success = mirror({'as_of': '2026-11-03', 'products': [bad, good]}, ['sdk'], 'amd64', root, receipt)
            self.assertFalse(success)
            records = json.loads(receipt.read_text())['records']
            self.assertEqual([r['status'] for r in records], ['unresolved', 'verified'])
            self.assertEqual(records[1]['bytes'], len(payload))

    def test_ambiguous_variants_require_name(self):
        catalog = {'products': [{'product': 'runtime', 'line': '10.0', 'lifecycle': 'eol', 'admission': ADMISSION, 'artifacts': [
            {'rid': 'linux-x64', 'name': 'one'}, {'rid': 'linux-x64', 'name': 'two'}]}]}
        with self.assertRaisesRegex(ValueError, 'found 2'):
            select(catalog, 'runtime', '10.0', 'linux-x64')
        self.assertEqual(select(catalog, 'runtime', '10.0', 'linux-x64', 'two')[1]['name'], 'two')


@unittest.skipUnless(shutil.which('dpkg-deb'), 'dpkg-deb required')
class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.archive = self.root / 'archive.tar.gz'
        self.row = {'product': 'sdk', 'line': '1.1', 'version': '1.1.14', 'lifecycle': 'eol', 'admission': ADMISSION}
        self.target = {'rids': ['debian.9-x64'], 'lines': {'sdk': ['1.1']},
                       'depends': ['libc6'], 'status': 'candidate'}
        self.artifact = {'architecture': 'amd64', 'rid': 'debian.9-x64',
                         'url': 'https://example.org/archive.tar.gz'}
        self.make_tar({'dotnet': b'#!/bin/sh\necho test-host\n', 'LICENSE.txt': b'Test fixture license\n', 'host/fxr/1.1.13/libhostfxr.so': b'fixture'})

    def make_tar(self, files):
        with tarfile.open(self.archive, 'w:gz') as archive:
            for name, data in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755 if name == 'dotnet' else 0o644
                archive.addfile(info, io.BytesIO(data))
        self.artifact['sha512'] = digest(self.archive)

    def build(self):
        return build_deb(self.row, self.artifact, self.archive, 'debian9', self.target,
                         self.root / 'debs', 'Vault Test <test@example.invalid>')

    def test_package_prefix_dependencies_and_retained_notices(self):
        package = self.build()
        fields = control_fields(subprocess.check_output(['dpkg-deb', '--field', str(package)], text=True))
        self.assertEqual(fields['Depends'], 'dotnet-integration (>= 1), libc6')
        self.assertEqual(fields['X-Dotnet-Vault-Status'], 'candidate')
        self.assertEqual(fields['X-Dotnet-Vault-Lifecycle'], 'eol')
        self.assertFalse({'Provides', 'Replaces', 'Conflicts'} & fields.keys())
        unpacked = self.root / 'unpacked'
        subprocess.run(['dpkg-deb', '--extract', str(package), str(unpacked)], check=True)
        self.assertTrue((unpacked / 'usr/lib/dotnet/.packages/dotnet-sdk-1.1/LICENSE.txt').exists())
        self.assertEqual(fields['Package'], 'dotnet-sdk-1.1')
        manifest = json.loads((unpacked / 'usr/lib/dotnet/.packages/dotnet-sdk-1.1/.manifest.json').read_text())
        self.assertEqual(manifest['host_version'], '1.1.13')
        self.assertFalse((unpacked / 'usr/bin/dotnet').exists())
        with self.assertRaisesRegex(ValueError, 'overwrite'):
            self.build()

    def test_supported_and_preview_package_preserve_lifecycle(self):
        self.row.update(line='11.0', version='11.0.100-rc.3.26522.148', lifecycle='go-live')
        self.target['lines']['sdk'] = ['11.0']
        package = self.build()
        fields = control_fields(subprocess.check_output(['dpkg-deb', '--field', str(package)], text=True))
        self.assertEqual(fields['X-Dotnet-Vault-Lifecycle'], 'go-live')
        self.assertEqual(fields['X-Dotnet-Vault-Admission'], ADMISSION)
        self.assertEqual(fields['Version'], '11.0.100~rc.3.26522.148-4+dotnet-vault+debian9')

    def build_pair(self):
        sdk = self.build()
        row = dict(self.row, product='runtime')
        target = dict(self.target, lines={**self.target['lines'], 'runtime': [row['line']]})
        runtime = build_deb(row, self.artifact, self.archive, 'debian9', target,
                            self.root / 'debs', 'Test <test@example.invalid>')
        return sdk, runtime

    def test_metapackage_dependencies_names_and_no_payload(self):
        for line in ('1.1', '10.0', '11.0'):
            self.row.update(line=line, version=line + '.100' + ('-rc.3' if line == '11.0' else ''))
            self.target['lines']['sdk'] = [line]
            sdk, runtime = self.build_pair()
            meta = build_metapackage(sdk, runtime, self.root / 'debs', 'Test <test@example.invalid>')
            fields = control_fields(subprocess.check_output(['dpkg-deb', '-f', str(meta)], text=True))
            self.assertEqual(fields['Package'], 'dotnet' + (line[:-2] if line.endswith('.0') else line))
            expected = package_version(debian_version(self.row['version']), '4', 'debian9')
            self.assertEqual(fields['Depends'], f'dotnet-sdk-{line} (= {expected}), dotnet-runtime-{line} (= {expected})')
            self.assertEqual(fields['Architecture'], 'amd64')
            unpacked = self.root / ('meta-' + line)
            subprocess.run(['dpkg-deb', '-x', str(meta), str(unpacked)], check=True)
            self.assertEqual(list(unpacked.rglob('*')), [])
            with self.assertRaisesRegex(ValueError, 'overwrite'):
                build_metapackage(sdk, runtime, self.root / 'debs', 'Test <test@example.invalid>')
        old = '10.0.14-3+ubuntu26.04'
        new = package_version('10.0.14', '4', 'ubuntu26.04')
        self.assertEqual(subprocess.run(['dpkg', '--compare-versions', new, 'gt', old]).returncode, 0)

    def test_metapackage_rejects_mixed_inputs(self):
        sdk, runtime = self.build_pair()
        with self.assertRaisesRegex(ValueError, 'same release line'):
            build_metapackage(runtime, sdk, self.root / 'debs', 'Test <test@example.invalid>')
        self.artifact['architecture'] = 'arm64'
        arm_sdk = self.build()
        with self.assertRaisesRegex(ValueError, 'same distro target and architecture'):
            build_metapackage(arm_sdk, runtime, self.root / 'debs', 'Test <test@example.invalid>')

    def test_reject_hash_mismatch_and_wrong_target(self):
        self.archive.write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError, 'SHA-512'):
            self.build()
        self.artifact['rid'] = 'linux-x64'
        with self.assertRaisesRegex(ValueError, 'not allowed'):
            self.build()

    def test_known_arm32_time_abi_incompatibility_is_rejected(self):
        self.row.update(line='8.0', version='8.0.427')
        self.target['lines']['sdk'] = ['8.0']
        self.target['rids'] = ['linux-arm']
        self.target['excluded_lines_by_rid'] = {'linux-arm': ['8.0']}
        self.artifact.update(rid='linux-arm', architecture='armhf')
        with self.assertRaisesRegex(ValueError, 'ABI incompatibility'):
            self.build()

    def test_reject_traversal_and_missing_notices(self):
        self.make_tar({'../../escape': b'bad'})
        with self.assertRaises(tarfile.FilterError):
            self.build()
        self.assertFalse((self.root / 'escape').exists())
        self.make_tar({'dotnet': b'#!/bin/sh\n'})
        with self.assertRaisesRegex(ValueError, 'license'):
            self.build()

    @unittest.skipUnless(shutil.which('gpg') and shutil.which('gpgv') and shutil.which('apt-get'), 'GPG and APT required')
    def test_signed_repository_is_consumed_by_isolated_apt(self):
        package, runtime = self.build_pair()
        meta = build_metapackage(package, runtime, self.root / 'debs', 'Test <test@example.invalid>')
        integration = build_integration('debian9', self.target, ['1.1','8.0'], self.root / 'debs', 'Test <test@example.invalid>')
        self.assertEqual(subprocess.check_output(['dpkg-deb', '-f', str(integration), 'Depends'],
                                                 text=True).strip(), 'python3 (>= 3.5), jq')
        gnupg = self.root / 'gnupg'
        gnupg.mkdir(mode=0o700)
        with patch.dict(os.environ, {'GNUPGHOME': str(gnupg)}):
            try:
                subprocess.run(['gpg', '--batch', '--pinentry-mode', 'loopback', '--passphrase', '',
                                '--quick-generate-key', 'Vault Test <test@example.invalid>', 'rsa2048', 'sign', '1d'],
                               check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                output = subprocess.check_output(['gpg', '--batch', '--with-colons', '--list-secret-keys'], text=True)
                fingerprint = next(line.split(':')[9] for line in output.splitlines() if line.startswith('fpr:'))
                with self.assertRaisesRegex(ValueError, 'Suite must match'):
                    build_repository([package, integration], self.root / 'mismatched', 'debian13', fingerprint)
                self.row['version'] = '1.1.13'
                retained = self.build()
                self.row.update(line='8.0', version='8.0.33', lifecycle='maintenance',
                                admission=ADMISSION, eol_date='2026-11-10')
                self.target['lines']['sdk'] = ['8.0']
                early_package = self.build()
                self.artifact['architecture'] = 'arm64'
                arm_package = self.build()
                self.artifact['architecture'] = 'amd64'
                with self.assertRaisesRegex(ValueError, 'exact SDK/runtime dependencies'):
                    build_repository([package, meta, integration], self.root / 'missing-runtime', 'debian9', fingerprint)
                repo = build_repository([retained, package, runtime, meta, early_package, arm_package, integration], self.root / 'repo', 'debian9', fingerprint)
                (repo / 'unlisted.asc').write_text('Unreferenced export fixture\n')
                objects, _ = plan(repo, fingerprint)
                self.assertEqual(objects['dists/debian9/InRelease'].phase, 3)
                self.assertNotIn('unlisted.asc', objects)
                without_retained = build_repository([package, runtime, meta, early_package, arm_package, integration],
                                                    self.root / 'pruned', 'debian9', fingerprint)
                with self.assertRaisesRegex(ValueError, 'Previously published package bytes'):
                    plan(without_retained, fingerprint, repo)
                release = (repo / 'dists/debian9/Release').read_text()
                self.assertIn('Suite: dotnet-vault\nCodename: debian9\n', release)
                self.assertIn('Acquire-By-Hash: yes\n', release)
                dates = control_fields(release)
                self.assertEqual(parsedate_to_datetime(dates['Valid-Until']) -
                                 parsedate_to_datetime(dates['Date']), dt.timedelta(days=1825))
                for arch in ('amd64', 'arm64'):
                    index = repo / f'dists/debian9/main/binary-{arch}/Packages'
                    self.assertIn('Package: dotnet-integration\n', index.read_text())
                    self.assertIn(f'Architecture: {arch}\n', index.read_text())
                    for path in (index, index.with_suffix('.gz')):
                        for algorithm in ('sha256', 'sha512'):
                            by_hash = path.parent / 'by-hash' / algorithm.upper() / digest(path, algorithm)
                            self.assertEqual(path.read_bytes(), by_hash.read_bytes())
                keyring = repo / 'dotnet-vault-archive-keyring.gpg'
                armored_keyring = repo / 'dotnet-vault-archive-keyring.asc'
                self.assertEqual(subprocess.check_output([
                    'gpg', '--batch', '--dearmor', '--output', '-', str(armored_keyring)
                ]), keyring.read_bytes())
                source = self.root / 'vault.list'
                source.write_text(f'deb [arch=amd64 signed-by={keyring}] file:{repo} debian9 main\n')
                apt_root = self.root / 'apt'
                for directory in ['lists/partial', 'cache/archives/partial', 'sourceparts', 'trustedparts', 'preferenceparts']:
                    (apt_root / directory).mkdir(parents=True)
                (apt_root / 'status').touch()
                options = [
                    '-o', f'Dir::Etc::sourcelist={source}', '-o', f'Dir::Etc::sourceparts={apt_root / "sourceparts"}',
                    '-o', f'Dir::Etc::trustedparts={apt_root / "trustedparts"}', '-o', f'Dir::Etc::trusted={apt_root / "absent"}',
                    '-o', f'Dir::Etc::preferences={apt_root / "absent-preferences"}',
                    '-o', f'Dir::Etc::preferencesparts={apt_root / "preferenceparts"}',
                    '-o', f'Dir::State::lists={apt_root / "lists"}', '-o', f'Dir::State::status={apt_root / "status"}',
                    '-o', f'Dir::Cache={apt_root / "cache"}', '-o', 'APT::Architecture=amd64',
                    '-o', 'APT::Sandbox::User=' + str(os.getuid()), '-o', 'Debug::NoLocking=true',
                    '-o', 'APT::Get::List-Cleanup=false', '-o', 'APT::Update::Error-Mode=any',
                ]
                # Disable host update hooks as well as host source/key lists.
                apt_config = apt_root / 'apt.conf'
                apt_config.write_text('Dir::Etc::parts "-";\nDir::Etc::main "-";\n')
                env = dict(os.environ, APT_CONFIG=str(apt_config))
                result = subprocess.run(['apt-get', *options, 'update'], env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                listing = subprocess.check_output(['apt', *options, 'list', 'dotnet1.1'], env=env, text=True, stderr=subprocess.PIPE)
                self.assertIn('dotnet1.1/dotnet-vault ', listing)
                self.assertIn('+dotnet-vault+debian9 amd64', listing)
                older = subprocess.check_output(['apt-cache', *options, 'madison', 'dotnet-sdk-1.1'], env=env, text=True)
                self.assertIn('1.1.13-4+dotnet-vault+debian9', older)
                self.assertIn('1.1.14-4+dotnet-vault+debian9', older)
                self.assertTrue(any(p.name.endswith('_Packages') or '_Packages.' in p.name for p in (apt_root / 'lists').iterdir()))
                # Also consume the armored public key through modern deb822 configuration.
                modern_source = self.root / 'vault.sources'
                modern_source.write_text(
                    f'Types: deb\nURIs: file:{repo}\nSuites: debian9\n'
                    f'Components: main\nArchitectures: amd64\nSigned-By: {armored_keyring}\n'
                )
                modern = subprocess.run([
                    'apt-get', *options, '-o', f'Dir::Etc::sourcelist={modern_source}', 'update'
                ], env=env, text=True, capture_output=True)
                self.assertEqual(modern.returncode, 0, modern.stdout + modern.stderr)
                # A higher distro rebuild must lose to the opt-in origin pin.
                self.row.update(line='1.1', version='1.1.999')
                self.target['lines']['sdk'] = ['1.1']
                distro_package = self.build()
                distro = build_repository([distro_package, integration], self.root / 'distro', 'debian9', fingerprint)
                distro_release = distro / 'dists/debian9/Release'
                distro_release.write_text(distro_release.read_text().replace('Origin: Dotnet Vault', 'Origin: Ubuntu'))
                subprocess.run(['gpg', '--batch', '--yes', '--local-user', fingerprint,
                                '--output', str(distro_release.parent / 'InRelease'), '--clearsign', str(distro_release)],
                               check=True, capture_output=True)
                subprocess.run(['gpg', '--batch', '--yes', '--local-user', fingerprint, '--armor',
                                '--output', str(distro_release.parent / 'Release.gpg'), '--detach-sign', str(distro_release)],
                               check=True, capture_output=True)
                with source.open('a') as stream:
                    stream.write(f'deb [arch=amd64 signed-by={keyring}] file:{distro} debian9 main\n')
                subprocess.run(['apt-get', *options, 'update'], env=env, check=True, capture_output=True)
                baseline = subprocess.check_output(['apt-cache', *options, 'policy', 'dotnet-sdk-1.1'], env=env, text=True)
                self.assertIn('Candidate: 1.1.999-4+dotnet-vault+debian9', baseline)
                prefs = Path(__file__).resolve().parents[1] / 'config/apt/prefer-dotnet-vault.pref'
                pinned = subprocess.check_output(['apt-cache', *options, '-o', f'Dir::Etc::preferences={prefs}',
                                                  'policy', 'dotnet-sdk-1.1'], env=env, text=True)
                self.assertIn('Candidate: 1.1.14-4+dotnet-vault+debian9', pinned)
                self.assertIn('1001', pinned)
                # APT must reject a modified signed release; no trusted=yes bypass.
                release = repo / 'dists/debian9/InRelease'
                release.write_bytes(release.read_bytes().replace(b'Origin: Dotnet Vault', b'Origin: Evil Archive'))
                failed = subprocess.run(['apt-get', *options, 'update'], env=env, text=True, capture_output=True)
                self.assertNotEqual(failed.returncode, 0, failed.stdout + failed.stderr)
                with self.assertRaisesRegex(ValueError, 'Suite must match'):
                    build_repository([package], self.root / 'bad', 'stable', fingerprint)
            finally:
                subprocess.run(['gpgconf', '--kill', 'gpg-agent'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == '__main__':
    unittest.main()

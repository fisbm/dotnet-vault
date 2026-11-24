"""Exercise ownership, version arbitration and recovery without host mutations."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HELPER = Path(__file__).resolve().parents[1] / 'vault/data/layout.py'


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def package(self, product, line, version, host=None, extra=None):
        name = 'dotnet-' + product + '-' + line
        payload = self.root / 'usr/lib/dotnet/.packages' / name
        payload.mkdir(parents=True, exist_ok=True)
        host = host or version
        files = {'dotnet': (host + '\n').encode(), 'LICENSE.txt': b'license',
                 'host/fxr/' + host + '/libhostfxr.so': host.encode(),
                 'shared/Microsoft.NETCore.App/' + host + '/coreclr': b'runtime'}
        files.update(extra or {})
        for path, data in files.items():
            p = payload / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        manifest = {'package': name, 'line': line, 'version': version, 'host_version': host,
                    'architecture': 'amd64', 'files': sorted(files)}
        (payload / '.manifest.json').write_text(json.dumps(manifest))
        return name

    def run_helper(self, action, package=None, success=True):
        result = subprocess.run([sys.executable, str(HELPER), '--root', str(self.root), action] + ([package] if package else []),
                                text=True, capture_output=True)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
        return result

    def read(self, rel):
        return (self.root / rel).read_text()

    def test_shared_payload_removal_fallback_and_last_purge(self):
        sdk = self.package('sdk', '9.0', '9.0.320', '9.0.22', {'sdk/9.0.320/tool': b'sdk'})
        runtime = self.package('runtime', '9.0', '9.0.22')
        older = self.package('runtime', '8.0', '8.0.33')
        preview = self.package('sdk', '11.0', '11.0.100-rc.3', '11.0.0-rc.3')
        for name in [preview, sdk, older, runtime]:
            self.run_helper('register', name)
        self.assertEqual(self.read('usr/lib/dotnet/dotnet'), '11.0.0-rc.3\n')
        self.assertEqual(self.read('etc/dotnet/install_location'), '/usr/lib/dotnet\n')
        self.assertTrue((self.root / 'usr/lib/dotnet/.hosts/9.0/sdk/9.0.320/tool').is_file())
        self.run_helper('unregister', preview)
        self.assertEqual(self.read('usr/lib/dotnet/dotnet'), '9.0.22\n')
        self.assertFalse((self.root / 'usr/bin/dotnet-vault-11.0').exists())
        self.run_helper('unregister', sdk)
        self.assertEqual(self.read('usr/lib/dotnet/shared/Microsoft.NETCore.App/9.0.22/coreclr'), 'runtime')
        self.assertTrue((self.root / 'usr/bin/dotnet-vault-9.0').exists())
        self.run_helper('unregister', runtime)
        self.assertEqual(self.read('usr/lib/dotnet/dotnet'), '8.0.33\n')
        sentinel = self.root / 'usr/lib/dotnet/user-content'
        sentinel.write_text('retain')
        self.run_helper('unregister', older)
        self.run_helper('unregister', older)  # purge after remove is idempotent
        self.assertFalse((self.root / 'usr/bin/dotnet').is_symlink())
        self.assertFalse((self.root / 'etc/dotnet/install_location').exists())
        self.assertEqual(sentinel.read_text(), 'retain')
        self.run_helper('purge')
        self.assertFalse((self.root / 'var/lib/dotnet-integration').exists())

    def test_upgrade_prerelease_to_final_and_repeat_configure(self):
        name = self.package('runtime', '11.0', '11.0.0-rc.3')
        self.run_helper('register', name)
        self.package('runtime', '11.0', '11.0.0')
        self.run_helper('register', name)
        self.run_helper('register', name)
        self.assertEqual(self.read('usr/lib/dotnet/dotnet'), '11.0.0\n')
        self.assertFalse((self.root / 'usr/lib/dotnet/host/fxr/11.0.0-rc.3/libhostfxr.so').is_symlink())
        self.run_helper('purge', success=False)

    def test_foreign_files_and_parent_symlinks_are_never_overwritten(self):
        name = self.package('runtime', '9.0', '9.0.22')
        foreign = self.root / 'usr/bin/dotnet'
        foreign.parent.mkdir(parents=True)
        foreign.write_text('foreign')
        result = self.run_helper('register', name, success=False)
        self.assertIn('Unmanaged', result.stderr)
        self.assertEqual(foreign.read_text(), 'foreign')
        self.assertFalse((self.root / 'etc/dotnet/install_location').exists())
        foreign.unlink()
        outside = self.root / 'outside'
        outside.mkdir()
        (self.root / 'usr/lib/dotnet/shared').symlink_to(outside, target_is_directory=True)
        self.run_helper('register', name, success=False)
        self.assertEqual(list(outside.iterdir()), [])

    def test_modified_owned_binary_is_preserved(self):
        name = self.package('runtime', '9.0', '9.0.22')
        self.run_helper('register', name)
        host = self.root / 'usr/lib/dotnet/dotnet'
        host.write_text('administrator replacement')
        self.run_helper('unregister', name, success=False)
        self.assertEqual(host.read_text(), 'administrator replacement')

    def test_mixed_architectures_are_rejected(self):
        old = self.package('runtime', '9.0', '9.0.22')
        new = self.package('runtime', '10.0', '10.0.14')
        path = self.root / 'usr/lib/dotnet/.packages' / new / '.manifest.json'
        data = json.loads(path.read_text())
        data['architecture'] = 'arm64'
        path.write_text(json.dumps(data))
        self.run_helper('register', old)
        self.run_helper('register', new, success=False)
        self.assertEqual(self.read('usr/lib/dotnet/dotnet'), '9.0.22\n')

    def test_partial_journal_is_recoverable(self):
        name = self.package('runtime', '9.0', '9.0.22')
        self.run_helper('register', name)
        # Simulate interruption after a managed path was removed but before completion.
        (self.root / 'usr/bin/dotnet').unlink()
        self.run_helper('refresh')
        self.assertTrue((self.root / 'usr/bin/dotnet').is_file())

    def test_refresh_after_bundle_is_unpacked_as_sdk_component(self):
        self.check_unpacked_bundle(refresh=True)

    def test_register_after_another_bundle_is_unpacked_as_sdk_component(self):
        self.check_unpacked_bundle(refresh=False)

    def check_unpacked_bundle(self, refresh):
        sdk = self.package('sdk', '11.0', '11.0.100-rc.3', '11.0.0-rc.3')
        self.run_helper('register', sdk)
        payload = self.root / 'usr/lib/dotnet/.packages' / sdk
        shutil.rmtree(payload)
        tool = payload / 'sdk/11.0.100/tool'
        tool.parent.mkdir(parents=True)
        tool.write_bytes(b'sdk')
        manifest = {'package': sdk, 'line': '11.0', 'version': '11.0.100',
                    'host_version': '11.0.0', 'architecture': 'amd64',
                    'component': 'split-v1', 'files': ['sdk/11.0.100/tool']}
        (payload / '.manifest.json').write_text(json.dumps(manifest))
        host = self.package('host', '11.0', '11.0.0')
        if refresh:
            self.run_helper('refresh')
            state = json.loads(self.read('var/lib/dotnet-integration/state.json'))
            self.assertEqual(state['packages'], {sdk: manifest})
            self.assertFalse((self.root / 'usr/bin/dotnet').is_symlink())
            self.assertFalse((self.root / 'usr/lib/dotnet/host/fxr/11.0.0-rc.3/libhostfxr.so').is_symlink())
        self.run_helper('register', host)
        self.assertEqual(self.read('usr/lib/dotnet/dotnet'), '11.0.0\n')

    def test_refresh_rejects_missing_or_redirected_manifests_without_mutation(self):
        name = self.package('runtime', '9.0', '9.0.22')
        self.run_helper('register', name)
        path = self.root / 'usr/lib/dotnet/.packages' / name / '.manifest.json'
        original = path.read_bytes()
        state = self.read('var/lib/dotnet-integration/state.json')
        path.unlink()
        self.run_helper('refresh', success=False)
        outside = self.root / 'outside.json'
        outside.write_bytes(original)
        path.symlink_to(outside)
        self.run_helper('refresh', success=False)
        self.assertEqual(self.read('var/lib/dotnet-integration/state.json'), state)
        self.assertEqual(self.read('usr/lib/dotnet/dotnet'), '9.0.22\n')

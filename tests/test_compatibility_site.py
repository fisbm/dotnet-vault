import hashlib
import html
import json
from pathlib import Path
import tempfile
import unittest

from vault.compatibility_site import build_site, redact


class CompatibilitySiteTests(unittest.TestCase):
    def make_run(self, root):
        run = root / 'run'
        run.mkdir()
        row = {'id': 'debian13--sdk10', 'system': {'id': 'debian13', 'image': 'debian:13', 'architecture': 'amd64'},
               'packages': {'id': 'sdk10', 'architecture': 'amd64', 'line': '10.0', 'files': ['/private/package.deb']},
               'status': 'failed', 'stages': {'apt': 'pass', 'install': 'failed'}, 'started': '2026-11-10T12:00:00Z',
               'scope': 'console-native-libraries', 'error': 'Failed at /home/operator/private/file',
               'private_field': 'must-not-be-exported'}
        (run / 'plan.json').write_text(json.dumps([row]))
        (run / 'results.json').write_text(json.dumps([row]))
        (run / row['id']).mkdir()
        (run / row['id'] / 'probe.log').write_text('<script>alert(1)</script>\nprivate-bucket-name\nlibicu76 unavailable')
        return run

    def test_links_escape_logs_and_export_only_public_fields(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = self.make_run(root)
            output = root / 'site'
            result = build_site([run], output, private_values=['private-bucket-name'])
            self.assertEqual(result['counts']['failed'], 1)
            public = json.loads((output / 'results.json').read_text())['results'][0]
            detail = (output / public['detail']).read_text()
            self.assertIn('&lt;script&gt;', detail)
            self.assertNotIn('<script>alert', detail)
            self.assertIn('test stopped at install', detail)
            self.assertIn(public['detail'], (output / 'compatibility.html').read_text())
            self.assertIn('href="../compatibility.html"', detail)
            self.assertIn('rel="icon" href="../favicon.ico"', detail)
            self.assertIn('</head>\n<body>\n', detail)
            log = next((output / 'logs').glob('*.txt')).read_text()
            self.assertIn(f'<pre>{html.escape(log)}</pre>', detail)
            for path in output.rglob('*'):
                if path.is_file():
                    content = path.read_bytes()
                    for private in ('must-not-be-exported', 'private-bucket-name', '/home/operator', '/private/package.deb'):
                        self.assertNotIn(private.encode(), content)
            self.assertEqual(len(list((output / 'logs').glob('*.txt'))), 1)
            with self.assertRaises(ValueError):
                build_site([run], output)

    def test_unexecuted_cells_are_linked_and_not_failures(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = self.make_run(root)
            config = root / 'config.json'
            config.write_text(json.dumps({'systems': [{'id': 'ubuntu24', 'image': 'ubuntu:24.04', 'architecture': 'amd64'}],
                                          'package_sets': []}))
            result = build_site([run], root / 'site', config)
            self.assertEqual(result['counts']['not-run'], 1)
            data = json.loads((root / 'site/results.json').read_text())['results']
            untested = next(r for r in data if r['status'] == 'not-run')
            self.assertIn('No test was executed', (root / 'site' / untested['detail']).read_text())

    def test_signed_inventory_distinguishes_absent_sdks_from_untested_sdks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = self.make_run(root)
            rows = json.loads((run / 'results.json').read_text())
            rows[0]['status'] = 'missing-packages'
            (run / 'results.json').write_text(json.dumps(rows))
            config = root / 'config.json'
            config.write_text(json.dumps({
                'systems': [
                    {'id': 'ubuntu22', 'image': 'ubuntu:22.04', 'architecture': 'amd64'},
                    {'id': 'ubuntu24', 'image': 'ubuntu:24.04', 'architecture': 'amd64'},
                ],
                'package_sets': [],
                'site_package_sets': {'sdk10': {'target': 'debian13', 'current': True}},
                'published_sdks': {'debian13': [], 'ubuntu22': ['dotnet-sdk-10.0'], 'ubuntu24': []},
            }))
            output = root / 'site'
            build_site([run], output, config)
            grid = (output / 'compatibility.html').read_text()
            self.assertIn('<strong>1</strong>No published SDK', grid)
            self.assertIn('<strong>1</strong>Not tested', grid)
            self.assertIn('aria-label="No published SDK"', grid.split('data-search="ubuntu24"')[1].split('</tr>')[0])
            self.assertIn('Not tested', grid.split('data-search="ubuntu22"')[1].split('</tr>')[0])
            recorded, = json.loads((output / 'results.json').read_text())['results']
            self.assertIn(recorded['detail'], grid.split('data-search="debian13"')[1].split('</tr>')[0])

    def test_main_grid_excludes_cross_target_failures(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = self.make_run(root)
            rows = json.loads((run / 'results.json').read_text())
            rows[0]['status'] = 'pass'
            other = json.loads(json.dumps(rows[0]))
            other['system']['id'] = 'ubuntu24'
            other['id'] = 'ubuntu24--sdk10'
            other['status'] = 'failed'
            rows.append(other)
            (run / 'results.json').write_text(json.dumps(rows))
            config = root / 'config.json'
            config.write_text(json.dumps({'systems': [], 'package_sets': [],
                'site_package_sets': {'sdk10': {'target': 'debian13', 'current': True}}}))
            build_site([run], root / 'site', config)
            html = (root / 'site/compatibility.html').read_text()
            main, experiments = html.split('<details>', 1)
            self.assertIn('.NET 10.0', main)
            self.assertIn('<strong>1</strong>Passed', main)
            self.assertIn('<strong>0</strong>Failed', main)
            self.assertNotIn('badge failed', main.split('<tbody>', 1)[1])
            self.assertIn('badge failed', experiments)
            self.assertIn('No matching package test supplied', main)

    def test_matrix_case_and_log_urls_survive_package_revisions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = self.make_run(root)
            original, = json.loads((run / 'results.json').read_text())
            config = root / 'config.json'
            rows = []
            urls = []
            for revision in (2, 1):
                package_id = f'debian13-sdk10.0-r{revision}-baseline'
                ident = f'debian13-amd64--{package_id}'
                row = {**original, 'id': ident, 'status': 'pass',
                       'system': {**original['system'], 'id': 'debian13-amd64'},
                       'packages': {**original['packages'], 'id': package_id}}
                row.pop('error')
                rows.append(row)
                (run / ident).mkdir()
                (run / ident / 'probe.log').write_text(f'tested revision {revision}')
                for name in ('plan.json', 'results.json'):
                    (run / name).write_text(json.dumps(rows))
                config.write_text(json.dumps({'systems': [], 'package_sets': [],
                    'site_package_sets': {
                        item['packages']['id']: {'target': 'debian13-amd64',
                                                'current': item['id'] == ident}
                        for item in rows
                    }}))
                output = root / f'site-r{revision}'
                build_site([run], output, config)
                by_case = {item['case']: item['detail']
                           for item in json.loads((output / 'results.json').read_text())['results']}
                self.assertEqual(len(set(by_case.values())), len(rows))
                urls.append(by_case[ident])
                log = output / 'logs' / Path(by_case[ident]).with_suffix('.txt').name
                self.assertEqual(log.read_text(), f'tested revision {revision}')
            token = hashlib.sha256(rows[0]['id'].encode()).hexdigest()[:24]
            self.assertEqual(urls, [f'cases/{token}.html'] * 2)

    def test_targeted_export_omits_only_unexecuted_foreign_pairings(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = self.make_run(root)
            config = root / 'config.json'
            config.write_text(json.dumps({
                'systems': [{'id': 'ubuntu24', 'image': 'ubuntu:24.04', 'architecture': 'amd64'}],
                'package_sets': [],
                'site_package_sets': {'sdk10': {'target': 'debian13', 'current': True}}}))
            build_site([run], root / 'site', config)
            rows = json.loads((root / 'site/results.json').read_text())['results']
            self.assertEqual([r['case'] for r in rows], ['debian13--sdk10'])
            self.assertEqual(len(list((root / 'site/cases').glob('*.html'))), 1)
            self.assertIn('No matching package test supplied', (root / 'site/compatibility.html').read_text())

    def test_architecture_grids_preserve_case_links_without_foreign_cells(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = self.make_run(root)
            rows = json.loads((run / 'results.json').read_text())
            for arch in ('arm64', 'armhf'):
                row = {**rows[0], 'id': f'debian13-{arch}--sdk10-{arch}', 'status': 'pass',
                       'system': {'id': f'debian13-{arch}', 'image': 'debian:13', 'architecture': arch},
                       'packages': {'id': f'sdk10-{arch}', 'architecture': arch, 'line': '10.0'},
                       'execution': 'armhf userspace on ARM64 kernel' if arch == 'armhf' else 'native'}
                rows.append(row)
                (run / row['id']).mkdir()
                (run / row['id'] / 'probe.log').write_text('test passed')
            for name in ('plan.json', 'results.json'):
                (run / name).write_text(json.dumps(rows))
            config = root / 'config.json'
            config.write_text(json.dumps({'systems': [], 'package_sets': [],
                'site_package_sets': {row['packages']['id']: {'target': row['system']['id'], 'current': True}
                                      for row in rows}}))
            build_site([run], root / 'site', config)
            output = (root / 'site/compatibility.html').read_text()
            public = json.loads((root / 'site/results.json').read_text())['results']
            self.assertEqual(len(public), 3)
            for arch, row in zip(('amd64', 'arm64', 'armhf'), public):
                grid = output.split(f'<section id="{arch}">', 1)[1].split('</section>', 1)[0]
                self.assertIn(row['detail'], grid)
                self.assertEqual(grid.count('<td'), 1)
            self.assertIn('32-bit ARM containers running on a 64-bit ARM host kernel', output)

    def test_major_version_filter_markup_includes_every_matching_track(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = self.make_run(root)
            rows = json.loads((run / 'results.json').read_text())
            for line, track in (('3.0', 'baseline'), ('3.1', 'baseline'), ('3.1', 'feature')):
                package_id = f'sdk{line}-{track}'
                row = {**rows[0], 'id': f'debian13--{package_id}',
                       'packages': {'id': package_id, 'line': line, 'track': track, 'architecture': 'amd64'}}
                rows.append(row)
                (run / row['id']).mkdir()
                (run / row['id'] / 'probe.log').write_text('test result')
            for name in ('plan.json', 'results.json'):
                (run / name).write_text(json.dumps(rows))
            config = root / 'config.json'
            config.write_text(json.dumps({'systems': [], 'package_sets': [],
                'site_package_sets': {row['packages']['id']: {'target': 'debian13', 'current': True}
                                      for row in rows}}))
            build_site([run], root / 'site', config)
            output = (root / 'site/compatibility.html').read_text()
            self.assertLess(output.index('id="dotnet-version"'), output.index('id="filter"'))
            self.assertEqual(output.count('<option value="3">.NET 3</option>'), 1)
            self.assertIn('<option value="10">.NET 10</option>', output)
            grid = output.split('<table class="compatibility-grid">', 1)[1].split('</table>', 1)[0]
            headers, cells = grid.split('</thead>', 1)
            self.assertIn('colspan="1" data-dotnet-major="3">.NET 3.0</th>', headers)
            self.assertIn('colspan="2" data-dotnet-major="3">.NET 3.1</th>', headers)
            self.assertIn('data-dotnet-major="3">Feature<small>amd64</small>', headers)
            self.assertEqual(cells.count('<td data-dotnet-major="3"'), 3)
            self.assertEqual(cells.count('<td data-dotnet-major="10"'), 1)

    def test_homepage_links_to_matrix_and_explains_apt_setup(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / 'site'
            build_site([self.make_run(root)], output)
            home = (output / 'index.html').read_text()
            matrix = (output / 'compatibility.html').read_text()
            self.assertNotIn('class="compatibility-grid"', home)
            self.assertIn('href="compatibility.html"', home)
            self.assertIn('href="/"', matrix)
            self.assertIn('rel="icon" href="favicon.ico"', home)
            self.assertIn('rel="icon" href="favicon.ico"', matrix)
            self.assertTrue((output / 'favicon.ico').is_file())
            self.assertNotIn('The public APT repository is live.', home)
            self.assertIn('--suite ubuntu16.04portable', home)
            self.assertIn('https://dotnet-vault.fis.bm/apt', home)
            self.assertIn('sudo sh ./install.sh</code>', home)
            self.assertIn('sudo sh ./install.sh --format legacy --suite debian13', home)
            self.assertIn('curl -fL -o install.sh https://dotnet-vault.fis.bm/install.sh', home)
            self.assertIn('Ubuntu and Debian derivatives', home)
            for suite in ('ubuntu26.04', 'ubuntu24.04', 'debian13'):
                self.assertIn(f'sudo sh ./install.sh --suite {suite}</code>', home)
            self.assertIn('src="dependency-handoff.webp"', home)
            self.assertTrue((output / 'dependency-handoff.webp').is_file())
            for panel in ('sources', 'list', 'script'):
                self.assertIn(f'aria-controls="setup-{panel}"', home)
                self.assertIn(f'id="setup-{panel}"', home)
            self.assertIn('Signed-By: /etc/apt/keyrings/dotnet-vault-archive-keyring.asc', home)
            self.assertIn('signed-by=/etc/apt/keyrings/dotnet-vault-archive-keyring.gpg', home)
            self.assertIn('href="install.sh"', home)
            self.assertTrue((output / 'install.sh').is_file())
            self.assertIn('https://github.com/dotnet/runtime/issues/130577', home)
            self.assertIn('id="apt-priority"', home)
            pin_file = Path(__file__).resolve().parents[1] / 'config/apt/prefer-dotnet-vault.pref'
            pins = '\n'.join(line for line in pin_file.read_text().splitlines() if not line.startswith('#')).strip()
            self.assertIn(pins, home)

    def test_traversal_and_secrets(self):
        text = '-----BEGIN PGP PRIVATE KEY BLOCK-----\nsecret\n-----END PGP PRIVATE KEY BLOCK-----\nAuthorization: secret\ns3://private/backup'
        self.assertNotIn('secret', redact(text))
        self.assertNotIn('s3://', redact(text))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = self.make_run(root)
            rows = json.loads((run / 'results.json').read_text())
            rows[0]['id'] = '../outside'
            (run / 'results.json').write_text(json.dumps(rows))
            with self.assertRaises(ValueError):
                build_site([run], root / 'site')

    def test_unknown_presentation_target_rejected_before_export(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = self.make_run(root)
            config = root / 'config.json'
            config.write_text(json.dumps({'systems': [], 'package_sets': [],
                'site_package_sets': {'sdk10': {'target': 'debian13-amd64', 'current': True}}}))
            with self.assertRaisesRegex(ValueError, 'Unknown package set or target'):
                build_site([run], root / 'site', config)
            self.assertFalse((root / 'site').exists())

    def test_unverified_experiments_are_separate_and_redacted(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = self.make_run(root)
            log = root / 'experiment.log'
            log.write_text('<script>unsafe</script>\nprivate-bucket-name')
            config = root / 'config.json'
            config.write_text(json.dumps({'systems': [], 'package_sets': [], 'unverified_experiments': [{
                'id': 'sdk1-debian8', 'system': 'debian8', 'status': 'blocked',
                'scope': 'raw tarball only', 'local_sha512': 'a' * 128,
                'source_url': 'https://example.invalid/input.tar.gz', 'image_id': 'sha256:example',
                'explanation': 'APT setup blocked', 'log': str(log)}]}))
            result = build_site([run], root / 'site', config, ['private-bucket-name'])
            self.assertEqual(result['cases'], 1)
            data = json.loads((root / 'site/results.json').read_text())
            self.assertEqual(len(data['results']), 1)
            experiment = data['unverified_experiments'][0]
            self.assertFalse(experiment['upstream_checksum_verified'])
            self.assertNotIn(str(log), json.dumps(data))
            html = (root / 'site' / experiment['detail']).read_text()
            self.assertIn('Unverified input', html)
            self.assertNotIn('<script>unsafe', html)
            self.assertNotIn('private-bucket-name', html)
            self.assertIn('APT setup blocked', html)

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from vault.policy import archive_integrity
from vault.sources import local_archive


class ArchiveAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.accepted = json.loads((Path(__file__).resolve().parents[1] /
                                   'vault/data/accepted-archives.json').read_text())['archives']

    def test_only_exact_retained_artifacts_are_accepted(self):
        self.assertEqual(len(self.accepted), 2)
        for entry in self.accepted:
            artifact = entry['artifact']
            integrity = archive_integrity(artifact)
            self.assertEqual(integrity['basis'], 'operator-accepted')
            self.assertEqual(integrity['sha512'], entry['local_sha512'])
            self.assertIsNone(artifact['sha512'])
            for field in ('url', 'rid', 'name', 'upstream_hash'):
                with self.assertRaises(ValueError):
                    archive_integrity(dict(artifact, **{field: 'different'}))
        with self.assertRaises(ValueError):
            archive_integrity({'sha512': None})

    def test_accepted_storage_still_checks_bytes_and_symlinks(self):
        entry = self.accepted[0]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / 'accepted/sha512' / (entry['local_sha512'] + '.tar.gz')
            path.parent.mkdir(parents=True)
            path.write_bytes(b'corrupt')
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                local_archive(entry['artifact'], root)
            with patch('vault.sources.digest', return_value=entry['local_sha512']):
                self.assertEqual(local_archive(entry['artifact'], root), path)
            path.unlink()
            path.symlink_to(root / 'elsewhere')
            with self.assertRaisesRegex(ValueError, 'symlink'):
                local_archive(entry['artifact'], root)

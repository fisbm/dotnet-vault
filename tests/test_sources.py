import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from vault.cli import main
from vault.sources import local_archive, prepare_source, source_archives


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.payload = b"upstream tarball fixture"
        self.sha = hashlib.sha512(self.payload).hexdigest()
        self.artifact = {"sha512": self.sha, "rid": "linux-x64", "name": "sdk.tar.gz"}

    def test_build_does_not_download_or_use_old_cache_or_quarantine(self):
        with contextlib.chdir(self.root):
            for directory in (Path("artifacts/cache"), Path("source/quarantine/sha512")):
                directory.mkdir(parents=True)
                (directory / (self.sha + ".tar.gz")).write_bytes(self.payload)
            Path("catalog.json").write_text(json.dumps({"products": [{
                "product": "sdk", "line": "10.0", "lifecycle": "active",
                "admission": "official-upstream", "artifacts": [self.artifact]}]}))
            args = ["vault", "build", "sdk", "10.0", "--rid", "linux-x64", "--catalog",
                    "catalog.json", "--target", "debian13", "--maintainer", "Test <test@example.invalid>"]
            with patch("sys.argv", args), patch("vault.cli.fetch") as download, \
                    patch("vault.cli.build_components", return_value=[]) as build, contextlib.redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit) as exit_result:
                    main()
                self.assertEqual(exit_result.exception.code, 1)
                self.assertIn("builds never download", errors.getvalue())
                download.assert_not_called()
                build.assert_not_called()

    def test_local_archive_checks_content_and_rejects_symlinks(self):
        path = source_archives(self.root) / (self.sha + ".tar.gz")
        path.write_bytes(self.payload)
        self.assertEqual(local_archive(self.artifact, self.root), path)
        path.write_bytes(b"corrupted")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            local_archive(self.artifact, self.root)
        path.unlink()
        outside = self.root / "outside"
        outside.write_bytes(self.payload)
        path.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "symlink"):
            local_archive(self.artifact, self.root)
        with self.assertRaisesRegex(ValueError, "quarantined"):
            local_archive({"sha512": None}, self.root)

    def test_explicit_fetch_downloads_new_release_into_source_and_reuses_it(self):
        with contextlib.chdir(self.root):
            artifact = dict(self.artifact, url="https://example.invalid/new-sdk.tar.gz")
            Path("catalog.json").write_text(json.dumps({"products": [{
                "product": "sdk", "line": "10.0", "lifecycle": "active",
                "admission": "official-upstream", "artifacts": [artifact]}]}))
            args = ["vault", "fetch", "sdk", "10.0", "--rid", "linux-x64", "--catalog", "catalog.json"]
            with patch("sys.argv", args), contextlib.redirect_stdout(io.StringIO()), \
                    patch("vault.catalog.https_open", return_value=io.BytesIO(self.payload)) as download:
                main()
                main()
                download.assert_called_once_with(artifact["url"])
            path = Path("source/verified/sha512") / (self.sha + ".tar.gz")
            self.assertEqual(path.read_bytes(), self.payload)
            self.assertFalse(Path("artifacts/cache").exists())

    def test_build_passes_only_verified_source_to_packager(self):
        with contextlib.chdir(self.root):
            path = source_archives() / (self.sha + ".tar.gz")
            path.write_bytes(self.payload)
            Path("catalog.json").write_text(json.dumps({"products": [{
                "product": "runtime", "line": "10.0", "lifecycle": "active",
                "admission": "official-upstream", "artifacts": [self.artifact]}]}))
            Path("targets.json").write_text(json.dumps({"debian13": {}}))
            args = ["vault", "build", "runtime", "10.0", "--rid", "linux-x64", "--catalog",
                    "catalog.json", "--target", "debian13", "--targets", "targets.json",
                    "--maintainer", "Test <test@example.invalid>"]
            with patch("sys.argv", args), patch("vault.cli.fetch") as download, \
                    patch("vault.cli.build_components", return_value=[]) as build, contextlib.redirect_stdout(io.StringIO()):
                main()
                self.assertEqual(build.call_args.args[0][0][2], path)
                download.assert_not_called()

    def test_build_set_can_include_the_selected_noncomposite_aspnet_runtime(self):
        with contextlib.chdir(self.root):
            path = source_archives() / (self.sha + ".tar.gz")
            path.write_bytes(self.payload)
            row = {"line": "2.2", "lifecycle": "eol", "admission": "official-upstream"}
            aspnet = dict(self.artifact, name="aspnetcore-runtime-linux-x64.tar.gz")
            composite = dict(self.artifact, name="aspnetcore-runtime-composite-linux-x64.tar.gz")
            Path("catalog.json").write_text(json.dumps({"schema_version": 5, "products": [
                dict(row, product="sdk", version="2.2.402", track="baseline", artifacts=[self.artifact]),
                dict(row, product="runtime", version="2.2.8", artifacts=[self.artifact]),
                dict(row, product="aspnetcore-runtime", version="2.2.8", artifacts=[composite, aspnet]),
            ]}))
            Path("targets.json").write_text(json.dumps({"debian10": {}}))
            args = ["vault", "build-set", "2.2", "--aspnet-runtime", "2.2", "--rid", "linux-x64",
                    "--catalog", "catalog.json", "--target", "debian10", "--targets", "targets.json",
                    "--maintainer", "Test <test@example.invalid>"]
            with patch("sys.argv", args), patch("vault.cli.build_components", return_value=[]) as build:
                main()
            inputs = build.call_args.args[0]
            self.assertEqual([entry[0]["product"] for entry in inputs], ["sdk", "runtime", "aspnetcore-runtime"])
            self.assertEqual(inputs[-1][1:], (aspnet, path))

    def test_prepare_syncs_privately_checks_integrity_and_retains_quarantine(self):
        root = self.root / "source"
        root.mkdir()
        (root / ".gitkeep").touch()
        def sync(command, check):
            self.assertTrue(check)
            self.assertIn("--checksum-mode", command)
            self.assertNotIn("--delete", command)
            self.assertEqual(command[7:9], ["s3://test-source/", str(root)])
            path = source_archives(root) / (self.sha + ".tar.gz")
            path.write_bytes(self.payload)
            (root / "quarantine").mkdir()
            (root / "quarantine/unverified.tar.gz").write_bytes(b"unverified")
            (root / "private.asc").write_bytes(b"test secret fixture")
        with patch("vault.sources.subprocess.run", side_effect=sync):
            result = prepare_source("test-source", "test-profile", "us-east-1",
                                    {"products": [{"artifacts": [self.artifact]}]}, root)
        self.assertEqual(result["integrity_checked_archives"], 1)
        self.assertEqual(result["current_catalog_matches"], 1)
        self.assertEqual(root.stat().st_mode & 0o777, 0o700)
        self.assertEqual((root / "private.asc").stat().st_mode & 0o777, 0o600)
        self.assertTrue((root / ".gitkeep").exists())
        self.assertTrue((root / "quarantine/unverified.tar.gz").exists())

    def test_prepare_rejects_redirected_paths_before_aws(self):
        root = self.root / "source"
        root.symlink_to(self.root, target_is_directory=True)
        with patch("vault.sources.subprocess.run") as sync:
            with self.assertRaisesRegex(ValueError, "symlink"):
                prepare_source("test-source", "test", "us-east-1", {"products": []}, root)
            sync.assert_not_called()

    def test_prepare_does_not_accept_corrupt_download(self):
        root = self.root / "source"
        path = source_archives(root) / (self.sha + ".tar.gz")
        path.write_bytes(b"corrupted")
        with patch("vault.sources.subprocess.run"):
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                prepare_source("test-source", "test", "us-east-1", {"products": []}, root)

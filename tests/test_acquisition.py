import base64
import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from vault.acquisition import SourceBucket, S3Error, acquire
from vault.catalog import write_json
from vault.sources import source_archives


class MemoryBucket(SourceBucket):
    def __init__(self):
        super().__init__("test-source")
        self.objects = {}
        self.puts = []
        self.race = False
        self.fail = None

    def call(self, operation, **options):
        key = options["key"]
        if self.fail and self.fail in key:
            raise S3Error(operation, "An error occurred (AccessDenied)")
        if operation == "head-object":
            if key not in self.objects:
                raise S3Error(operation, "An error occurred (404)")
            return self.objects[key][1]
        if operation != "put-object":
            raise AssertionError(operation)
        assert options["if_none_match"] == "*"
        if key in self.objects:
            raise S3Error(operation, "An error occurred (PreconditionFailed)")
        data = Path(options["body"]).read_bytes()
        checksum = base64.b64encode(hashlib.sha256(data).digest()).decode()
        assert options["checksum_sha256"] == checksum
        self.objects[key] = (data, {"ContentLength": len(data), "ChecksumSHA256": checksum,
                                   "ServerSideEncryption": "AES256", "VersionId": str(len(self.objects) + 1)})
        self.puts.append(key)
        if self.race:
            raise S3Error(operation, "An error occurred (PreconditionFailed)")
        return {"VersionId": self.objects[key][1]["VersionId"]}


class PreservationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.path = self.root / "payload"
        self.path.write_bytes(b"verified payload")
        self.store = MemoryBucket()

    def test_conditional_upload_and_retry_reuse_same_version(self):
        first = self.store.preserve(self.path, "verified/sha512/example.tar.gz")
        self.assertEqual(first, self.store.preserve(self.path, first["key"]))
        self.assertEqual(len(self.store.puts), 1)

    def test_concurrent_creator_must_match(self):
        self.store.race = True
        self.assertEqual(self.store.preserve(self.path, "one")["version_id"], "1")
        self.store.objects["one"][1]["ChecksumSHA256"] = "wrong"
        with self.assertRaisesRegex(ValueError, "verification failed"):
            self.store.preserve(self.path, "one")
        self.assertEqual(len(self.store.puts), 1)

    def test_access_denied_is_not_treated_as_missing(self):
        self.store.fail = "one"
        with self.assertRaises(S3Error):
            self.store.preserve(self.path, "one")
        self.assertEqual(self.store.puts, [])

    def test_missing_checksum_unversioned_or_wrong_size_fails_without_overwrite(self):
        self.store.preserve(self.path, "one")
        head = self.store.objects["one"][1]
        for field, value in [("ChecksumSHA256", None), ("ContentLength", 0),
                             ("VersionId", "null"), ("ServerSideEncryption", "aws:kms")]:
            original = head[field]
            head[field] = value
            with self.assertRaisesRegex(ValueError, "verification failed"):
                self.store.preserve(self.path, "one")
            head[field] = original
        self.assertEqual(len(self.store.puts), 1)

    def test_cli_sends_checksum_and_conditional_write(self):
        real = SourceBucket("test-source", "test-profile", "us-east-1")
        with patch("vault.acquisition.subprocess.run", return_value=subprocess.CompletedProcess([], 0, "{}", "")) as run:
            real.call("put-object", key="verified/test", body=self.path,
                      if_none_match="*", checksum_sha256="checksum", server_side_encryption="AES256")
        command = run.call_args.args[0]
        self.assertIn("--if-none-match", command)
        self.assertIn("*", command)
        self.assertIn("--checksum-sha256", command)
        self.assertNotIn("--acl", command)


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "source"
        self.upstream = self.root / "upstream"
        self.upstream.mkdir(parents=True)
        raw = b'{"upstream":"fixture"}'
        (self.upstream / "10.0.json").write_bytes(raw)
        self.payload = b"new upstream tarball"
        self.sha = hashlib.sha512(self.payload).hexdigest()
        self.artifact = {"sha512": self.sha, "url": "https://example.invalid/sdk.tar.gz",
                         "rid": "linux-x64", "architecture": "amd64", "name": "sdk.tar.gz"}
        self.row = {"product": "sdk", "line": "10.0", "version": "10.0.403", "admission": "official-upstream",
                    "lifecycle": "active", "artifacts": [self.artifact]}
        self.data = {"as_of": "2026-11-05", "sources": [{"url": "https://example.invalid/10.0.json",
                     "sha256": hashlib.sha256(raw).hexdigest()}], "products": [self.row]}
        self.catalog = self.root / "catalog.json"
        write_json(self.catalog, self.data)
        (self.root / "dotnet-vault-signing-private.asc").write_text("secret fixture must never upload")
        (self.root / "quarantine").mkdir()
        (self.root / "quarantine/untrusted.tar.gz").write_text("untrusted")
        self.store = MemoryBucket()

    def run_acquire(self, resume=None):
        with contextlib.redirect_stdout(io.StringIO()):
            return acquire(self.store, ["sdk"], ["amd64"], "2026-11-05", self.catalog,
                           self.upstream, resume, self.root)

    def test_new_download_preserved_with_metadata_and_no_secrets(self):
        with patch("vault.catalog.https_open", return_value=io.BytesIO(self.payload)) as network:
            result = self.run_acquire()
        self.assertEqual(result["status"], "complete")
        self.assertEqual(network.call_count, 1)
        archive = "verified/sha512/" + self.sha + ".tar.gz"
        self.assertEqual(self.store.objects[archive][0], self.payload)
        keys = set(self.store.objects)
        self.assertTrue(any(k.endswith("/upload-receipt.json") for k in keys))
        self.assertFalse(any("private" in k or "quarantine" in k or "job.json" in k or "upload-state" in k for k in keys))
        puts = list(self.store.puts)
        with patch("vault.catalog.https_open", side_effect=AssertionError("No retry download")):
            self.assertEqual(result, self.run_acquire(result["run_id"]))
        self.assertEqual(self.store.puts, puts)

    def test_failed_upload_preserves_local_download_and_resumes(self):
        self.store.fail = "/catalog.json"
        with patch("vault.catalog.https_open", return_value=io.BytesIO(self.payload)):
            with self.assertRaises(S3Error):
                self.run_acquire()
        run = next((self.root / "evidence").iterdir())
        state = json.loads((run / "upload-state.json").read_text())
        self.assertEqual(state["status"], "failed")
        self.assertTrue((source_archives(self.root) / (self.sha + ".tar.gz")).exists())
        self.store.fail = None
        with patch("vault.catalog.https_open", side_effect=AssertionError("No retry download")):
            result = self.run_acquire(run.name)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(self.store.puts.count("verified/sha512/" + self.sha + ".tar.gz"), 1)

    def test_bad_download_is_reported_and_never_uploaded(self):
        with patch("vault.catalog.https_open", return_value=io.BytesIO(b"wrong bytes")):
            result = self.run_acquire()
        self.assertEqual(result["status"], "preserved-with-gaps")
        self.assertEqual(result["gaps"], 1)
        self.assertFalse(any(k.startswith("verified/") for k in self.store.objects))

    def test_provenance_mismatch_stops_before_network_or_upload(self):
        (self.upstream / "10.0.json").write_text("changed")
        with patch("vault.catalog.https_open", side_effect=AssertionError("Must not download")):
            with self.assertRaisesRegex(ValueError, "metadata does not match"):
                self.run_acquire()
        self.assertEqual(self.store.puts, [])

    def test_completed_receipt_upload_failure_is_retryable(self):
        self.store.fail = "/upload-receipt.json"
        with patch("vault.catalog.https_open", return_value=io.BytesIO(self.payload)):
            with self.assertRaises(S3Error):
                self.run_acquire()
        run = next((self.root / "evidence").iterdir())
        frozen = (run / "upload-receipt.json").read_bytes()
        self.store.fail = None
        result = self.run_acquire(run.name)
        self.assertEqual(result["status"], "complete")
        self.assertEqual((run / "upload-receipt.json").read_bytes(), frozen)

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vault.compatibility import inventory, plan, report, run_case, stages, upstream_sdk_version


class CompatibilityTests(unittest.TestCase):
    def config(self):
        return {"systems": [{"id": "debian13", "architecture": "amd64", "image": "debian:13"}],
                "package_sets": [{"id": "sdk10", "architecture": "amd64", "line": "10.0", "files": ["/nonexistent/*.deb"]}]}

    def test_plan_architectures_and_duplicate_ids(self):
        config = self.config()
        config["systems"].append({"id": "arm", "architecture": "arm64"})
        self.assertEqual(len(plan(config)), 1)
        config["systems"].append(config["systems"][0])
        with self.assertRaises(ValueError):
            plan(config)

    def test_delivery_version_does_not_confuse_brand_hyphen_with_revision(self):
        self.assertEqual(upstream_sdk_version("10.0.114-7+dotnet-vault+debian13"), "10.0.114")
        self.assertEqual(upstream_sdk_version("11.0.100~rc.3-7+dotnet-vault+ubuntu26.04"), "11.0.100-rc.3")
        with self.assertRaises(ValueError):
            upstream_sdk_version("10.0.114")

    def test_http_tls_probe_requires_reviewed_sdk_family(self):
        config = self.config()
        package = config['package_sets'][0]
        package['aspnet_http_tls'] = True
        self.assertEqual(len(plan(config)), 1)
        package['line'] = '3.1'
        with self.assertRaisesRegex(ValueError, 'requires .NET 6'):
            plan(config)
        package['aspnet_http_tls'] = 'false'
        with self.assertRaisesRegex(ValueError, 'must be boolean'):
            plan(config)

    def test_stage_failure_does_not_mark_later_stages_passed(self):
        result = stages("VAULT_STAGE apt start\nVAULT_STAGE apt pass\nVAULT_STAGE install start\nAPT error\n")
        self.assertEqual(result["apt"], "pass")
        self.assertEqual(result["install"], "failed")
        self.assertEqual(result["run"], "not-run")

    def test_missing_inputs_never_start_docker_and_are_reported(self):
        with tempfile.TemporaryDirectory() as temp, patch("vault.compatibility.command") as command:
            row = run_case(plan(self.config())[0], Path(temp), 10)
            self.assertEqual(row["status"], "missing-packages")
            command.assert_not_called()
            report([row], Path(temp))
            self.assertIn("missing-packages", Path(temp, "MATRIX.md").read_text())
            self.assertTrue(Path(temp, row["id"], "result.json").exists())

    def test_duplicate_package_versions_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "one.deb").write_bytes(b"one")
            (root / "two.deb").write_bytes(b"two")
            (root / "out").mkdir()
            with patch("vault.compatibility.command", return_value="Package: dotnet-integration\nVersion: 1\nArchitecture: all\n"):
                with self.assertRaisesRegex(ValueError, "Multiple versions"):
                    inventory({"files": [str(root / "*.deb")], "architecture": "amd64", "line": "10.0"}, root / "out")

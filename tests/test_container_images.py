import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from vault.container_images import acquire_images, checked_archive, load_image, validate_system
from test_acquisition import MemoryBucket


class ContainerImageTests(unittest.TestCase):
    system = {"id": "debian13-amd64", "image": "debian:13", "architecture": "amd64"}

    def fake_docker(self, args, **kwargs):
        if args[1] == "save":
            Path(args[args.index("--output") + 1]).write_bytes(b"fake docker archive")
            return ""
        if args[1:3] == ["image", "inspect"]:
            return json.dumps([{"Id": "sha256:" + "a" * 64, "Architecture": "amd64", "Os": "linux", "RepoDigests": ["debian@sha256:" + "b" * 64]}])
        return ""

    def test_preserve_resume_and_corruption_fail_closed(self):
        with tempfile.TemporaryDirectory() as root, patch("vault.container_images.command", side_effect=self.fake_docker) as docker, contextlib.redirect_stdout(io.StringIO()):
            store = MemoryBucket()
            result = acquire_images([self.system], root=root, store=store)
            self.assertEqual(result["status"], "preserved")
            self.assertEqual(len(store.puts), 3)
            docker.reset_mock()
            acquire_images([self.system], root=root, store=store, resume=result["run_id"])
            docker.assert_not_called()
            self.assertEqual(len(store.puts), 3)
            manifest = json.loads(Path(result["manifest"]).read_text())
            record = manifest["images"][0]
            load_image(result["manifest"], self.system, root)
            checked_archive(record, root).write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "integrity"):
                load_image(result["manifest"], self.system, root)

    def test_local_snapshot_can_be_preserved_once_and_destination_is_pinned(self):
        with tempfile.TemporaryDirectory() as root, patch("vault.container_images.command", side_effect=self.fake_docker) as docker, contextlib.redirect_stdout(io.StringIO()):
            result = acquire_images([self.system], root=root)
            docker.reset_mock()
            store = MemoryBucket()
            uploaded = acquire_images([self.system], root=root, resume=result["run_id"], store=store)
            self.assertEqual(uploaded["status"], "preserved")
            docker.assert_not_called()
            store.bucket = "different-source"
            with self.assertRaisesRegex(ValueError, "original destination"):
                acquire_images([self.system], root=root, resume=result["run_id"], store=store)

    def test_interrupted_download_resumes_after_saved_images(self):
        second = {"id": "debian12-amd64", "image": "debian:12", "architecture": "amd64"}
        systems = [self.system, second]
        store = MemoryBucket()

        def interrupted(args, **kwargs):
            if args[1] == "pull" and args[-1] == second["image"]:
                raise KeyboardInterrupt
            return self.fake_docker(args, **kwargs)

        with tempfile.TemporaryDirectory() as root, contextlib.redirect_stdout(io.StringIO()):
            with patch("vault.container_images.command", side_effect=interrupted):
                with self.assertRaises(KeyboardInterrupt):
                    acquire_images(systems, root=root, store=store)
            run, = Path(root, "containers/evidence").iterdir()
            with patch("vault.container_images.command", side_effect=self.fake_docker) as docker:
                result = acquire_images(systems, root=root, store=store, resume=run.name)
            pulled = [call.args[0][-1] for call in docker.call_args_list if call.args[0][1] == "pull"]
            self.assertEqual(pulled, [second["image"]])
            self.assertEqual(result["status"], "preserved")
            manifest = json.loads(Path(result["manifest"]).read_text())
            self.assertEqual([record["system"] for record in manifest["images"]], systems)

    def test_wrong_platform_is_never_archived(self):
        with tempfile.TemporaryDirectory() as root, patch("vault.container_images.command", return_value=json.dumps([{"Id": "x", "Architecture": "arm64", "Os": "linux", "RepoDigests": ["x"]}])), contextlib.redirect_stdout(io.StringIO()):
            result = acquire_images([self.system], root=root)
            self.assertEqual(result["status"], "saved-with-gaps")
            self.assertEqual(list(Path(root, "containers/sha256").iterdir()), [])

    def test_platform_inspection_and_pinned_save_for_cached_indexes(self):
        image = "debian:13"
        reference = "debian@sha256:" + "b" * 64
        system = {"id": "debian13-armhf", "image": image, "architecture": "armhf"}

        for architecture, image_id in (("amd64", "sha256:" + "a" * 64), ("arm", reference.split("@")[1])):
            def docker(args, **kwargs):
                if args[1:3] == ["image", "inspect"]:
                    if "--platform" in args:
                        return json.dumps([{"Id": "sha256:" + "a" * 64, "Architecture": "arm", "Variant": "v7",
                                            "Os": "linux", "RepoDigests": [reference]}])
                    return json.dumps([{"Id": image_id, "Architecture": architecture, "Os": "linux",
                                        "RepoDigests": [reference]}])
                return self.fake_docker(args, **kwargs)

            with self.subTest(architecture=architecture), tempfile.TemporaryDirectory() as root, patch(
                "vault.container_images.command", side_effect=docker
            ) as command, contextlib.redirect_stdout(io.StringIO()):
                result = acquire_images([system], root=root)
                self.assertEqual(result["status"], "saved")
                saved = next(call.args[0] for call in command.call_args_list if call.args[0][1] == "save")
                self.assertEqual(saved[2:4], ["--platform", "linux/arm/v7"])
                self.assertEqual(saved[-1], reference)

    def test_unofficial_and_mutable_images_rejected(self):
        for image in ("other/debian:13", "debian:latest", "ubuntu:latest", "debian:stable"):
            with self.assertRaises(ValueError):
                validate_system({**self.system, "image": image})

    def test_missing_final_receipt_is_not_success(self):
        with tempfile.TemporaryDirectory() as root, patch("vault.container_images.command", side_effect=self.fake_docker), contextlib.redirect_stdout(io.StringIO()):
            store = MemoryBucket()
            store.fail = "upload-receipt"
            with self.assertRaises(ValueError):
                acquire_images([self.system], root=root, store=store)
            self.assertFalse(list(Path(root).rglob("upload-state.json")))
            self.assertEqual(len(list(Path(root, "containers/sha256").iterdir())), 1)

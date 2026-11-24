"""Freeze and preserve explicitly selected official OS images for compatibility tests."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import uuid

from .acquisition import SourceBucket, safe_path
from .catalog import digest, write_json
from .compatibility import PLATFORMS, command
from .sources import private_source_root


def validate_system(system):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", system["id"]):
        raise ValueError("Invalid system ID")
    if system["architecture"] not in PLATFORMS:
        raise ValueError("Invalid architecture")
    if not re.fullmatch(r"(?:debian|ubuntu):[A-Za-z0-9_.-]+(?:@sha256:[0-9a-f]{64})?", system["image"]):
        raise ValueError("Only explicitly versioned official Debian/Ubuntu images are admitted")
    if system["image"].split(":", 1)[1] in ("latest", "stable", "testing", "unstable"):
        raise ValueError("Use an explicit OS version")


def checked_archive(record, root):
    sha = record["sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("Invalid container archive checksum")
    key = "containers/sha256/" + sha + ".tar"
    if record["key"] != key:
        raise ValueError("Unexpected container archive key")
    path = safe_path(Path(root) / key)
    if path.stat().st_size != record["bytes"] or digest(path, "sha256") != sha:
        raise ValueError("Container archive integrity check failed")
    return path


def load_image(manifest_path, system, root="source", timeout=1800):
    manifest = json.loads(Path(manifest_path).read_text())
    matches = [r for r in manifest["images"] if r["system"] == system]
    if len(matches) != 1:
        raise ValueError("System does not exactly match frozen image manifest")
    record = matches[0]
    if record["status"] != "saved":
        raise ValueError("Image unavailable in frozen manifest")
    path = checked_archive(record, root)
    command(["docker", "load", "--input", str(path)], timeout=timeout)
    info = json.loads(command(["docker", "image", "inspect", record["image_id"]]))[0]
    if info["Id"] != record["image_id"] or info["Architecture"] != record["architecture"]:
        raise ValueError("Loaded image identity mismatch")
    return info, record


def acquire_images(systems, root="source", resume=None, store=None):
    root = private_source_root(root)
    for system in systems:
        validate_system(system)
    if len({s["id"] for s in systems}) != len(systems):
        raise ValueError("Duplicate system IDs")
    old_umask = os.umask(0o077)
    try:
        parent = safe_path(root / "containers")
        parent.mkdir(mode=0o700, exist_ok=True)
        archives = safe_path(parent / "sha256")
        archives.mkdir(mode=0o700, exist_ok=True)
        evidence = safe_path(parent / "evidence")
        evidence.mkdir(mode=0o700, exist_ok=True)
        run_id = resume or dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12]
        if not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{12}", run_id):
            raise ValueError("Invalid image acquisition run ID")
        run = safe_path(evidence / run_id)
        if not resume:
            run.mkdir(mode=0o700)
        with safe_path(run / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            job_path = safe_path(run / "job.json")
            if not resume:
                write_json(job_path, {"systems": systems, "bucket": store.bucket if store else None})
            job = json.loads(job_path.read_text())
            destination_path = safe_path(run / "destination.json")
            if job["bucket"] and (not store or job["bucket"] != store.bucket):
                raise ValueError("Resume must use the original destination")
            if store:
                if destination_path.exists():
                    if json.loads(destination_path.read_text())["bucket"] != store.bucket:
                        raise ValueError("Resume must use the original destination")
                else:
                    write_json(destination_path, {"bucket": store.bucket})
            manifest_path = safe_path(run / "manifest.json")
            if not manifest_path.exists():
                progress = safe_path(run / "download-progress.json")
                if progress.exists():
                    manifest = json.loads(progress.read_text())
                    completed = manifest["images"]
                    if (manifest["run_id"] != run_id
                            or [r["system"] for r in completed] != job["systems"][:len(completed)]):
                        raise ValueError("Image acquisition progress differs from job")
                    for record in completed:
                        if record["status"] == "saved":
                            checked_archive(record, root)
                else:
                    manifest = {"run_id": run_id, "created": dt.datetime.now(dt.timezone.utc).isoformat(), "images": []}
                for system in job["systems"][len(manifest["images"]):]:
                    record = {"system": system, "status": "unavailable"}
                    print("Acquiring " + system["id"], flush=True)
                    try:
                        platform = PLATFORMS[system["architecture"]]
                        command(["docker", "pull", "--platform", platform, system["image"]], timeout=1800)
                        info = json.loads(command(["docker", "image", "inspect", system["image"]]))[0]
                        expected = {"amd64": "amd64", "arm64": "arm64", "armhf": "arm"}[system["architecture"]]
                        # A multi-platform store may return the host platform or
                        # the index ID when inspecting without a platform.
                        image_options = []
                        if info["Architecture"] != expected or any(
                            ref.endswith("@" + info["Id"]) for ref in (info["RepoDigests"] or ())
                        ):
                            image_options = ["--platform", platform]
                            info = json.loads(command(["docker", "image", "inspect", *image_options, system["image"]]))[0]
                        if info["Architecture"] != expected or info["Os"] != "linux" or not info["RepoDigests"]:
                            raise ValueError("Pulled image platform/digest mismatch")
                        if expected == "arm" and info.get("Variant") != "v7":
                            raise ValueError("ARM image is not hard-float v7")
                        # Save precisely this content identity, not a mutable tag.
                        pending = safe_path(run / (system["id"] + ".partial.tar"))
                        save_reference = info["RepoDigests"][0] if image_options else info["Id"]
                        command(["docker", "save", *image_options, "--output", str(pending), save_reference], timeout=1800)
                        sha = digest(pending, "sha256")
                        target = safe_path(archives / (sha + ".tar"))
                        if target.exists():
                            if digest(target, "sha256") != sha:
                                raise ValueError("Existing container archive is corrupt")
                            pending.unlink()
                        else:
                            pending.rename(target)
                        record.update(status="saved", key="containers/sha256/" + target.name,
                                      sha256=sha, bytes=target.stat().st_size, image_id=info["Id"],
                                      repo_digests=info["RepoDigests"], architecture=info["Architecture"],
                                      variant=info.get("Variant"), os=info["Os"])
                    except (OSError, ValueError, subprocess.SubprocessError) as exc:
                        record["error"] = str(exc)
                        detail = getattr(exc, "stdout", None)
                        record["detail"] = detail.decode(errors="replace") if isinstance(detail, bytes) else detail
                    manifest["images"].append(record)
                    write_json(progress, manifest)
                    print(record["status"], flush=True)
                write_json(manifest_path, manifest)
            manifest = json.loads(manifest_path.read_text())
            if [r["system"] for r in manifest["images"]] != job["systems"]:
                raise ValueError("Frozen image manifest differs from job")
            objects = []
            for record in manifest["images"]:
                if record["status"] == "saved":
                    path = checked_archive(record, root)
                    if store:
                        objects.append(store.preserve(path, record["key"]))
                        print("Preserved " + record["system"]["id"], flush=True)
            status = "saved-with-gaps" if any(r["status"] != "saved" for r in manifest["images"]) else "saved"
            if store:
                prefix = "containers/evidence/" + run_id + "/"
                objects.append(store.preserve(manifest_path, prefix + "manifest.json"))
                receipt = {"run_id": run_id, "objects": objects, "status": status.replace("saved", "preserved")}
                receipt_path = safe_path(run / "upload-receipt.json")
                if receipt_path.exists():
                    if json.loads(receipt_path.read_text()) != receipt:
                        raise ValueError("Preserved image object versions changed")
                else:
                    write_json(receipt_path, receipt)
                receipt_object = store.preserve(receipt_path, prefix + "upload-receipt.json")
                write_json(run / "upload-state.json", {"status": receipt["status"], "receipt": receipt_object})
                status = receipt["status"]
            print(str(manifest_path), flush=True)
            return {"status": status, "run_id": run_id, "manifest": str(manifest_path)}
    finally:
        os.umask(old_umask)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--system", action="append")
    parser.add_argument("--resume")
    parser.add_argument("--preserve", action="store_true", help="Also preserve in the private source bucket")
    parser.add_argument("--bucket", default=os.environ.get("DOTNET_VAULT_SOURCE_BUCKET"))
    parser.add_argument("--profile", default="fis-vault")
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()
    systems = json.loads(args.config.read_text())["systems"]
    if args.system:
        if set(args.system) - {s["id"] for s in systems}:
            parser.error("Unknown system ID")
        systems = [s for s in systems if s["id"] in args.system]
    store = SourceBucket(args.bucket, args.profile, args.region) if args.preserve else None
    result = acquire_images(systems, resume=args.resume, store=store)
    print(json.dumps(result))
    return 1 if result["status"].endswith("with-gaps") else 0


if __name__ == "__main__":
    raise SystemExit(main())

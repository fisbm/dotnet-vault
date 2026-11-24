"""Collect and preserve immutable, checksum-verified upstream acquisitions."""
import base64
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import urllib.error
import uuid

from .catalog import build_catalog, digest, fetch, refresh, write_json
from .mirror import preferred_artifact
from .policy import admitted_row
from .sources import SOURCE_ROOT, local_archive, private_source_root, source_archives


class S3Error(ValueError):
    def __init__(self, operation, message):
        super().__init__(f"S3 {operation}: {message}")
        match = re.search(r"An error occurred \(([^)]+)\)", message)
        self.code = match.group(1) if match else None


class SourceBucket:
    def __init__(self, bucket, profile="fis-vault", region="us-east-1"):
        if not isinstance(bucket, str) or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
            raise ValueError("Set DOTNET_VAULT_SOURCE_BUCKET or pass --bucket")
        self.bucket, self.profile, self.region = bucket, profile, region

    def call(self, operation, **options):
        command = ["aws", "--profile", self.profile, "--region", self.region,
                   "--no-cli-pager", "--output", "json", "s3api", operation,
                   "--bucket", self.bucket]
        for name, value in options.items():
            command.extend(["--" + name.replace("_", "-"), str(value)])
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise S3Error(operation, result.stderr.strip())
        return json.loads(result.stdout or "{}")

    def head(self, key):
        try:
            return self.call("head-object", key=key, checksum_mode="ENABLED")
        except S3Error as error:
            if error.code in ("404", "NoSuchKey", "NotFound"):
                return None
            raise

    def preserve(self, path, key):
        """Never overwrite, including when another writer wins the HEAD/PUT race."""
        path = Path(path)
        sha256 = digest(path, "sha256")
        checksum = base64.b64encode(bytes.fromhex(sha256)).decode("ascii")
        size = path.stat().st_size
        if size > 5 * 1024**3:
            raise ValueError("Archive exceeds single-PUT limit; multipart preservation is not implemented")
        head = self.head(key)
        if head is None:
            try:
                self.call("put-object", key=key, body=path, if_none_match="*",
                          checksum_algorithm="SHA256", checksum_sha256=checksum,
                          server_side_encryption="AES256",
                          content_type=("application/gzip" if key.endswith(".tar.gz") else
                                        "application/x-tar" if key.endswith(".tar") else "application/json"))
            except S3Error as error:
                if error.code not in ("412", "PreconditionFailed", "409", "ConditionalRequestConflict"):
                    raise
                # A concurrent creator is acceptable only after verifying its bytes.
            head = self.head(key)
        if (head is None or head.get("ContentLength") != size
                or head.get("ChecksumSHA256") != checksum
                or head.get("ServerSideEncryption") != "AES256"
                or head.get("VersionId") in (None, "", "null")):
            raise ValueError(f"S3 object verification failed (no overwrite attempted): {key}")
        return {"key": key, "bytes": size, "sha256": sha256, "version_id": head["VersionId"]}


def safe_path(path):
    path = Path(path).absolute()
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError(f"Acquisition paths must not use symlinks: {path}")
    return path


def snapshot_metadata(catalog_path, upstream, directory):
    data = json.loads(safe_path(catalog_path).read_text())
    wanted = {s["sha256"] for s in data["sources"]}
    copied = set()
    for path in sorted(safe_path(upstream).glob("*.json")):
        sha = digest(safe_path(path), "sha256")
        if sha in wanted:
            shutil.copyfile(path, directory / path.name)
            copied.add(sha)
    if copied != wanted:
        raise ValueError("Upstream metadata does not match this catalog's source hashes")
    return data


def acquire(store, products, architectures, as_of, catalog=None, upstream="source/upstream",
            resume=None, root=SOURCE_ROOT):
    root = private_source_root(root)
    evidence = safe_path(root / "evidence")
    evidence.mkdir(mode=0o700, exist_ok=True)
    run_id = resume or (dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12])
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}", run_id):
        raise ValueError("Invalid acquisition run ID")
    run = safe_path(evidence / run_id)
    if not resume:
        run.mkdir(mode=0o700)
    elif not run.is_dir():
        raise ValueError("Acquisition run not found under source/evidence/")
    print(f"Acquisition run: {run_id}", flush=True)
    # Serializes retries for this run; distinct runs get immutable unique prefixes.
    with safe_path(run / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        old_umask = os.umask(0o077)
        try:
            return _acquire(store, products, architectures, as_of, catalog, upstream, resume, root, run)
        finally:
            os.umask(old_umask)


def _acquire(store, products, architectures, as_of, catalog, upstream, resume, root, run):
    job_path = safe_path(run / "job.json")
    if not resume:
        write_json(job_path, {"products": products, "architectures": architectures, "as_of": as_of,
                              "catalog": str(Path(catalog).absolute()) if catalog else None,
                              "upstream": str(Path(upstream).absolute()), "bucket": store.bucket})
    job = json.loads(job_path.read_text())
    if job["bucket"] != store.bucket:
        raise ValueError("Resume must use the original source bucket")
    selected = safe_path(run / "catalog.json")
    metadata = safe_path(run / "upstream")
    metadata.mkdir(mode=0o700, exist_ok=True)
    if not selected.exists():
        if job["catalog"]:
            data = snapshot_metadata(job["catalog"], job["upstream"], metadata)
        else:
            refresh(metadata)
            data = build_catalog(metadata, job["as_of"])
        write_json(selected, data)
    data = json.loads(selected.read_text())
    if {digest(safe_path(p), "sha256") for p in metadata.glob("*.json")} != {s["sha256"] for s in data["sources"]}:
        raise ValueError("Acquisition metadata has changed or is incomplete")
    manifest_path = safe_path(run / "manifest.json")
    if not manifest_path.exists():
        records = []
        for row in data["products"]:
            if row["product"] not in job["products"]:
                continue
            if not admitted_row(row):
                raise ValueError("Acquisition requires an official-upstream catalog")
            for architecture in job["architectures"]:
                record = {k: row[k] for k in ("product", "line", "version", "lifecycle")}
                record["track"] = row.get("track")
                record["architecture"] = architecture
                artifact = preferred_artifact(row, architecture)
                if artifact is None:
                    record.update(status="unavailable", error="No matching upstream artifact")
                else:
                    record["artifact"] = artifact
                    try:
                        fetch(artifact, source_archives(root))
                        record.update(status="verified", key=f"verified/sha512/{artifact['sha512']}.tar.gz")
                    except (OSError, ValueError, urllib.error.URLError) as error:
                        record.update(status="unresolved", error=str(error))
                records.append(record)
                print(f"{row['product']} {row['version']} {architecture}: {record['status']}", flush=True)
        files = [{"name": "catalog.json", "sha256": digest(selected, "sha256")}]
        files += [{"name": "upstream/" + p.name, "sha256": digest(p, "sha256")} for p in sorted(metadata.glob("*.json"))]
        write_json(manifest_path, {"run_id": run.name, "catalog_as_of": data["as_of"],
                                  "products": job["products"], "architectures": job["architectures"],
                                  "records": records, "files": files})
    manifest = json.loads(manifest_path.read_text())
    # Rebind every upload to the frozen catalog, not to arbitrary receipt paths.
    allowed = {(r["product"], r["version"], a.get("sha512"), a.get("url"))
               for r in data["products"] if admitted_row(r) for a in r["artifacts"]}
    uploads = {}
    for record in manifest["records"]:
        if record["status"] != "verified":
            continue
        a = record["artifact"]
        if (record["product"], record["version"], a.get("sha512"), a.get("url")) not in allowed:
            raise ValueError("Manifest archive is not admitted by the frozen catalog")
        key = f"verified/sha512/{a['sha512']}.tar.gz"
        if record["key"] != key:
            raise ValueError("Unexpected archive destination")
        uploads[key] = local_archive(a, root)
    # The upload list is explicit: never walk source/ or send signing backups/job state.
    expected = {"catalog.json", *["upstream/" + p.name for p in metadata.glob("*.json")]}
    if {f["name"] for f in manifest["files"]} != expected:
        raise ValueError("Unexpected provenance file list")
    prefix = "evidence/" + run.name + "/"
    for item in manifest["files"]:
        path = safe_path(run / item["name"])
        if digest(path, "sha256") != item["sha256"]:
            raise ValueError("Frozen acquisition provenance changed")
        uploads[prefix + item["name"]] = path
    uploads[prefix + "manifest.json"] = manifest_path
    progress = {"run_id": run.name, "status": "uploading", "objects": []}
    state_path = safe_path(run / "upload-state.json")
    try:
        for key, path in uploads.items():
            progress["objects"].append(store.preserve(path, key))
            write_json(state_path, progress)
            print(f"Preserved {key}", flush=True)
        receipt_path = safe_path(run / "upload-receipt.json")
        receipt = {"run_id": run.name, "status": "preserved-with-gaps" if any(
            r["status"] != "verified" for r in manifest["records"]) else "complete",
            "objects": progress["objects"], "gaps": [r for r in manifest["records"] if r["status"] != "verified"]}
        if receipt_path.exists():
            if json.loads(receipt_path.read_text()) != receipt:
                raise ValueError("Preserved object versions changed since the receipt was frozen")
        else:
            write_json(receipt_path, receipt)
        receipt_object = store.preserve(receipt_path, prefix + "upload-receipt.json")
        progress.update(status=receipt["status"], receipt=receipt_object)
        write_json(state_path, progress)
        return {"run_id": run.name, "status": receipt["status"], "objects": len(uploads),
                "gaps": len(receipt["gaps"]), "catalog": str(selected), "receipt": str(receipt_path)}
    except (OSError, ValueError) as error:
        progress.update(status="failed", error=str(error))
        write_json(state_path, progress)
        raise

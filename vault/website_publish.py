"""Publish a generated compatibility site to the existing private repository origin."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import subprocess
import tempfile
import uuid

from .acquisition import SourceBucket
from .catalog import digest


SITE_OWNER = "dotnet-vault-compatibility"
CACHE_CONTROL = "public,max-age=60,must-revalidate"
TOP_LEVEL_FILES = {"index.html", "compatibility.html", "results.json", "site.css", "site.js",
                   "install.sh", "dependency-handoff.webp", "favicon.ico"}
EVIDENCE_SUFFIXES = {"cases": ".html", "logs": ".txt"}


class WebsiteBucket(SourceBucket):
    def update(self, path, key, sha256):
        if digest(path, "sha256") != sha256:
            raise ValueError("Website changed during publication")
        checksum = base64.b64encode(bytes.fromhex(sha256)).decode("ascii")
        size = path.stat().st_size
        content_type = mimetypes.guess_type(key)[0] or "application/octet-stream"
        if content_type.startswith("text/"):
            content_type += "; charset=utf-8"
        expected = {"ChecksumSHA256": checksum, "ContentLength": size,
                    "ServerSideEncryption": "AES256", "CacheControl": CACHE_CONTROL,
                    "ContentType": content_type, "Metadata": {"site": SITE_OWNER}}

        def matches(head):
            return (head and head.get("VersionId") not in (None, "", "null")
                    and all(head.get(field) == value for field, value in expected.items()))

        head = self.head(key)
        if head and head.get("Metadata", {}).get("site") != SITE_OWNER:
            raise ValueError(f"Existing object is not owned by this website publisher: {key}")
        if not matches(head):
            condition = {"if_match": head["ETag"]} if head else {"if_none_match": "*"}
            self.call("put-object", key=key, body=path, checksum_algorithm="SHA256", checksum_sha256=checksum,
                      server_side_encryption="AES256", content_type=content_type, cache_control=CACHE_CONTROL,
                      metadata="site=" + SITE_OWNER, **condition)
            head = self.head(key)
        if not matches(head):
            raise ValueError(f"Website object verification failed: {key}")
        return {"key": key, "bytes": size, "sha256": sha256, "version_id": head["VersionId"]}


def collect_site(directory):
    directory = Path(directory)
    if not all((directory / name).is_file() for name in ("index.html", "compatibility.html", "results.json")):
        raise ValueError("Expected a generated site with index.html, compatibility.html and results.json")
    entries = []
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError("Website publication refuses symlinks")
        if not path.is_file():
            continue
        relative = path.relative_to(directory)
        if len(relative.parts) == 1 and path.name in {"README.md", "homepage.html"}:
            continue
        if relative.as_posix() not in TOP_LEVEL_FILES and (
            len(relative.parts) != 2 or EVIDENCE_SUFFIXES.get(relative.parts[0]) != path.suffix
        ):
            raise ValueError(f"Unexpected website artifact: {relative}")
        if path == directory / "dependency-handoff.webp":
            with path.open("rb") as stream:
                header = stream.read(12)
            if header[:4] != b"RIFF" or header[8:12] != b"WEBP":
                raise ValueError("Expected a WebP comic asset")
        elif relative.as_posix() == "favicon.ico":
            with path.open("rb") as stream:
                header = stream.read(6)
            if len(header) != 6 or header[:4] != b"\x00\x00\x01\x00" or header[4:] == b"\x00\x00":
                raise ValueError("Expected an ICO favicon")
        else:
            text = path.read_text()
            if "PRIVATE KEY" in text or "aws_secret_access_key" in text.lower():
                raise ValueError("Potential private material in website export")
        entries.append({"file": relative.as_posix(), "sha256": digest(path, "sha256")})
    fingerprint = hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()
    return entries, fingerprint


def cloudfront(profile, operation, **options):
    args = ["aws", "--profile", profile, "--no-cli-pager", "--output", "json", "cloudfront", operation]
    for name, value in options.items():
        args.extend(["--" + name.replace("_", "-"), value])
    result = subprocess.run(args, check=True, capture_output=True, text=True)
    return json.loads(result.stdout or "{}")


def verify_origin(config, bucket, hostname):
    if hostname not in config.get("Aliases", {}).get("Items", []):
        raise ValueError("Distribution does not serve the requested hostname")
    target = config["DefaultCacheBehavior"]["TargetOriginId"]
    origin = next((o for o in config["Origins"]["Items"] if o["Id"] == target), None)
    if not origin or origin.get("OriginPath") or not origin["DomainName"].startswith(bucket + ".s3."):
        raise ValueError("Expected the existing repository bucket origin with no origin path")
    if config.get("DefaultRootObject") not in ("", "index.html", None):
        raise ValueError("Existing default root belongs to a different page")


def publish(directory, store, distribution, hostname="dotnet-vault.fis.bm", workers=4):
    if not isinstance(workers, int) or not 1 <= workers <= 16:
        raise ValueError("Website publication requires 1–16 workers")
    directory = Path(directory)
    entries, fingerprint = collect_site(directory)
    current = cloudfront(store.profile, "get-distribution-config", id=distribution)
    config = current["DistributionConfig"]
    verify_origin(config, store.bucket, hostname)
    pages = ("compatibility.html", "index.html")
    checksums = {entry["file"]: entry["sha256"] for entry in entries}
    for key in pages:
        head = store.head(key)
        if head and head.get("Metadata", {}).get("site") != SITE_OWNER:
            raise ValueError(f"Existing object is not owned by this website publisher: {key}")

    def update(key):
        return store.update(directory / key, key, checksums[key])

    # Publish assets and evidence first so the matrix can link to them as soon as it changes.
    with ThreadPoolExecutor(max_workers=workers) as executor:
        objects = list(executor.map(update, (key for key in checksums if key not in pages)))
    matrix, root = map(update, pages)
    objects.extend((matrix, root))
    if config.get("DefaultRootObject") != "index.html":
        config["DefaultRootObject"] = "index.html"
        with tempfile.TemporaryDirectory(prefix="vault-site-") as temporary:
            config_path = Path(temporary) / "cloudfront.json"
            config_path.write_text(json.dumps(config))
            cloudfront(store.profile, "update-distribution", id=distribution, if_match=current["ETag"],
                       distribution_config="file://" + str(config_path))
    paths = ["/", *("/" + key for key in checksums if key in TOP_LEVEL_FILES),
             *("/" + directory + "/*" for directory in EVIDENCE_SUFFIXES)]
    invalidation = cloudfront(store.profile, "create-invalidation", distribution_id=distribution,
                             invalidation_batch=json.dumps({"Paths": {"Quantity": len(paths), "Items": paths},
                                                            "CallerReference": "compatibility-" + uuid.uuid4().hex}))
    return {"url": "https://" + hostname + "/", "compatibility_url": "https://" + hostname + "/compatibility.html",
            "site_sha256": fingerprint, "objects": objects,
            "root_version": root["version_id"], "root_sha256": root["sha256"],
            "invalidation_id": invalidation["Invalidation"]["Id"], "status": "uploaded-awaiting-edge-verification"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--bucket", default=os.environ.get("DOTNET_VAULT_DEB_BUCKET"))
    parser.add_argument("--distribution", default=os.environ.get("DOTNET_VAULT_DISTRIBUTION_ID"))
    parser.add_argument("--profile", default="fis-vault")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--receipt", type=Path, required=True, help="New ignored local receipt path")
    args = parser.parse_args()
    if not args.distribution or args.receipt.exists():
        parser.error("Specify a distribution and a new receipt path")
    store = WebsiteBucket(args.bucket, args.profile, args.region)
    result = publish(args.directory, store, args.distribution)
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ("url", "compatibility_url", "status")}))


if __name__ == "__main__":
    main()

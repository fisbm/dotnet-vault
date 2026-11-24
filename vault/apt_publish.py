"""Verify and publish a reviewed, signed repository from repo-multi."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import datetime as dt
import email.utils
import fnmatch
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import uuid
from urllib.parse import quote
from urllib.request import urlopen

from .acquisition import S3Error, SourceBucket
from .catalog import digest
from .repository import control_fields
from .website_publish import cloudfront, verify_origin

HOSTNAME = "dotnet-vault.fis.bm"
PRODUCTION_KEY = "BC6B9EC6E41B46D8E3999E7BE55536702A9523FC"
KEYRING = "dotnet-vault-archive-keyring"
OWNER = "dotnet-vault-apt-v1"


def check_destination(prefix, fingerprint):
    if prefix == "apt" and fingerprint == PRODUCTION_KEY:
        return
    if re.fullmatch(r"apt-rehearsal/[a-z0-9][a-z0-9-]{0,39}", prefix) and fingerprint != PRODUCTION_KEY:
        return
    raise ValueError("Use the production key at apt or a disposable key at apt-rehearsal/RUN")


@dataclass(frozen=True)
class AptObject:
    path: Path
    size: int
    sha256: str
    phase: int

    @property
    def checksum(self):
        return base64.b64encode(bytes.fromhex(self.sha256)).decode("ascii")


def release_indexes(release):
    tables = {}
    entries = None
    for line in release.splitlines():
        if line in ("SHA256:", "SHA512:"):
            algorithm = line[:-1]
            entries = tables.setdefault(algorithm, {})
        elif entries is not None and line.startswith(" "):
            checksum, size, path = line.split()
            if path in entries or not re.fullmatch(
                r"[0-9a-f]{" + str(int(algorithm[3:]) // 4) + r"}", checksum
            ):
                raise ValueError(f"Invalid {algorithm} entry in Release: {path}")
            entries[path] = int(size), checksum
        else:
            entries = None
    return tables


def review(root, fingerprint, *, current=True):
    """Derive the entire upload allowlist from signatures and signed index rows."""
    root = Path(root).absolute()
    if any(path.is_symlink() for path in (root, *root.parents, *root.rglob("*"))):
        raise ValueError("APT publication refuses symlinks")
    binary = root / (KEYRING + ".gpg")
    armored = root / (KEYRING + ".asc")
    keys = subprocess.check_output(["gpg", "--batch", "--no-options", "--with-colons",
                                    "--show-keys", str(binary)], text=True, stderr=subprocess.PIPE)
    fingerprints = [line.split(":")[9] for line in keys.splitlines() if line.startswith("fpr:")]
    primary = [line for line in keys.splitlines() if line.startswith(("pub:", "sec:", "ssb:"))]
    if len(primary) != 1 or not primary[0].startswith("pub:") or fingerprints[0] != fingerprint:
        raise ValueError("Expected only the pinned public signing identity")
    if (not re.fullmatch(rb"-----BEGIN PGP PUBLIC KEY BLOCK-----\n[\nA-Za-z0-9+/=]+"
                         rb"-----END PGP PUBLIC KEY BLOCK-----\n", armored.read_bytes())
            or subprocess.check_output(["gpg", "--batch", "--no-options", "--dearmor", "--output", "-",
                                        str(armored)]) != binary.read_bytes()):
        raise ValueError("Public keyring encodings differ")

    objects, dates, inventory = {}, {}, {}

    def add(key, phase, expected=None):
        if key not in objects:
            path = root / key
            if not path.is_file():
                raise ValueError(f"Missing repository file: {key}")
            size = path.stat().st_size
            if size > 5 * 1024**3:
                raise ValueError(f"Repository file exceeds the single-PUT limit: {key}")
            objects[key] = AptObject(path, size, digest(path, "sha256"), phase)
            if expected and digest(path, "sha512") != expected[2]:
                raise ValueError(f"SHA-512 verification failed: {key}")
        obj = objects[key]
        if expected and (obj.size, obj.sha256) != expected[:2]:
            raise ValueError(f"Signed size or SHA-256 mismatch: {key}")
        if expected:
            if key in checksums and checksums[key] != expected:
                raise ValueError(f"Conflicting signed checksums: {key}")
            checksums[key] = expected
        return obj

    checksums = {}
    for keyring in (binary, armored):
        add(keyring.name, 0)
    for directory in sorted((root / "dists").iterdir()):
        suite = directory.name
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", suite) or not directory.is_dir():
            raise ValueError(f"Invalid suite directory: {suite}")
        base = directory.relative_to(root).as_posix()
        for name, phase in (("Release", 2), ("Release.gpg", 2), ("InRelease", 3)):
            add(f"{base}/{name}", phase)
        clear = subprocess.check_output(
            ["gpgv", "--keyring", str(binary), "--output", "-", str(directory / "InRelease")],
            stderr=subprocess.PIPE,
        )
        if clear != (directory / "Release").read_bytes():
            raise ValueError(f"Signed Release headers differ: {suite}")
        subprocess.run(["gpgv", "--keyring", str(binary), str(directory / "Release.gpg"),
                        str(directory / "Release")], capture_output=True, check=True)
        fields = control_fields(clear.decode())
        date = email.utils.parsedate_to_datetime(fields["Date"])
        until = email.utils.parsedate_to_datetime(fields["Valid-Until"])
        if date >= until or (current and not date <= dt.datetime.now(dt.UTC) < until):
            raise ValueError(f"Release date or expiry is invalid: {suite}")
        if (fields.get("Suite"), fields.get("Codename"), fields.get("Components"),
                fields.get("Acquire-By-Hash")) != ("dotnet-vault", suite, "main", "yes"):
            raise ValueError(f"Unexpected Release headers: {suite}")
        dates[suite] = date
        arches = fields["Architectures"].split()
        if not arches or set(arches) - {"amd64", "arm64", "armhf", "i386"}:
            raise ValueError(f"Invalid architecture list: {suite}")
        tables = release_indexes(clear.decode())
        names = {f"main/binary-{arch}/Packages{suffix}" for arch in arches for suffix in ("", ".gz")}
        if set(tables) != {"SHA256", "SHA512"} or any(set(table) != names for table in tables.values()):
            raise ValueError(f"Unexpected signed index paths: {suite}")
        for name in sorted(names):
            size, sha256 = tables["SHA256"][name]
            sha512_size, sha512 = tables["SHA512"][name]
            if size != sha512_size:
                raise ValueError(f"Conflicting signed index sizes: {name}")
            key = f"{base}/{name}"
            expected = size, sha256, sha512
            obj = add(key, 1, expected)
            parent = key.rsplit("/", 1)[0]
            add(f"{parent}/by-hash/SHA256/{sha256}", 0, expected)
            add(f"{parent}/by-hash/SHA512/{sha512}", 0, expected)
            if name.endswith(".gz"):
                if gzip.decompress(obj.path.read_bytes()) != obj.path.with_suffix("").read_bytes():
                    raise ValueError(f"Compressed index differs: {key}")
                continue
            packages = set()
            for stanza in obj.path.read_text().strip().split("\n\n"):
                fields = control_fields(stanza)
                package, version, arch = (fields[k] for k in ("Package", "Version", "Architecture"))
                filename = f"pool/main/{package}/{package}_{version}_{arch}.deb"
                if (not re.fullmatch(r"pool/main/[a-z0-9.+-]+/[a-z0-9.+-]+_[a-zA-Z0-9.+~:-]+_[a-z0-9]+\.deb", filename)
                        or fields["Filename"] != filename or filename in packages):
                    raise ValueError(f"Invalid or duplicate signed package path: {filename}")
                add(filename, 0, (int(fields["Size"]), fields["SHA256"], fields["SHA512"]))
                packages.add(filename)
            inventory[key] = {name: objects[name].sha256 for name in packages}
    if not dates:
        raise ValueError("Repository has no signed suites")
    return objects, dates, inventory


def plan(directory, fingerprint, previous=None):
    next_objects, dates, inventory = review(directory, fingerprint)
    if previous is None:
        return next_objects, {}
    old_objects, old_dates, old_inventory = review(previous, fingerprint, current=False)
    for index, packages in old_inventory.items():
        missing = packages.items() - inventory.get(index, {}).items()
        if missing:
            raise ValueError(f"Previously published package bytes are missing or changed in {index}: {sorted(missing)}")
    for suite, date in old_dates.items():
        key = f"dists/{suite}/InRelease"
        if next_objects[key].sha256 != old_objects[key].sha256 and dates[suite] <= date:
            raise ValueError(f"Replacement Release date must advance: {suite}")
    return next_objects, old_objects


def matches(head, obj):
    return bool(head and head.get("ChecksumSHA256") == obj.checksum and
                head.get("ContentLength") == obj.size and head.get("ServerSideEncryption") == "AES256" and
                head.get("VersionId") not in (None, "", "null") and
                head.get("Metadata", {}).get("publisher") == OWNER)


def upload(store, prefix, objects, previous, workers=6):
    """Deploy a single reviewed transition. Serialize distinct releases per prefix."""
    if store.call("get-bucket-versioning").get("Status") != "Enabled":
        raise ValueError("APT publication requires S3 bucket versioning")
    with ThreadPoolExecutor(max_workers=workers) as executor:
        keys = sorted(objects, key=lambda key: (objects[key].phase, key))

        def head_for(key):
            return store.head(f"{prefix}/{key}")

        retained = sorted(previous.keys() - objects.keys())
        for key, head in zip(retained, executor.map(head_for, retained)):
            if previous[key].phase != 0 or not matches(head, previous[key]):
                raise ValueError(f"Previously published object is missing or different: {key}")

        # Check all current mutable keys before writes. The previous release or
        # this exact candidate can be present after a partial run.
        heads = dict(zip(keys, executor.map(head_for, keys)))
        for key, obj in objects.items():
            head = heads[key]
            if matches(head, obj):
                continue
            old = previous.get(key)
            if head is not None or old is not None:
                if not (obj.phase and old and matches(head, old)):
                    raise ValueError(f"Remote object differs from the reviewed transition: {key}")

        def put(key):
            obj, head = objects[key], heads[key]
            full_key = f"{prefix}/{key}"
            if not matches(head, obj):
                condition = {"if_match": head["ETag"]} if head else {"if_none_match": "*"}
                try:
                    store.call("put-object", key=full_key, body=obj.path, **condition,
                               checksum_algorithm="SHA256", checksum_sha256=obj.checksum,
                               server_side_encryption="AES256", metadata=f"publisher={OWNER}",
                               cache_control=("public, max-age=31536000, immutable" if obj.phase == 0
                                              else "public, max-age=30, must-revalidate"),
                               content_type="application/octet-stream")
                except S3Error as error:
                    if error.code not in ("409", "412", "ConditionalRequestConflict", "PreconditionFailed"):
                        raise
                head = head_for(key)
            if not matches(head, obj):
                raise ValueError(f"APT object verification failed: {key}")
            return {"key": full_key, "sha256": obj.sha256, "bytes": obj.size, "version_id": head["VersionId"]}

        # Fully verify the preceding phase before starting any worker in the next one.
        return [entry for phase in range(4)
                for entry in executor.map(put, (key for key in keys if objects[key].phase == phase))]


def verify_distribution(store, distribution, prefix, objects):
    config = cloudfront(store.profile, "get-distribution-config", id=distribution)["DistributionConfig"]
    verify_origin(config, store.bucket, HOSTNAME)
    paths = [behavior["PathPattern"].lstrip("/") for behavior in config.get("CacheBehaviors", {}).get("Items", [])]
    if any(fnmatch.fnmatchcase(f"{prefix}/{key}", path) for path in paths for key in objects):
        raise ValueError("Review the custom CloudFront behaviors for this repository prefix first")


def invalidate(store, distribution, prefix):
    batch = {"Paths": {"Quantity": 1, "Items": [f"/{prefix}/*"]},
             "CallerReference": "apt-" + uuid.uuid4().hex}
    return cloudfront(store.profile, "create-invalidation", distribution_id=distribution,
                      invalidation_batch=json.dumps(batch))["Invalidation"]["Id"]


def verify_edge(url, objects):
    def verify(key):
        with urlopen(f"{url}/{quote(key, safe='/')}", timeout=30) as response:
            actual = hashlib.file_digest(response, "sha256").hexdigest()
        if actual != objects[key].sha256:
            raise ValueError(f"HTTPS checksum differs: {key}")
        return key

    with ThreadPoolExecutor(max_workers=6) as executor:
        return list(executor.map(verify, sorted(objects)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--previous", type=Path, help="Reviewed directory for the preceding release")
    parser.add_argument("--fingerprint", required=True)
    parser.add_argument("--prefix", required=True, help="apt or apt-rehearsal/RUN")
    parser.add_argument("--bucket", default=os.environ.get("DOTNET_VAULT_DEB_BUCKET"))
    parser.add_argument("--distribution", default=os.environ.get("DOTNET_VAULT_DISTRIBUTION_ID"))
    parser.add_argument("--profile", default=os.environ.get("AWS_PROFILE"))
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--receipt", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Upload and invalidate.")
    mode.add_argument("--verify-https", action="store_true", help="Read back public keys and indexes over HTTPS.")
    args = parser.parse_args()
    fingerprint = args.fingerprint.upper()
    if not re.fullmatch(r"[A-F0-9]{40}|[A-F0-9]{64}", fingerprint):
        parser.error("Use the full signing-key fingerprint")
    try:
        check_destination(args.prefix, fingerprint)
    except ValueError as error:
        parser.error(str(error))
    if args.receipt.exists() or not args.receipt.parent.is_dir():
        parser.error("Use a new receipt path in an existing directory")
    if args.apply and not all((args.bucket, args.profile, args.distribution)):
        parser.error("Set the repository bucket, AWS profile and CloudFront distribution")
    try:
        objects, previous = plan(args.directory, fingerprint, args.previous)
        receipt = {"url": f"https://{HOSTNAME}/{args.prefix}", "fingerprint": fingerprint,
                   "status": "reviewed",
                   "objects": [{"key": f"{args.prefix}/{key}", "bytes": obj.size, "sha256": obj.sha256,
                                "phase": obj.phase}
                               for key, obj in sorted(objects.items(), key=lambda pair: (pair[1].phase, pair[0]))]}
        if args.apply:
            store = SourceBucket(args.bucket, args.profile, args.region)
            verify_distribution(store, args.distribution, args.prefix, objects)
            receipt["objects"] = upload(store, args.prefix, objects, previous)
            receipt["invalidation_id"] = invalidate(store, args.distribution, args.prefix)
            receipt["status"] = "uploaded-awaiting-edge-verification"
        elif args.verify_https:
            metadata = {key: obj for key, obj in objects.items() if not key.startswith("pool/")}
            receipt["verified_https"] = verify_edge(receipt["url"], metadata)
            receipt["status"] = "metadata-verified-over-https"
        with args.receipt.open("x") as stream:
            json.dump(receipt, stream, indent=2)
            stream.write("\n")
    except S3Error as error:
        parser.exit(1, f"Repository S3 operation failed ({error.code or 'see AWS CLI configuration'})\n")
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        if isinstance(error, subprocess.CalledProcessError):
            parser.exit(1, f"{Path(error.cmd[0]).name} failed during repository verification or deployment\n")
        parser.exit(1, f"{error}\n")
    print(f"{receipt['status']} {len(objects)} objects")


if __name__ == "__main__":
    main()

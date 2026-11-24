"""Private source preparation, separate from offline package construction."""
import os
from pathlib import Path
import re
import subprocess

from .catalog import digest
from .policy import archive_integrity


SOURCE_ROOT = Path("source")


def private_source_root(root=SOURCE_ROOT):
    root = Path(root).absolute()
    if any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError("Source directory must not use symlinks")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    return root


def source_archives(root=SOURCE_ROOT):
    root = private_source_root(root)
    directory = root / "verified" / "sha512"
    for part in (root / "verified", directory):
        if part.is_symlink():
            raise ValueError("Source archive directory must not use symlinks")
        part.mkdir(mode=0o700, exist_ok=True)
    return directory


def local_archive(artifact, root=SOURCE_ROOT):
    integrity = archive_integrity(artifact)
    sha = integrity['sha512']
    if integrity['basis'] == 'operator-accepted':
        path = private_source_root(root) / 'accepted' / 'sha512' / (sha + '.tar.gz')
        if any(p.is_symlink() for p in path.parents):
            raise ValueError('Accepted source directory must not use symlinks')
    else:
        path = source_archives(root) / (sha + ".tar.gz")
    if path.is_symlink():
        raise ValueError("Source archive must not be a symlink")
    if not path.is_file():
        raise ValueError(f"Missing source archive: {path}. Run prepare-source first; builds never download.")
    if digest(path) != sha:
        raise ValueError(f"Source archive hash mismatch: {path}")
    return path


def prepare_source(bucket, profile, region, catalog, root=SOURCE_ROOT):
    # A bucket name, never an S3 URI, prefix, endpoint or CLI option.
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
        raise ValueError("Specify the private source bucket name")
    root = private_source_root(root)
    # Do not allow a local symlink to redirect a download outside this tree.
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("Source tree must not contain symlinks")
        path.chmod(0o700 if path.is_dir() else 0o600)
    old_umask = os.umask(0o077)
    try:
        subprocess.run([
            "aws", "--profile", profile, "--region", region,
            "s3", "sync", f"s3://{bucket}/", str(root),
            "--checksum-mode", "ENABLED", "--no-progress", "--only-show-errors",
        ], check=True)
    finally:
        os.umask(old_umask)
    known = {a.get("sha512") for row in catalog["products"] for a in row["artifacts"]}
    verified = 0
    catalog_matches = 0
    for path in sorted(source_archives(root).iterdir()):
        sha = path.name.removesuffix(".tar.gz")
        if not path.name.endswith(".tar.gz"):
            raise ValueError(f"Unexpected file in verified archives: {path.name}")
        local_archive({"sha512": sha}, root)
        verified += 1
        catalog_matches += sha in known
    # Historical archives may no longer be selected by the current catalog.
    # A filename hash checks storage integrity; only catalog evidence admits builds.
    return {"integrity_checked_archives": verified, "current_catalog_matches": catalog_matches,
            "source": str(root)}

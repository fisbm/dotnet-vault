#!/usr/bin/env python3
"""Exercise S3 publication and real HTTPS APT downloads using harmless fixture packages."""
import argparse
import datetime as dt
import email.utils
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from unittest.mock import patch
from urllib.request import urlopen

from vault.acquisition import SourceBucket
from vault.apt_publish import (HOSTNAME, KEYRING, check_destination, invalidate, plan, upload,
                               verify_distribution, verify_edge)
from vault.catalog import write_json
from vault.repository import build_repository, control_fields
from vault.website_publish import cloudfront

SUITE = "debian13"
PACKAGE = "dotnet-integration"
VERSIONS = ("0.0.1-1+dotnet-vault+debian13", "0.0.2-1+dotnet-vault+debian13")
INRELEASE = f"dists/{SUITE}/InRelease"


def run(*command, **options):
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options)
    if result.returncode:
        raise RuntimeError(f"{command[0]} failed\n{result.stderr.decode(errors='replace')}")
    return result.stdout


def fixtures(output):
    packages = []
    for revision, version in enumerate(VERSIONS, start=1):
        root = output / f"fixture-{revision}"
        (root / "DEBIAN").mkdir(parents=True)
        (root / "DEBIAN/control").write_text(
            f"Package: {PACKAGE}\nVersion: {version}\nArchitecture: amd64\n"
            "Maintainer: Vault Rehearsal <rehearsal@example.invalid>\n"
            "Description: Disposable Dotnet Vault publication fixture\n"
            f"X-Dotnet-Vault-Status: candidate\nX-Dotnet-Vault-Target: {SUITE}\n"
            "X-Dotnet-Vault-Layout: shared-v1\n"
        )
        marker = root / "usr/share/doc/dotnet-vault-rehearsal/revision"
        marker.parent.mkdir(parents=True)
        marker.write_text(f"{version}\n")
        package = output / f"fixture-{revision}.deb"
        run("dpkg-deb", "--root-owner-group", "--build", str(root), str(package))
        packages.append(package)

    with tempfile.TemporaryDirectory(prefix="vault-apt-key-") as key_home, patch.dict(
        os.environ, {"GNUPGHOME": key_home}
    ):
        try:
            run("gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase", "",
                "--quick-generate-key", "Vault Rehearsal <rehearsal@example.invalid>", "rsa2048", "sign", "7d")
            keys = run("gpg", "--batch", "--with-colons", "--list-secret-keys").decode()
            fingerprint = next(line.split(":")[9] for line in keys.splitlines() if line.startswith("fpr:"))
            first = build_repository(packages[:1], output / "release-1", SUITE, fingerprint, valid_days=1)
            time.sleep(1.1)
            second = build_repository(packages, output / "release-2", SUITE, fingerprint, valid_days=1)
            pruned = build_repository(packages[1:], output / "missing-old-version", SUITE, fingerprint, valid_days=1)
            time.sleep(1.1)
            renewal = build_repository(packages, output / "renewal", SUITE, fingerprint, valid_days=5)
        finally:
            run("gpgconf", "--kill", "gpg-agent")
    return fingerprint, first, second, renewal, pruned


def fetch(url, key=None, sha256=None):
    with urlopen(url, timeout=20) as response:
        content = response.read()
    if sha256 and hashlib.sha256(content).hexdigest() != sha256:
        raise ValueError(f"HTTPS checksum differs: {key}")
    return content


def wait_for_edge(store, distribution, prefix):
    invalidation = invalidate(store, distribution, prefix)
    deadline = time.monotonic() + 180
    while cloudfront(store.profile, "get-invalidation", distribution_id=distribution,
                     id=invalidation)["Invalidation"]["Status"] != "Completed":
        if time.monotonic() > deadline:
            raise TimeoutError("CloudFront invalidation has not completed")
        time.sleep(3)
    return invalidation


def verify_apt(output, url, objects, versions, label):
    release = fetch(f"{url}/{INRELEASE}", INRELEASE, objects[INRELEASE].sha256)
    for format_, suffix in (("legacy", "gpg"), ("modern", "asc")):
        root = output / f"client-{label}-{format_}"
        for directory in ("lists/partial", "cache/archives/partial", "sources", "trusted", "preferences"):
            (root / directory).mkdir(parents=True)
        (root / "status").touch()
        conf = root / "apt.conf"
        conf.write_text('Dir::Etc::parts "-";\nDir::Etc::main "-";\n')
        name = f"{KEYRING}.{suffix}"
        key = root / name
        key.write_bytes(fetch(f"{url}/{name}", name, objects[name].sha256))
        if format_ == "legacy":
            source = root / "vault.list"
            source.write_text(f"deb [arch=amd64 signed-by={key}] {url} {SUITE} main\n")
        else:
            source = root / "vault.sources"
            source.write_text(f"Types: deb\nURIs: {url}\nSuites: {SUITE}\nComponents: main\n"
                              f"Architectures: amd64\nSigned-By: {key}\n")
        settings = {
            "Dir::Etc::sourcelist": source, "Dir::Etc::sourceparts": root / "sources",
            "Dir::Etc::trusted": root / "absent-key", "Dir::Etc::trustedparts": root / "trusted",
            "Dir::Etc::preferences": root / "absent-preferences", "Dir::Etc::preferencesparts": root / "preferences",
            "Dir::State::lists": root / "lists", "Dir::State::status": root / "status",
            "Dir::Cache": root / "cache", "APT::Architecture": "amd64", "Acquire::Languages": "none",
            "APT::Sandbox::User": os.getuid(), "APT::Update::Error-Mode": "any", "Debug::NoLocking": "true",
        }
        options = [value for key, setting in settings.items() for value in ("-o", f"{key}={setting}")]
        environment = dict(os.environ, APT_CONFIG=str(conf))
        log = run("apt-get", *options, "update", cwd=root, env=environment)
        cached, = (root / "lists").glob("*_InRelease")
        if cached.read_bytes() != release:
            raise ValueError(f"APT used a different signed release during {label}")
        listing = run("apt-cache", *options, "madison", PACKAGE, cwd=root, env=environment)
        present = {line.split("|")[1].strip() for line in listing.decode().splitlines()}
        if present != set(versions):
            raise ValueError(f"Unexpected APT versions during {label}: {present}")
        for version in versions:
            install = run("apt-get", *options, "-s", "install", f"{PACKAGE}={version}", cwd=root, env=environment)
            download = run("apt-get", *options, "download", f"{PACKAGE}={version}", cwd=root, env=environment)
            deb = f"{PACKAGE}_{version}_amd64.deb"
            expected = objects[f"pool/main/{PACKAGE}/{deb}"].sha256
            with (root / deb).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"APT downloaded the wrong package: {version}")
            log += listing + install + download
        (root / "verification.log").write_bytes(log)
    return hashlib.sha256(release).hexdigest()


def validity(directory):
    release = control_fields((directory / f"dists/{SUITE}/Release").read_text())
    return email.utils.parsedate_to_datetime(release["Valid-Until"])


def rehearse(output, store, distribution, prefix, reuse_fixtures=False):
    if reuse_fixtures:
        first, second, renewal, pruned = (
            output / name for name in ("release-1", "release-2", "renewal", "missing-old-version")
        )
        keys = run("gpg", "--no-options", "--batch", "--with-colons", "--show-keys",
                   str(first / (KEYRING + ".gpg"))).decode()
        fingerprint = next(line.split(":")[9] for line in keys.splitlines() if line.startswith("fpr:"))
    else:
        fingerprint, first, second, renewal, pruned = fixtures(output)
    check_destination(prefix, fingerprint)
    version1, initial = plan(first, fingerprint)
    version2, before = plan(second, fingerprint, first)
    renewed, after = plan(renewal, fingerprint, second)
    try:
        plan(pruned, fingerprint, first)
    except ValueError as error:
        if "Previously published package bytes" not in str(error):
            raise
    else:
        raise ValueError("Review allowed a published version to disappear")
    if validity(renewal) <= validity(second) or any(
        obj.sha256 != renewed[key].sha256 for key, obj in version2.items() if obj.phase <= 1
    ):
        raise ValueError("Renewal changed package/index bytes or failed to extend validity")

    verify_distribution(store, distribution, prefix, renewed)
    url = f"https://{HOSTNAME}/{prefix}"
    receipt = {"url": url, "started_at": dt.datetime.now(dt.UTC).isoformat(), "fingerprint": fingerprint,
               "apt": run("apt-get", "--version").decode().splitlines()[0], "stages": {}}

    def record(label, **evidence):
        receipt["stages"][label] = evidence
        write_json(output / "receipt.json", receipt)
        print(f"Verified {label}", flush=True)

    uploaded = upload(store, prefix, version1, initial)
    invalidation = wait_for_edge(store, distribution, prefix)
    verify_edge(url, version1)
    verified = verify_apt(output, url, version1, VERSIONS[:1], "initial")
    record("initial", uploaded=uploaded, invalidation=invalidation, signed_release=verified)

    # Interrupt the next publication at the last PUT. New canonical indexes and
    # detached metadata are already exposed, so fresh clients need old by-hash indexes.
    call = store.call

    class Interrupted(RuntimeError):
        pass

    def interrupt(operation, **options):
        if operation == "put-object" and options["key"] == f"{prefix}/{INRELEASE}":
            raise Interrupted
        return call(operation, **options)

    with patch.object(store, "call", side_effect=interrupt):
        try:
            upload(store, prefix, version2, before)
        except Interrupted:
            pass
        else:
            raise ValueError("Rehearsal did not stop before InRelease")

    # Invalidate once at the interruption as well. This proves a fresh client
    # works using the old signature even after the edge reads the new indexes.
    invalidation = wait_for_edge(store, distribution, prefix)
    verify_edge(url, {key: obj for key, obj in version2.items() if key != INRELEASE})
    verified = verify_apt(output, url, version1, VERSIONS[:1], "interrupted")
    record("interrupted", invalidation=invalidation, signed_release=verified)

    uploaded = upload(store, prefix, version2, before)
    if upload(store, prefix, version2, before) != uploaded:
        raise ValueError("Reapplying the same transition created different object versions")
    invalidation = wait_for_edge(store, distribution, prefix)
    retained = {key: obj for key, obj in version1.items() if obj.phase == 0 and key not in version2}
    verify_edge(url, version2 | retained)
    verified = verify_apt(output, url, version2, VERSIONS, "resumed")
    record("resumed", uploaded=uploaded, invalidation=invalidation, signed_release=verified,
           retained_immutable=sorted(retained), idempotent=True, rejected_pruned_release=True)

    uploaded = upload(store, prefix, renewed, after)
    invalidation = wait_for_edge(store, distribution, prefix)
    verify_edge(url, renewed | retained)
    verified = verify_apt(output, url, renewed, VERSIONS, "renewed")
    record("renewed", uploaded=uploaded, invalidation=invalidation, signed_release=verified,
           previous_valid_until=validity(second).isoformat(), valid_until=validity(renewal).isoformat())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--run", required=True, help="Fresh run name under apt-rehearsal")
    parser.add_argument("--reuse-fixtures", action="store_true",
                        help="Reuse signed fixtures when retrying initial publication or verification")
    args = parser.parse_args()
    prefix = f"apt-rehearsal/{args.run}"
    check_destination(prefix, "")
    store = SourceBucket(os.environ["DOTNET_VAULT_DEB_BUCKET"], os.environ["AWS_PROFILE"])
    output = args.output.absolute()
    if not args.reuse_fixtures:
        output.mkdir(parents=True)
    rehearse(output, store, os.environ["DOTNET_VAULT_DISTRIBUTION_ID"], prefix, args.reuse_fixtures)


if __name__ == "__main__":
    main()

"""Build signed APT indexes and a versioned package pool for explicitly selected distro suites."""
import datetime as dt
import email.utils
import gzip
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .catalog import digest
from .policy import admitted

DEFAULT_VALID_DAYS = 1825
MAX_VALID_DAYS = 3650


def control_fields(text):
    result = {}
    for line in text.splitlines():
        if line and not line[0].isspace() and ":" in line:
            key, value = line.split(":", 1)
            result[key] = value.strip()
    return result


def build_repository(packages, output, suite, key, valid_days=DEFAULT_VALID_DAYS):
    return build_suite_repository({suite: packages}, output, key, valid_days)


def build_suite_repository(suites, output, key, valid_days=DEFAULT_VALID_DAYS):
    if not suites or any(not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", suite) or suite == "shared"
                         for suite in suites):
        raise ValueError("Invalid distro suite")
    if not re.fullmatch(r"[A-Fa-f0-9]{40}|[A-Fa-f0-9]{64}", key):
        raise ValueError("Use the full signing-key fingerprint")
    if not 1 <= valid_days <= MAX_VALID_DAYS:
        raise ValueError(f"valid-days must be between 1 and {MAX_VALID_DAYS}")
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("Use a new output directory to review before publishing")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vault-repo-", dir=output.parent) as temporary:
        root = Path(temporary) / "repo"
        root.mkdir()
        pool = {}
        distributions = [write_suite(root, suite, packages, pool, key, valid_days)
                         for suite, packages in sorted(suites.items())]
        public_key = subprocess.check_output(["gpg", "--batch", "--export", key])
        if not public_key:
            raise ValueError("Signing key could not be exported")
        keyring = root / "dotnet-vault-archive-keyring.gpg"
        keyring.write_bytes(public_key)
        armored_key = subprocess.check_output(["gpg", "--batch", "--armor", "--export", key])
        if not armored_key:
            raise ValueError("Armored signing key could not be exported")
        (root / "dotnet-vault-archive-keyring.asc").write_bytes(armored_key)
        for distribution in distributions:
            subprocess.run(["gpgv", "--keyring", str(keyring), str(distribution / "InRelease")],
                           check=True, stdout=subprocess.PIPE)
            subprocess.run(["gpgv", "--keyring", str(keyring), str(distribution / "Release.gpg"),
                            str(distribution / "Release")], check=True, stdout=subprocess.PIPE)
        root.rename(output)
    return output


def write_suite(root, suite, packages, pool, key, valid_days):
    packages = sorted(Path(p).resolve() for p in packages)
    if not packages:
        raise ValueError("No packages supplied")
    indexes = {}
    identities = set()
    versions = {}
    shared_revisions = set()
    metapackages = []
    components = []
    for package in packages:
        stanza = subprocess.check_output(["dpkg-deb", "--field", str(package)], text=True).strip()
        fields = control_fields(stanza)
        if fields.get("X-Dotnet-Vault-Status") != "candidate":
            raise ValueError(f"Not a vault candidate package: {package}")
        name, version, arch = (fields[k] for k in ("Package", "Version", "Architecture"))
        if not re.fullmatch(r"dotnet-integration|dotnet[0-9]+(?:\.[0-9]+)?(?:-feature)?|(?:dotnet-(?:sdk|runtime|runtime-deps|runtime-store|host|hostfxr|apphost-pack|targeting-pack|templates)|aspnetcore-(?:runtime|targeting-pack)|netstandard-targeting-pack)-[0-9]+\.[0-9]+(?:-feature)?", name):
            raise ValueError("Invalid vault package name")
        line = name.removesuffix("-feature").rsplit("-", 1)[-1]
        if re.fullmatch(r"dotnet[0-9]+(?:\.[0-9]+)?(?:-feature)?", name):
            line = fields.get("X-Dotnet-Vault-Metapackage", "")
            if not re.fullmatch(r"[0-9]+\.[0-9]+", line) or name.removesuffix("-feature") != "dotnet" + (line[:-2] if line.endswith(".0") else line):
                raise ValueError("Invalid metapackage release line")
            metapackages.append((fields, line))
        if not re.fullmatch(r"[a-zA-Z0-9.+~:-]+", version) or arch not in ("amd64", "arm64", "armhf", "i386", "all"):
            raise ValueError("Invalid package version or architecture")
        if fields.get("X-Dotnet-Vault-Layout") != "shared-v1":
            raise ValueError("Only shared-v1 layout packages may enter new snapshots")
        if name != "dotnet-integration" and not admitted(fields.get("X-Dotnet-Vault-Lifecycle"), line,
                        fields.get("X-Dotnet-Vault-Admission"), fields.get("X-Dotnet-Vault-EOL-Date")):
            raise ValueError("Official-upstream admission required")
        if fields.get("X-Dotnet-Vault-Component") == "split-v1":
            components.append(fields)
        target = fields.get("X-Dotnet-Vault-Target")
        if target == "shared":
            if (fields.get("X-Dotnet-Vault-Component") != "split-v1"
                    or name == "dotnet-integration" or name.startswith("dotnet-runtime-deps-")
                    or not re.fullmatch(r".+-[0-9]+\+dotnet-vault\+shared\.[0-9a-f]{24}", version)):
                raise ValueError("Only split payload components can use shared versions")
            revision = name, version.rsplit(".", 1)[0], arch
            if revision in shared_revisions:
                raise ValueError(f"Multiple shared payloads at the same revision in {suite}: {revision}")
            shared_revisions.add(revision)
        elif target != suite:
            raise ValueError("Suite must match the package distro target")
        identity = name, version, arch
        if identity in identities:
            raise ValueError(f"Duplicate package identity: {identity}")
        identities.add(identity)
        versions.setdefault((name, arch), set()).add(version)
        relative = Path("pool/main") / name / f"{name}_{version}_{arch}.deb"
        destination = root / relative
        if identity in pool:
            previous, size, sha256, sha512 = pool[identity]
            if package != previous and (package.stat().st_size != size or digest(package, "sha512") != sha512):
                raise ValueError(f"Conflicting pool package bytes: {identity}")
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(package, destination)
            size = destination.stat().st_size
            sha256, sha512 = digest(destination, "sha256"), digest(destination)
            pool[identity] = package, size, sha256, sha512
        indexes.setdefault(arch, []).append(stanza + "\n" +
            f"Filename: {relative.as_posix()}\nSize: {size}\nSHA256: {sha256}\nSHA512: {sha512}\n\n")
    if "dotnet-integration" not in {identity[0] for identity in identities}:
        raise ValueError("Include dotnet-integration in every shared-layout snapshot")
    for fields, line in metapackages:
        dependencies = fields.get("Depends", "").split(", ")
        if len(dependencies) not in (1, 2):
            raise ValueError("Metapackage must depend on its SDK and runtime")
        for product, dependency in zip(("sdk", "runtime"), dependencies):
            match = re.fullmatch(r"(dotnet-" + product + "-" + re.escape(line) + r"" + ("-feature" if product == "sdk" and fields["Package"].endswith("-feature") else "") + r") \(= ([a-zA-Z0-9.+~:-]+)\)", dependency)
            if not match or (match[1], match[2], fields["Architecture"]) not in identities:
                raise ValueError("Include the metapackage's exact SDK/runtime dependencies in the snapshot")
    for fields in components:
        for dependency in fields.get("Depends", "").split(", "):
            if not dependency.startswith(("dotnet-", "aspnetcore-", "netstandard-")):
                continue
            match = re.fullmatch(r"([a-z0-9.+-]+) \((>=|=) ([a-zA-Z0-9.+~:-]+)\)", dependency)
            if not match:
                raise ValueError("Invalid component dependency: " + dependency)
            name, operator, minimum = match.groups()
            candidates = versions.get((name, fields["Architecture"]), set()) | versions.get((name, "all"), set())
            if minimum not in candidates and not any(
                subprocess.run(["dpkg", "--compare-versions", candidate, operator, minimum],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
                for candidate in candidates
            ):
                raise ValueError("Missing component dependency in snapshot: " + dependency)
    common = indexes.pop("all", [])
    if not indexes:
        raise ValueError("A snapshot needs at least one architecture-specific payload")
    for stanzas in indexes.values():
        stanzas.extend(common)
    distribution = root / "dists" / suite
    for arch, stanzas in sorted(indexes.items()):
        directory = distribution / "main" / f"binary-{arch}"
        directory.mkdir(parents=True)
        data = "".join(stanzas).encode()
        (directory / "Packages").write_bytes(data)
        (directory / "Packages.gz").write_bytes(gzip.compress(data, mtime=0))
    files = sorted(p for p in distribution.rglob("*") if p.is_file())
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    release = ("Origin: Dotnet Vault\nLabel: Dotnet Vault\n" +
               f"Suite: dotnet-vault\nCodename: {suite}\n" +
               f"Date: {email.utils.format_datetime(now, usegmt=True)}\n" +
               f"Valid-Until: {email.utils.format_datetime(now + dt.timedelta(days=valid_days), usegmt=True)}\n" +
               f"Architectures: {' '.join(sorted(indexes))}\nComponents: main\n" +
               "Description: Microsoft upstream .NET toolchains\nAcquire-By-Hash: yes\n" +
               "NotAutomatic: yes\nButAutomaticUpgrades: yes\n")
    for algorithm in ("sha256", "sha512"):
        release += algorithm.upper() + ":\n"
        for file in files:
            checksum = digest(file, algorithm)
            by_hash = file.parent / "by-hash" / algorithm.upper() / checksum
            by_hash.parent.mkdir(parents=True, exist_ok=True)
            if not by_hash.exists():
                shutil.copyfile(file, by_hash)
            release += f" {checksum} {file.stat().st_size:16d} {file.relative_to(distribution).as_posix()}\n"
    release_path = distribution / "Release"
    release_path.write_text(release)
    sign_release(distribution, key)
    return distribution


def sign_release(distribution, key):
    release_path = distribution / "Release"
    base = ["gpg", "--batch", "--yes", "--local-user", key, "--digest-algo", "SHA256"]
    subprocess.run(base + ["--output", str(distribution / "InRelease"), "--clearsign", str(release_path)], check=True)
    subprocess.run(base + ["--armor", "--output", str(distribution / "Release.gpg"), "--detach-sign", str(release_path)], check=True)

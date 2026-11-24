"""Build shared-layout packages from checksum-verified upstream archives."""
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from .catalog import digest, write_json, version, debian_version
from .policy import admitted_row
from .repository import control_fields


COMPONENT_REVISION = "1"
SHARED_POOL_REVISION = "1"
INTEGRATION_REVISION = "1"


def package_version(upstream, revision, target):
    if not re.fullmatch(r"[0-9]+", revision) or not re.fullmatch(r"[a-z0-9][a-z0-9.]*", target):
        raise ValueError("Invalid package target/revision")
    return f"{upstream}-{revision}+dotnet-vault+{target}"


def field(value):
    if not isinstance(value, str) or not value or "\n" in value or "\r" in value:
        raise ValueError("Debian control fields must be nonempty single lines")
    return value


def build_deb(row, artifact, archive, target_name, target, output, maintainer, revision="4"):
    for value in (target_name, revision):
        if not re.fullmatch(r"[a-z0-9][a-z0-9.]*", value):
            raise ValueError(f"Invalid package version suffix: {value}")
    if not admitted_row(row):
        raise ValueError("Regenerate the catalog under the official-upstream admission policy")
    if row["product"] not in ("sdk", "runtime", "aspnetcore-runtime"):
        raise ValueError("Unknown product")
    if version(row["version"]) is None or row["line"] != ".".join(row["version"].split(".")[:2]):
        raise ValueError("Invalid product version/line")
    if row["line"] not in target["lines"].get(row["product"], []):
        raise ValueError(f"No dependency profile for {row['product']} {row['line']} on {target_name}")
    if artifact["rid"] not in target["rids"]:
        raise ValueError(f"RID {artifact['rid']} is not allowed on {target_name}")
    if row["line"] in target.get("excluded_lines_by_rid", {}).get(artifact["rid"], []):
        raise ValueError("This product line/RID has a known ABI incompatibility on the target")
    if artifact["architecture"] not in ("amd64", "arm64", "armhf"):
        raise ValueError("Unsupported Debian architecture")
    if not artifact.get("sha512") or digest(archive) != artifact["sha512"]:
        raise ValueError("Archive does not match upstream SHA-512")
    if target.get("status") != "candidate":
        raise ValueError("Only candidate profiles are implemented; promotion requires recorded distro tests")
    package = f"{'aspnetcore-runtime' if row['product'] == 'aspnetcore-runtime' else 'dotnet-' + row['product']}-{row['line']}"
    deb_version = package_version(debian_version(row['version']), revision, target_name)
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    destination = output / f"{package}_{deb_version}_{artifact['architecture']}.deb"
    if destination.exists():
        raise ValueError(f"Refusing to overwrite an existing package: {destination}")
    with tempfile.TemporaryDirectory(prefix="dotnet-vault-") as temporary:
        root = Path(temporary) / "root"
        prefix = Path("usr/lib/dotnet/.packages") / package
        payload = root / prefix
        payload.mkdir(parents=True)
        with tarfile.open(archive, "r:gz") as tar:
            # data filter rejects traversal, unsafe links and special device files.
            tar.extractall(payload, filter="data")
        executable = payload / "dotnet"
        if not executable.is_file() or not os.access(executable, os.X_OK):
            raise ValueError("Archive has no executable dotnet host at its root")
        notices = [p for p in payload.rglob("*") if p.is_file() and
                   ("license" in p.name.lower() or "thirdpartynotice" in p.name.lower())]
        if not notices:
            raise ValueError("Archive lacks license/notice files; review before redistribution")
        files = sorted(str(p.relative_to(payload)) for p in payload.rglob("*") if p.is_file() or p.is_symlink())
        if any(p.split('/')[0].startswith('.') or p.startswith('dotnet-vault-') for p in files):
            raise ValueError("Archive uses a reserved integration path")
        fxr = payload / "host/fxr"
        host_versions = [p.name for p in fxr.iterdir() if p.is_dir() and version(p.name)] if fxr.is_dir() else []
        if not host_versions:
            raise ValueError("Archive lacks a versioned host/fxr directory")
        for p in payload.rglob("*"):
            if p.is_symlink() and (not p.exists() or not p.resolve().is_relative_to(payload.resolve())):
                raise ValueError("Archive contains a broken or external symlink")
        manifest = {"package": package, "line": row["line"], "version": row["version"],
                    "host_version": max(host_versions, key=version), "architecture": artifact["architecture"],
                    "files": files}
        write_json(payload / ".manifest.json", manifest)
        documentation = root / "usr/share/doc" / package
        documentation.mkdir(parents=True)
        write_json(documentation / "provenance.json", {"release": row, "artifact": artifact,
                   "target": target_name, "profile": target, "archive_sha512": digest(archive)})
        (documentation / "copyright").write_text(
            "This package redistributes an unmodified upstream .NET binary distribution.\n"
            f"Source archive: {artifact['url']}\n"
            f"Upstream license and third-party notices are retained in /{prefix}/.\n"
            "The original files govern their respective components.\n"
        )
        control = root / "DEBIAN"
        control.mkdir()
        scripts = {
            "postinst": f'case "$1" in configure|abort-remove|abort-deconfigure) /usr/lib/dotnet-integration/layout register {package} ;; esac',
            "postrm": f'case "$1" in remove|purge|disappear) if [ -x /usr/lib/dotnet-integration/layout ]; then /usr/lib/dotnet-integration/layout unregister {package}; fi ;; esac',
        }
        for name, body in scripts.items():
            (control / name).write_text("#!/bin/sh\nset -eu\n" + body + "\n")
            (control / name).chmod(0o755)
        size = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
        fields = {
            "Package": package, "Version": deb_version, "Section": "devel", "Priority": "optional",
            "Architecture": artifact["architecture"], "Maintainer": field(maintainer),
            "Installed-Size": str((size + 1023) // 1024), "Depends": field(", ".join(["dotnet-integration (>= 1)"] + target["depends"])),
            "X-Dotnet-Vault-Target": target_name, "X-Dotnet-Vault-Status": "candidate",
            "X-Dotnet-Vault-Lifecycle": row["lifecycle"],
            "X-Dotnet-Vault-Layout": "shared-v1",
            "Description": f"Microsoft upstream .NET {row['product']} {row['version']}",
        }
        if row.get("admission"):
            fields["X-Dotnet-Vault-Admission"] = field(row["admission"])
            if row.get("eol_date"):
                fields["X-Dotnet-Vault-EOL-Date"] = field(row["eol_date"])
        (control / "control").write_text("".join(f"{k}: {v}\n" for k, v in fields.items()) +
            " Shared-layout upstream toolchain. Distro compatibility is pending validation.\n")
        # gzip remains readable by dpkg on the oldest target distributions.
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zgzip", "-z1", "--build", str(root), str(destination)],
                       check=True, stdout=subprocess.PIPE)
    return destination


def build_integration(target_name, target, lines, output, maintainer, revision=INTEGRATION_REVISION):
    """One shared owner of registration machinery; generated paths are journaled."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9.]*", target_name) or not re.fullmatch(r"[0-9]+", revision):
        raise ValueError("Invalid integration target/revision")
    if target.get("status") != "candidate":
        raise ValueError("Only candidate profiles are implemented")
    if not lines or any(not re.fullmatch(r"[0-9]+\.[0-9]+", line) for line in lines):
        raise ValueError("Explicit release lines are required for migration conflicts")
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    deb_version = package_version("1", revision, target_name)
    destination = output / ("dotnet-integration_" + deb_version + "_all.deb")
    if destination.exists():
        raise ValueError("Refusing to overwrite an existing package: " + str(destination))
    conflicts = {"dotnet-host", "dotnet-common"}
    with tempfile.TemporaryDirectory(prefix="dotnet-integration-") as temporary:
        root = Path(temporary)
        helper = root / "usr/lib/dotnet-integration/layout"
        helper.parent.mkdir(parents=True)
        shutil.copyfile(Path(__file__).parent / "data/layout.py", helper)
        helper.chmod(0o755)
        control = root / "DEBIAN"
        control.mkdir()
        fields = {"Package": "dotnet-integration", "Version": deb_version, "Architecture": "all",
                  "Section": "devel", "Priority": "optional", "Maintainer": field(maintainer),
                  "Depends": "python3 (>= 3.5), jq", "Conflicts": ", ".join(sorted(conflicts)),
                  "X-Dotnet-Vault-Target": target_name, "X-Dotnet-Vault-Status": "candidate",
                  "X-Dotnet-Vault-Layout": "shared-v1",
                  "Description": "Shared installation management for Microsoft upstream .NET packages"}
        (control / "control").write_text("".join(k + ": " + v + "\n" for k, v in fields.items()))
        (control / "postinst").write_text('#!/bin/sh\nset -eu\ncase "$1" in configure) /usr/lib/dotnet-integration/layout refresh ;; esac\n')
        # postrm must remain usable after dpkg has removed the installed helper.
        helper_code = helper.read_text()
        # Clean during removal, before dependencies can be removed. A later purge
        # with no state must succeed even when Python is no longer installed.
        (control / "postrm").write_text("#!/bin/sh\nset -eu\ncase \"$1\" in remove|purge|disappear)\n"
            "if [ -e /var/lib/dotnet-integration/state.json ]; then\npython3 - purge <<'DOTNET_LAYOUT_PY'\n"
            + helper_code + '\nDOTNET_LAYOUT_PY\nfi\n;; esac\n')
        for name in ("postinst", "postrm"):
            (control / name).chmod(0o755)
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zgzip", "-z1", "--build", str(root), str(destination)],
                       check=True, stdout=subprocess.PIPE)
    return destination


def build_metapackage(sdk, runtime, output, maintainer, revision=None, *, target=None):
    """Build a payload-free convenience package from an explicit pair of vault debs."""
    inputs = [control_fields(subprocess.check_output(
        ["dpkg-deb", "--field", str(path)], text=True)) for path in ((sdk, runtime) if runtime is not None else (sdk,))]
    sdk_fields = inputs[0]
    runtime_fields = inputs[1] if runtime is not None else None
    match = re.fullmatch(r"dotnet-sdk-([0-9]+\.[0-9]+)(-feature)?", sdk_fields.get("Package", ""))
    if not match or (runtime_fields is not None and runtime_fields.get("Package") != "dotnet-runtime-" + match[1]):
        raise ValueError("Metapackage requires SDK and runtime packages for the same release line")
    line = match[1]
    suffix = match[2] or ""
    for fields in inputs:
        if (fields.get("X-Dotnet-Vault-Status") != "candidate"
                or fields.get("X-Dotnet-Vault-Layout") != "shared-v1"
                or not admitted_row({"line": line, "admission": fields.get("X-Dotnet-Vault-Admission")})):
            raise ValueError("Metapackage inputs must be admitted shared-layout vault candidates")
    source_target, arch = sdk_fields.get("X-Dotnet-Vault-Target"), sdk_fields.get("Architecture")
    if source_target == "shared" and (not target or target == "shared"):
        raise ValueError("Specify the distro target for a shared SDK")
    if source_target != "shared" and target is not None and target != source_target:
        raise ValueError("Metapackage target must match the SDK")
    if not source_target or arch not in ("amd64", "arm64", "armhf") or any(
            fields.get("X-Dotnet-Vault-Target") != source_target or fields.get("Architecture") != arch
            for fields in inputs):
        raise ValueError("Metapackage inputs must have the same distro target and architecture")
    target = target or source_target
    if revision is None:
        revision = SHARED_POOL_REVISION if source_target == "shared" else "1"
    version_suffix = re.escape(source_target)
    if source_target == "shared":
        version_suffix += r"\.[0-9a-f]{24}"
    upstreams = []
    for fields in inputs:
        match = re.fullmatch(r"(.+)-[0-9]+\+dotnet-vault\+" + version_suffix, fields["Version"])
        if not match:
            raise ValueError("Rebuild metapackage inputs with branded vault versions")
        upstream = match[1]
        if version(upstream.replace("~", "-", 1)) is None or not upstream.startswith(line + "."):
            raise ValueError("Invalid upstream component version")
        upstreams.append(upstream)
    # Keep minor lines distinct (dotnet2.1); modern x.0 lines use dotnet10, etc.
    name = "dotnet" + (line[:-2] if line.endswith(".0") else line) + suffix
    deb_version = package_version("-".join(upstreams), revision, target)
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    destination = output / f"{name}_{deb_version}_{arch}.deb"
    if destination.exists():
        raise ValueError(f"Refusing to overwrite an existing package: {destination}")
    with tempfile.TemporaryDirectory(prefix="dotnet-meta-") as temporary:
        root = Path(temporary)
        control = root / "DEBIAN"
        control.mkdir()
        fields = {
            "Package": name, "Version": deb_version, "Architecture": arch,
            "Section": "metapackages", "Priority": "optional", "Installed-Size": "0",
            "Maintainer": field(maintainer),
            "Depends": ", ".join(f"{item['Package']} (= {item['Version']})" for item in inputs),
            "X-Dotnet-Vault-Target": target, "X-Dotnet-Vault-Status": "candidate",
            "X-Dotnet-Vault-Layout": "shared-v1", "X-Dotnet-Vault-Metapackage": line,
            "X-Dotnet-Vault-Admission": sdk_fields["X-Dotnet-Vault-Admission"],
            "X-Dotnet-Vault-Lifecycle": sdk_fields.get("X-Dotnet-Vault-Lifecycle", "unknown"),
            "Description": f"Microsoft upstream .NET {line} SDK and runtime",
        }
        (control / "control").write_text("".join(f"{k}: {field(v)}\n" for k, v in fields.items()))
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zgzip", "-z1", "--build", str(root), str(destination)],
                       check=True, stdout=subprocess.PIPE)
    return destination

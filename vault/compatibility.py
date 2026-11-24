"""Opt-in, local-package Docker compatibility experiments (no build or publication)."""
import argparse
import datetime as dt
import hashlib
import glob
import json
import platform
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = {"amd64": "linux/amd64", "arm64": "linux/arm64", "armhf": "linux/arm/v7"}
STAGES = ("apt", "install", "host", "template", "restore", "build", "run", "publish", "runtime-only", "purge")


def command(args, **kwargs):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, **kwargs).stdout


def plan(config):
    cases = []
    ids = set()
    for target in config["systems"]:
        for package in config["package_sets"]:
            if target["architecture"] != package["architecture"]:
                continue
            ident = target["id"] + "--" + package["id"]
            if not re.fullmatch(r"[a-zA-Z0-9_.-]+", ident) or ident in ids:
                raise ValueError("Case IDs must be unique, safe path components")
            ids.add(ident)
            if target["architecture"] not in PLATFORMS:
                raise ValueError("Unsupported architecture")
            if not re.fullmatch(r"\d+\.\d+", package["line"]):
                raise ValueError("Invalid release line")
            if not isinstance(package.get('aspnet_http_tls', False), bool):
                raise ValueError('aspnet_http_tls must be boolean')
            if package.get('aspnet_http_tls') and int(package['line'].split('.')[0]) < 6:
                raise ValueError('HTTP/TLS probe requires .NET 6 or newer')
            cases.append({"id": ident, "system": target, "packages": package})
    return cases


def upstream_sdk_version(version):
    match = re.fullmatch(r"(.+)-[0-9]+\+dotnet-vault\+[^ ]+", version)
    if not match:
        raise ValueError("Expected a dotnet-vault delivery version")
    return match[1].replace("~", "-")


def inventory(package, destination):
    paths = []
    for pattern in package["files"]:
        matches = sorted(glob.glob(pattern))
        if not matches:
            raise FileNotFoundError("No packages match " + pattern)
        paths.extend(Path(p).resolve() for p in matches)
    if package.get("track", "baseline") not in ("baseline", "feature"):
        raise ValueError("Invalid SDK track")
    records = []
    names = set()
    for path in sorted(set(paths)):
        fields = command(["dpkg-deb", "-f", str(path), "Package", "Version", "Architecture"])
        metadata = dict(line.split(": ", 1) for line in fields.strip().splitlines())
        name = metadata["Package"]
        if package.get("track", "baseline") == "baseline" and name.endswith("-feature"):
            continue
        if name in names:
            raise ValueError("Multiple versions of package " + name)
        names.add(name)
        if metadata["Architecture"] not in ("all", package["architecture"]):
            raise ValueError("Wrong package architecture: " + path.name)
        if destination.joinpath(path.name).exists():
            raise ValueError("Duplicate package filename")
        shutil.copyfile(path, destination / path.name)
        with (destination / path.name).open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        records.append({**metadata, "file": path.name, "sha256": digest})
    if package.get("track") == "feature" and "dotnet-sdk-" + package["line"] + "-feature" not in names:
        raise FileNotFoundError("No distinct feature SDK in package set")
    if "dotnet-integration" not in names or "dotnet-sdk-" + package["line"] not in names:
        raise ValueError("Include integration and baseline SDK packages")
    return records


def stages(log):
    result = {stage: "not-run" for stage in STAGES}
    for line in log.splitlines():
        match = re.fullmatch(r"VAULT_STAGE ([a-z-]+) (start|pass|skip)", line)
        if match and match[1] in result:
            result[match[1]] = "failed" if match[2] == "start" else ("not-applicable" if match[2] == "skip" else "pass")
    return result


def report(results, output):
    output.joinpath("results.json").write_text(json.dumps(results, indent=2) + "\n")
    lines = ["# Observed package compatibility", "",
             "Recorded compiler, console/native-library or opt-in HTTP/TLS scope only; not general support certification. "
             "Containers share the host kernel. Cross-target packages are experiments, not approved profiles.", "",
             "| OS / architecture | Package set | Scope | Result | " + " | ".join(STAGES) + " |",
             "|---|---|---|---|" + "---|" * len(STAGES)]
    for row in results:
        clean = lambda value: str(value).replace("|", "/").replace("\n", " ")
        lines.append("| " + " | ".join(map(clean, [row["system"]["id"], row["packages"]["id"],
                     row["scope"], row["status"], *[row.get("stages", {}).get(s, "not-run") for s in STAGES]])) + " |")
    output.joinpath("MATRIX.md").write_text("\n".join(lines) + "\n")


def run_case(case, output, timeout, image_manifest=None):
    row = {**case, "started": dt.datetime.now(dt.timezone.utc).isoformat(),
           "status": "infrastructure-error", "host_machine": platform.machine(),
           "host_kernel": platform.release(),
           "scope": "legacy-compiler" if case["packages"]["line"].startswith("1.") else "console-native-libraries"}
    if case['packages'].get('aspnet_http_tls'):
        row['scope'] += '+aspnet-http-tls12-tls13'
    directory = output / case["id"]
    directory.mkdir()
    name = "vault-compat-" + uuid.uuid4().hex
    created = False
    log = ""
    probe = directory / "probe"
    shutil.copytree(ROOT / "tests/compatibility", probe)
    row["probe_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in probe.iterdir() if p.is_file()}
    try:
        with tempfile.TemporaryDirectory(prefix="vault-compat-") as temp:
            packages = Path(temp)
            try:
                row["artifacts"] = inventory(case["packages"], packages)
            except FileNotFoundError as exc:
                row.update(status="missing-packages", error=str(exc))
                return row
            sdk_name = "dotnet-sdk-" + case["packages"]["line"] + ("-feature" if case["packages"].get("track") == "feature" else "")
            sdk_version = next(r["Version"] for r in row["artifacts"] if r["Package"] == sdk_name)
            row["expected_sdk"] = upstream_sdk_version(sdk_version)
            target = case["system"]
            from .container_images import load_image
            docker_platform = PLATFORMS[target["architecture"]]
            if image_manifest is None:
                raise ValueError("A frozen image manifest is required")
            info, image_record = load_image(image_manifest, target, timeout=timeout)
            row["preserved_image"] = image_record
            row["docker_server"] = json.loads(command(["docker", "info", "--format", "{{json .}}"] ))
            row["docker_server"] = {k: row["docker_server"].get(k) for k in ("Architecture", "KernelVersion", "OSType", "ServerVersion")}
            row["execution"] = "native" if row["docker_server"]["Architecture"] in {"amd64": ("x86_64", "amd64"), "arm64": ("aarch64", "arm64"), "armhf": ("armv7l",)}[target["architecture"]] else "emulated-or-cross-architecture"
            row["image"] = {k: info.get(k) for k in ("Id", "RepoDigests", "Architecture", "Os")}
            command(["docker", "create", "--name", name, "--platform", docker_platform,
                     "--memory", "4g", "--cpus", "2", "--pids-limit", "512",
                     "--mount", "type=bind,src=" + str(packages) + ",dst=/packages,readonly",
                     "--mount", "type=bind,src=" + str(probe.resolve()) + ",dst=/probe,readonly",
                     info["Id"], "sh", "/probe/probe.sh", case["packages"]["line"],
                     target.get("archive_suite", ""), target.get("archive_family", ""),
                     "online" if case["packages"].get("online_restore", False) else "offline", row["expected_sdk"],
                     'aspnet' if case['packages'].get('aspnet_http_tls') else 'console'])
            created = True
            try:
                log = command(["docker", "start", "-a", name], timeout=timeout)
            except subprocess.CalledProcessError as exc:
                log = exc.stdout or ""
            state = json.loads(command(["docker", "inspect", name]))[0]["State"]
            row["container_state"] = state
            row["stages"] = stages(log)
            row["status"] = "pass" if state["ExitCode"] == 0 and all(
                value in ("pass", "not-applicable") for value in row["stages"].values()) else "failed"
    except subprocess.TimeoutExpired:
        row["status"] = "timeout"
        if created:
            command(["docker", "kill", name])
            log = command(["docker", "logs", name])
        row["stages"] = stages(log)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        row["error"] = str(exc)
        log += getattr(exc, "stdout", "") or ""
    finally:
        if created:
            subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        directory.joinpath("probe.log").write_text(log)
        directory.joinpath("result.json").write_text(json.dumps(row, indent=2) + "\n")
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--image-manifest", type=Path, help="Frozen source/containers/evidence/<run>/manifest.json")
    parser.add_argument("--run", action="store_true", help="Execute; otherwise print the plan only")
    parser.add_argument("--case", action="append", help="Exact case ID; repeat to select multiple")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--timeout", type=int, default=1800, help="Seconds per image load/probe")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    cases = plan(json.loads(args.config.read_text()))
    if args.case:
        unknown = set(args.case) - {c["id"] for c in cases}
        if unknown:
            parser.error("Unknown cases: " + ", ".join(sorted(unknown)))
        cases = [c for c in cases if c["id"] in args.case]
    if not args.run:
        print(json.dumps(cases, indent=2))
        return 0
    if not args.image_manifest:
        parser.error("--run requires --image-manifest; acquire OS images first")
    output = args.output or Path("artifacts/compatibility") / (dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8])
    output.mkdir(parents=True, exist_ok=False)
    output.joinpath("plan.json").write_text(json.dumps(cases, indent=2) + "\n")
    results = []
    for case in cases:
        print("Testing " + case["id"], flush=True)
        results.append(run_case(case, output, args.timeout, args.image_manifest))
        report(results, output)
        print(results[-1]["status"], flush=True)
    print(output / "MATRIX.md")
    return 1 if any(r["status"] != "pass" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())

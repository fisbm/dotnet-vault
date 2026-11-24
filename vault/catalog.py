"""Select official product versions, independently of runtime channel numbering."""
import datetime as dt
import hashlib
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from .policy import ADMISSION, admitted_row

INDEX = "https://dotnetcli.blob.core.windows.net/dotnet/release-metadata/releases-index.json"
PRODUCTS = ("runtime", "sdk", "aspnetcore-runtime")
ARCHES = {"x64": "amd64", "arm64": "arm64", "arm": "armhf", "x86": "i386"}


def version(value):
    """SemVer ordering, including numeric preview identifiers and final > RC."""
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?", value)
    if not match:
        return None
    major, minor, patch = map(int, match.groups()[:3])
    pre = match.group(4)
    identifiers = tuple((0, int(p)) if p.isdigit() else (1, p) for p in pre.split('.')) if pre else ()
    return major, minor, patch, 0 if pre else 1, identifiers


def debian_version(value):
    if version(value) is None:
        raise ValueError("Invalid upstream version")
    return value.replace('-', '~', 1)


def digest(path, algorithm="sha512"):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def https_open(url):
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError(f"HTTPS required: {url}")
    response = urllib.request.urlopen(url, timeout=60)
    if urllib.parse.urlsplit(response.url).scheme != "https":
        response.close()
        raise ValueError("Refusing a redirect to unencrypted HTTP")
    return response


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def refresh(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with https_open(INDEX) as response:
        index = json.load(response)
    for channel in index["releases-index"]:
        name = channel["channel-version"]
        if not re.fullmatch(r"\d+\.\d+", name):
            raise ValueError(f"Invalid channel: {name}")
        with https_open(channel["releases.json"]) as response:
            document = json.load(response)
        write_json(directory / f"{name}.json", document)
    write_json(directory / "releases-index.json", index)


def linux_artifact(file):
    rid = file.get("rid", "")
    return (
        rid.startswith(("linux-", "debian-", "debian.", "ubuntu-", "ubuntu."))
        and "musl" not in rid and "bionic" not in rid
        and "-pack-" not in file.get("name", "")
        and file.get("url", "").endswith(".tar.gz")
    )


def build_catalog(directory, as_of):
    directory = Path(directory)
    dt.date.fromisoformat(as_of)
    index = json.loads((directory / "releases-index.json").read_text())
    # First select the actual latest product version (stable or prerelease), then its artifacts.
    # Never silently substitute an older version just because a RID disappeared.
    selected = {}
    sources = [{"url": INDEX, "sha256": digest(directory / "releases-index.json", "sha256")}]
    for channel in index["releases-index"]:
        name = channel["channel-version"]
        document_path = directory / f"{name}.json"
        document = json.loads(document_path.read_text())
        sources.append({"url": channel["releases.json"], "sha256": digest(document_path, "sha256")})
        for release in document["releases"]:
            if release["release-date"] > as_of or version(release["release-version"]) is None:
                continue
            for product in PRODUCTS:
                entries = (release.get("sdks") or []) if product == "sdk" else []
                entries = [release.get(product) or {}] + entries
                for entry in entries:
                    parsed = version(entry.get("version"))
                    if parsed is None:
                        continue
                    line = ".".join(map(str, parsed[:2]))
                    # SDK 1/2 predate the modern policy: preserve one historical
                    # selection. From SDK 3 onward retain latest patch in 1xx
                    # plus the newest distinct feature band, without RID fallback.
                    band = parsed[2] // 100 if product == "sdk" and parsed[0] >= 3 else None
                    key = product, line, band
                    previous = selected.get(key)
                    if previous and version(previous["version"]) > parsed:
                        continue
                    if previous is None or version(previous["version"]) < parsed:
                        selected[key] = {
                            "product": product, "line": line, "version": entry["version"],
                            "release_date": release["release-date"], "source_channels": [],
                            "artifacts": [], "compatibility": "unverified",
                        }
                    item = selected[key]
                    provenance = {"channel": name, "support_phase": channel.get("support-phase", "unknown"),
                                  "eol_date": channel.get("eol-date"), "metadata_url": channel["releases.json"]}
                    if provenance not in item["source_channels"]:
                        item["source_channels"].append(provenance)
                    for file in entry.get("files", []):
                        if not linux_artifact(file):
                            continue
                        sha = file.get("hash", "").lower()
                        artifact = {"rid": file["rid"], "name": file["name"], "url": file["url"],
                                    "upstream_hash": sha, "sha512": sha if re.fullmatch(r"[0-9a-f]{128}", sha) else None, "architecture": ARCHES.get(file["rid"].rsplit("-", 1)[-1])}
                        existing = next((a for a in item["artifacts"] if a["url"] == artifact["url"]), None)
                        if existing and existing != artifact:
                            raise ValueError(f"Conflicting metadata: {file['url']}")
                        if not existing:
                            item["artifacts"].append(artifact)
    rows = []
    sdk_lines = {}
    for (product, line, band), row in selected.items():
        if product == "sdk" and band is not None:
            sdk_lines.setdefault(line, {})[band] = row
        else:
            if product == "sdk":
                row.update(track="baseline", track_policy="historical-single")
            rows.append(row)
    for line, bands in sdk_lines.items():
        if 1 not in bands:
            raise ValueError(f"SDK {line} has no 1xx baseline; explicit policy review required")
        baseline = bands[1]
        baseline.update(track="baseline", feature_band=line + ".100", track_policy="1xx-and-latest")
        rows.append(baseline)
        newest = max(bands)
        if newest > 1:
            feature = bands[newest]
            feature.update(track="feature", feature_band=line + f".{newest * 100}", track_policy="1xx-and-latest")
            rows.append(feature)
    for row in rows:
        phases = {c.get("support_phase", "unknown") for c in row["source_channels"]}
        row["lifecycle"] = next(iter(phases)) if len(phases) == 1 else "mixed"
        ends = [c["eol_date"] for c in row["source_channels"] if c.get("eol_date")]
        row["eol_date"] = max(ends) if ends else None
        row["admission"] = ADMISSION
        row["release_type"] = "prerelease" if '-' in row["version"] else "stable"
        row["artifacts"].sort(key=lambda a: (a["rid"], a["name"]))
    rows.sort(key=lambda r: (r["product"], version(r["version"])))
    return {"schema_version": 5, "as_of": as_of,
            "selection": "latest runtime per line; SDK 1xx baseline and newest distinct feature band (SDK 1/2: historical single); previews and RCs included",
            "sources": sources, "products": rows, "excluded_products": []}


def select(catalog, product, line, rid, name=None, track="baseline"):
    row = next((r for r in catalog["products"] if r["product"] == product and r["line"] == line
                and (product != "sdk" or r.get("track", "baseline") == track)), None)
    if row is None:
        raise ValueError(f"No eligible {product} {line}; no official release available at the catalog date")
    if not admitted_row(row):
        raise ValueError("Regenerate the catalog under the official-upstream admission policy")
    matches = [a for a in row["artifacts"] if a["rid"] == rid and (name is None or a["name"] == name)]
    if len(matches) != 1:
        names = ", ".join(a["name"] for a in matches)
        raise ValueError(f"Expected one artifact for {product} {line} {rid}; found {len(matches)}. Use --name: {names}")
    return row, matches[0]


def fetch(artifact, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    sha = artifact["sha512"]
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{128}", sha):
        raise ValueError("No valid upstream SHA-512; artifact is cataloged but quarantined pending checksum research")
    path = directory / (sha + ".tar.gz")
    if path.is_symlink():
        raise ValueError("Source archive must not be a symlink")
    if path.exists():
        if digest(path) != sha:
            raise ValueError(f"Cached artifact hash mismatch: {path}")
        return path
    import tempfile
    import shutil
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            with https_open(artifact["url"]) as response:
                shutil.copyfileobj(response, stream)
            stream.flush()
            if digest(temporary) != sha:
                raise ValueError(f"Upstream artifact hash mismatch: {artifact['url']}")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return path


def report(catalog):
    lines = ["# Release inventory", "", f"Vault toolchains selected as of {catalog['as_of']} from Microsoft release metadata.", "",
             "Availability below means listed upstream; downloads and distro compatibility require separate verification.", "",
             "| Product | Line | Latest selected | glibc Linux artifacts | Missing SHA-512 | Lifecycle / admission |", "| --- | --- | --- | --- | --- | --- |"]
    for row in catalog["products"]:
        rids = ", ".join(sorted({a["rid"] for a in row["artifacts"]})) or "No Linux tarball listed"
        missing = sum(not a.get("sha512") for a in row["artifacts"])
        lines.append(f"| {row['product']} {row.get('track', '')} | {row['line']} | {row['version']} | {rids} | {missing} | {row['lifecycle']} / {row.get('admission', 'unknown')} |")
    if catalog.get("excluded_products"):
        lines += ["", "Excluded entries:"]
        for row in catalog["excluded_products"]:
            lines.append(f"- {row['product']} {row['line']} ({row['version']})")
    return "\n".join(lines) + "\n"

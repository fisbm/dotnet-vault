"""Export an explicit set of compatibility runs as a static public website."""
import argparse
import datetime as dt
import hashlib
import html
import json
from pathlib import Path
import re
import shutil

from .compatibility import STAGES, plan

# A wheel bundles the same files under vault/site_assets. A checkout reads site/
# directly so edits are picked up the next time the public site is exported.
ASSETS = Path(__file__).parent / "site_assets"
if not ASSETS.is_dir():
    ASSETS = Path(__file__).resolve().parents[1] / "site"
LABELS = {"pass": "Pass", "failed": "Fail", "missing-packages": "Missing packages",
          "infrastructure-error": "Infrastructure error", "timeout": "Timed out",
          "not-run": "Not tested", "not-applicable": "Not applicable"}


def escape(value):
    return html.escape(str(value), quote=True)


def redact(text, private_values=()):
    for value in sorted(private_values, key=len, reverse=True):
        if value:
            text = text.replace(value, "[redacted]")
    text = re.sub(r"-----BEGIN [^-\n]*(?:PRIVATE KEY|SECRET)[^-\n]*-----.*?-----END [^-\n]+-----", "[private material removed]", text, flags=re.S)
    text = re.sub(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b", "[redacted access key]", text)
    text = re.sub(r"\b\d{12}\b", "[redacted account identifier]", text)
    text = re.sub(r"s3://[^\s<>\"']+", "[private storage URL]", text)
    text = re.sub(r"/(?:home|Users)/[^\s<>\"']+", "[local path]", text)
    text = re.sub(r"(?im)^.*(?:authorization:|aws_secret_access_key|aws_session_token|password=|token=).*$", "[sensitive line removed]", text)
    return text


def page(title, body, prefix=""):
    home = title == "Home"
    description = ("Upstream .NET SDKs and runtimes packaged for Debian and Ubuntu."
                   if home else "Observed Debian and Ubuntu compatibility with reproducible test evidence.")
    home_current = ' aria-current="page"' if home else ''
    matrix_current = ' aria-current="page"' if title == "Compatibility" else ''
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta name="description" content="{description}">
  <title>{escape(title)} · Dotnet Vault</title>
  <link rel="icon" href="{prefix}favicon.ico">
  <link rel="stylesheet" href="{prefix}site.css">
  <script defer src="{prefix}site.js"></script>
</head>
<body>
<header class="site-header">
  <a href="/"{home_current}>Dotnet Vault</a>
  <nav aria-label="Main navigation">
    <a href="{prefix}compatibility.html"{matrix_current}>Compatibility</a>
  </nav>
</header>
<main>
{body.rstrip()}
</main>
<footer>Observed test evidence, not a general support guarantee. Packages preserve upstream lifecycle status.</footer>
</body>
</html>
'''


def badge(status, href=None):
    status = status if status in LABELS else "infrastructure-error"
    text = escape(LABELS[status])
    if href:
        return f'<a class="badge {status}" href="{escape(href)}">{text}</a>'
    return f'<span class="badge {status}">{text}</span>'


def explanation(row):
    status = row.get("status", "not-run")
    failed = [s for s, value in row.get("stages", {}).items() if value == "failed"]
    if status == "pass":
        return ("The recorded stages passed for these exact package bytes and this OS image. "
                "Legacy compiler checks have a narrower scope than modern console/native-library checks.")
    if status == "failed":
        stage = ", ".join(failed) or "container execution"
        return (f"The test stopped at {stage}. Later stages may not have run. "
                "An installation failure can be a distro-specific package dependency mismatch; "
                "it does not by itself establish that upstream .NET cannot run on this OS.")
    return {"not-run": "No result was supplied for this combination. It has not been marked as working or broken.",
            "missing-packages": "The required local package inputs were unavailable. No compatibility conclusion is possible.",
            "timeout": "The test exceeded its time limit. Review the log before attributing this to compatibility.",
            "infrastructure-error": "The test infrastructure could not complete the case. This is not an application compatibility verdict."}.get(status, "This combination is outside the configured test scope.")


def matrix_case_token(system_id, line, track, architecture):
    if system_id.endswith(f"-{architecture}"):
        # Preserve the URLs from the first full matrix. The r2 in this seed
        # is permanent and has no relationship to the package being exported.
        target = system_id.removesuffix("-amd64")
        seed = f"{system_id}--{target}-sdk{line}-r2-{track}"
    else:
        seed = json.dumps([system_id, architecture, line, track])
    return hashlib.sha256(seed.encode()).hexdigest()[:24]


def build_site(runs, output, config=None, private_values=()):
    output = Path(output)
    if output.exists():
        raise ValueError("Use a new output directory; published evidence is not overwritten")
    systems, packages, selected = {}, {}, {}
    presentation = {}
    published_sdks = {}
    experiments = []
    if config:
        data = json.loads(Path(config).read_text())
        plan(data)  # Validate configured case identifiers.
        presentation = data.get("site_package_sets", {})
        published_sdks = data.get("published_sdks", {})
        experiments = data.get("unverified_experiments", [])
        systems.update((s["id"], s) for s in data["systems"])
        packages.update((p["id"], p) for p in data["package_sets"])
    for run in runs:
        run = Path(run)
        for case in json.loads((run / "plan.json").read_text()):
            systems[case["system"]["id"]] = case["system"]
            packages[case["packages"]["id"]] = case["packages"]
        for row in json.loads((run / "results.json").read_text()):
            ident = row["id"]
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", ident):
                raise ValueError("Unsafe case ID")
            if ident != row["system"]["id"] + "--" + row["packages"]["id"]:
                raise ValueError("Case identity mismatch")
            systems[row["system"]["id"]] = row["system"]
            packages[row["packages"]["id"]] = row["packages"]
            if ident in selected and row.get("started", "") == selected[ident][0].get("started", ""):
                if row != selected[ident][0]:
                    raise ValueError("Conflicting results for the same case and timestamp")
            if ident not in selected or row.get("started", "") > selected[ident][0].get("started", ""):
                selected[ident] = (row, run)
    if not systems or not packages:
        raise ValueError("No configured combinations or results")
    for package_id, meta in presentation.items():
        if package_id not in packages or meta.get("target") not in systems:
            raise ValueError("Unknown package set or target in site presentation: " + package_id)
    if not isinstance(published_sdks, dict) or any(
        system not in systems or not isinstance(names, list) or any(
            not isinstance(name, str) or not re.fullmatch(r"dotnet-sdk-\d+\.\d+(?:-feature)?", name)
            for name in names
        )
        for system, names in published_sdks.items()
    ):
        raise ValueError("Expected published SDK package names by system ID")
    current = {}
    matrix_tokens = {}
    for package_id, meta in presentation.items():
        if not meta.get("current"):
            continue
        package = packages[package_id]
        system_id = meta["target"]
        key = (system_id, package["line"], package.get("track", "baseline"), package["architecture"])
        if key in current:
            raise ValueError("Ambiguous current package set for OS/SDK track")
        current[key] = package_id
        matrix_tokens[system_id, package_id] = matrix_case_token(*key)
    reserved_tokens = set(matrix_tokens.values())
    output.mkdir(parents=True)
    (output / "cases").mkdir()
    (output / "logs").mkdir()
    for name in ("site.css", "site.js", "install.sh", "dependency-handoff.webp", "favicon.ico"):
        shutil.copyfile(ASSETS / name, output / name)
    counts = {"pass": 0, "failed": 0, "other": 0, "not-run": 0}
    table = []
    public_rows = []
    for system_id, system in systems.items():
        cells = []
        for package_id, package in packages.items():
            if package["architecture"] != system["architecture"]:
                continue
            ident = system_id + "--" + package_id
            # An explicit package target defines the intended grid cell. Keep
            # actual cross-target experiments, but do not manufacture pages for
            # every foreign OS/package pairing that was never executed.
            if ident not in selected and package_id in presentation and presentation[package_id]['target'] != system_id:
                continue
            token = matrix_tokens.get((system_id, package_id))
            if token is None:
                token = hashlib.sha256(ident.encode()).hexdigest()[:24]
                if token in reserved_tokens:
                    token = hashlib.sha256(f"evidence:{ident}".encode()).hexdigest()[:24]
            row, run = selected.get(ident, ({"id": ident, "system": system, "packages": package,
                                           "status": "not-run", "stages": {}}, None))
            status = row.get("status", "infrastructure-error")
            if status not in LABELS:
                status = "infrastructure-error"
            counts[status if status in counts else "other"] += 1
            href = f"cases/{token}.html"
            cells.append(f'<td>{badge(status, href)}<small>{escape(row.get("started", "")[:10])}</small></td>')
            # Explicit public projection. Do not copy run directories or source storage.
            public = {"case": ident, "system": system_id, "package_set": package_id, "status": status,
                      "started": row.get("started"), "scope": row.get("scope", "Not executed"),
                      "execution": row.get("execution", "Not recorded"), "stages": row.get("stages", {}),
                      "image": row.get("image", {}), "expected_sdk": row.get("expected_sdk"),
                      "artifacts": row.get("artifacts", []), "probe_sha256": row.get("probe_sha256", {}),
                      "detail": href}
            public = json.loads(redact(json.dumps(public), private_values))
            public_rows.append(public)
            stages = '\n'.join(f'        <tr><th>{escape(stage)}</th><td>{badge(public["stages"].get(stage, "not-run"))}</td></tr>' for stage in STAGES)
            artifacts = '\n'.join(f'      <tr><th>{escape(a.get("Package", ""))}</th><td>{escape(a.get("Version", ""))}</td><td><code>{escape(a.get("sha256", ""))}</code></td></tr>' for a in public["artifacts"])
            details = f'''<p><a href="../compatibility.html">Back to compatibility</a></p>
<div class="eyebrow">Test evidence</div>
<h1>{escape(system_id)}</h1>
<p class="intro">{escape(package_id)}</p>
{badge(status)}
<div class="note">{escape(explanation(row))}</div>
<div class="detail-grid">
  <section class="panel">
    <h2>What was tested</h2>
    <dl>
'''
            for key, value in (("Scope", public["scope"]), ("Recorded at", public["started"] or "No run"), ("Execution", public["execution"]), ("Expected SDK", public["expected_sdk"] or "Not recorded"), ("Image ID", public["image"].get("Id", "Not recorded"))):
                details += f'      <dt>{escape(key)}</dt>\n      <dd>{escape(value)}</dd>\n'
            details += f'''    </dl>
  </section>
  <section class="panel">
    <h2>Stage results</h2>
    <table>
      <tbody>
{stages}
      </tbody>
    </table>
  </section>
</div>
<h2>Package evidence</h2>
'''
            if artifacts:
                details += f'''<div class="table-wrap">
  <table>
    <thead>
      <tr><th>Package</th><th>Version</th><th>SHA-256</th></tr>
    </thead>
    <tbody>
{artifacts}
    </tbody>
  </table>
</div>
'''
            else:
                details += '<p>No package inventory was recorded.</p>\n'
            if run:
                log_path = run / ident / "probe.log"
                if log_path.is_symlink():
                    raise ValueError("Log inputs must not be symlinks")
                log = redact(log_path.read_text(errors="replace") if log_path.exists() else "No probe log was recorded.", private_values)
                if row.get("error"):
                    log = redact(str(row["error"]), private_values) + "\n\n" + log
                if len(log.encode()) > 10 * 1024 * 1024:
                    raise ValueError("Log exceeds public export size limit")
                (output / "logs" / (token + ".txt")).write_text(log)
                details += (f'<h2>Execution log</h2>\n'
                            f'<p><a href="../logs/{token}.txt">Open plain-text log</a> · Local paths and configured private values are redacted.</p>\n'
                            f'<pre>{escape(log)}</pre>')
            else:
                details += '<h2>Execution log</h2>\n<p>No test was executed for this combination.</p>'
            (output / href).write_text(page(system_id + " / " + package_id, details, "../"))
        table.append(f'<tr data-search="{escape(system_id.lower())}"><th scope="row">{escape(system_id)}<small>{escape(system["image"])}</small></th>{"".join(cells)}</tr>')
    lookup = {(r["system"], r["package_set"]): r for r in public_rows}
    main_counts = {"pass": 0, "failed": 0, "other": 0, "not-run": 0, "unpublished": 0}

    def architecture_grid(architecture):
        columns = sorted({(p["line"], p.get("track", "baseline")) for p in packages.values()
                          if p["architecture"] == architecture},
                         key=lambda k: (tuple(int(n) for n in k[0].split('.')), k[1]))
        groups = {}
        for line, track in columns:
            groups.setdefault(line, []).append(track)
        starts = {i for i, col in enumerate(columns) if i == 0 or col[0] != columns[i - 1][0]}
        rows = []
        for system_id, system in systems.items():
            if system["architecture"] != architecture:
                continue
            cells = []
            for i, (line, track) in enumerate(columns):
                cell_attrs = f' data-dotnet-major="{escape(line.split(".", 1)[0])}"'
                if i in starts:
                    cell_attrs += ' class="group-start"'
                package_id = current.get((system_id, line, track, architecture))
                result = lookup.get((system_id, package_id))
                sdk_name = f"dotnet-sdk-{line}" + ("-feature" if track == "feature" else "")
                unpublished = system_id in published_sdks and sdk_name not in published_sdks[system_id]
                if unpublished and (result is None or result["status"] == "not-run"):
                    status = "unpublished"
                    cells.append(f'        <td{cell_attrs}><span class="meta" role="img" '
                                 'aria-label="No published SDK" title="No published SDK">—</span></td>')
                elif result:
                    status = result["status"]
                    cells.append(f'        <td{cell_attrs}>{badge(status, result["detail"])}'
                                 f'<small>{escape((result["started"] or "")[:10])}</small></td>')
                else:
                    status = "not-run"
                    cells.append(f'        <td{cell_attrs}><span class="badge not-run">'
                                 'Not tested</span><small>No matching package test supplied</small></td>')
                main_counts[status if status in main_counts else "other"] += 1
            rows.append(f'      <tr data-search="{escape(system_id.lower())}">\n'
                        f'        <th scope="row">{escape(system_id)}</th>\n'
                        + '\n'.join(cells) + '\n      </tr>')
        version_headers = '\n'.join(
            f'        <th class="version-group group-start" scope="colgroup" colspan="{len(tracks)}"'
            f' data-dotnet-major="{escape(line.split(".", 1)[0])}">.NET {escape(line)}</th>'
            for line, tracks in groups.items())
        track_headers = '\n'.join(
            f'        <th scope="col" class="{"group-start" if i in starts else ""}"'
            f' data-dotnet-major="{escape(line.split(".", 1)[0])}">'
            f'{escape(track.title())}<small>{escape(architecture)}</small></th>'
            for i, (line, track) in enumerate(columns))
        if not rows or not columns:
            return ""
        joined_rows = '\n'.join(rows)
        return f'''<div class="table-wrap">
  <table class="compatibility-grid">
    <thead>
      <tr>
        <th scope="col" rowspan="2">Operating system</th>
{version_headers}
      </tr>
      <tr>
{track_headers}
      </tr>
    </thead>
    <tbody>
{joined_rows}
    </tbody>
  </table>
</div>
<p class="meta" hidden>No results match these filters.</p>'''

    architecture_labels = {"amd64": "AMD64", "arm64": "ARM64", "armhf": "ARM32 (armhf)"}
    grids = {arch: grid for arch in architecture_labels if (grid := architecture_grid(arch))}
    major_versions = sorted({int(package["line"].split(".", 1)[0]) for package in packages.values()
                             if package["architecture"] in grids}, reverse=True)
    version_options = '\n'.join(
        f'        <option value="{major}">.NET {major}</option>' for major in major_versions)
    def evidence_list(historical):
        rows = []
        for result in public_rows:
            meta = presentation.get(result["package_set"], {})
            is_current = bool(meta.get("current"))
            if historical == is_current:
                continue
            if not historical and meta.get("target") == result["system"]:
                continue
            if not result["started"]:
                continue
            target = meta.get("target", "Target not recorded")
            major = packages[result["package_set"]]["line"].split(".", 1)[0]
            rows.append(f'''      <tr data-search="{escape(result["system"].lower())}" data-dotnet-major="{escape(major)}">
        <th>{escape(result["system"])}</th>
        <td>{escape(target)}</td>
        <td>{escape(result["package_set"])}</td>
        <td>{badge(result["status"], result["detail"])}</td>
      </tr>''')
        if not rows:
            return ""
        joined_rows = '\n'.join(rows)
        return f'''<div class="table-wrap">
  <table>
    <thead>
      <tr><th>Test OS</th><th>Package target</th><th>Package set</th><th>Result</th></tr>
    </thead>
    <tbody>
{joined_rows}
    </tbody>
  </table>
</div>'''
    generated = dt.datetime.now(dt.timezone.utc).isoformat()
    body = '''<div class="eyebrow">Compatibility / observed results</div>
<h1>Find the environment<br>that actually works.</h1>
<p class="intro">Explore Dotnet Vault package tests across Debian and Ubuntu. Every result opens the exact test scope, stage-by-stage outcome and execution log.</p>
<div class="stats">
'''
    for key, label in (("pass", "Passed"), ("failed", "Failed"), ("other", "Incomplete / blocked"), ("not-run", "Not tested")):
        body += f'  <div class="stat"><strong>{main_counts[key]}</strong>{label}</div>\n'
    if published_sdks:
        body += f'  <div class="stat"><strong>{main_counts["unpublished"]}</strong>No published SDK</div>\n'
    body += '''</div>
<div class="note">A pass applies to the recorded workload and package bytes, not every .NET application. Cross-distro installation failures may reflect package dependencies. Containers share their host kernel; native and emulated execution are identified in each result.</div>
'''
    experimental_public = []
    if experiments:
        body += '''<section class="panel">
  <h2>Unverified-input experiments</h2>
  <p>These raw-tarball experiments are separate from package compatibility results. Their locally computed hashes identify the input; they are not verified upstream checksums.</p>
  <ul>
'''
        seen = set()
        for item in experiments:
            ident = item['id']
            if not re.fullmatch(r'[A-Za-z0-9_.-]+', ident) or ident in seen:
                raise ValueError('Invalid or duplicate unverified experiment ID')
            seen.add(ident)
            if item['status'] not in ('pass', 'failed', 'blocked'):
                raise ValueError('Invalid unverified experiment status')
            public = {k: redact(str(item[k]), private_values) for k in
                      ('id', 'system', 'status', 'scope', 'local_sha512', 'source_url', 'image_id', 'explanation')}
            if not re.fullmatch(r'[0-9a-f]{128}', public['local_sha512']):
                raise ValueError('Invalid local experiment hash')
            href = 'cases/unverified-' + ident + '.html'
            log_href = 'logs/unverified-' + ident + '.txt'
            log = redact(Path(item['log']).read_text(), private_values)
            (output / log_href).write_text(log)
            public.update(detail=href, log=log_href, upstream_checksum_verified=False)
            experimental_public.append(public)
            description = f'''<a href="../compatibility.html">Back to compatibility</a>
<h1>Unverified input experiment</h1>
<p><strong>Unverified input — {escape(public['status'])}</strong></p>
<dl>
'''
            for key in ('system', 'scope', 'explanation', 'local_sha512', 'source_url', 'image_id'):
                description += f'  <dt>{escape(key.replace("_", " "))}</dt>\n  <dd>{escape(public[key])}</dd>\n'
            description += f'''</dl>
<p><a href="../{log_href}">Full experiment log</a></p>
<pre>{escape(log)}</pre>'''
            (output / href).write_text(page('Unverified input experiment', description, '../'))
            body += f'    <li><a href="{href}">{escape(public["system"])}: {escape(public["status"])} — unverified input</a></li>\n'
        body += '  </ul>\n</section>\n'
    body += '<div class="legend">\n'
    for status in ("pass", "failed", "missing-packages", "infrastructure-error", "not-run"):
        body += f'  {badge(status)}\n'
    body += f'''</div>
<div class="controls">
  <h2>OS × .NET SDK track</h2>
  <div class="filter-fields">
    <label>.NET version
      <select id="dotnet-version">
        <option value="">All versions</option>
{version_options}
      </select>
    </label>
    <label>Filter OS <input id="filter" type="search" placeholder="e.g. debian13 or ubuntu"></label>
  </div>
</div>
'''
    if published_sdks:
        body += ('<p>A dash means the signed Vault index has no SDK for that OS, architecture, and track. '
                 'Not tested means no matching test result is available.</p>\n')
    else:
        body += '<p>Each cell uses the current package set built for that OS. Not tested means no matching test result is available.</p>\n'
    if len(grids) > 1:
        navigation = ' · '.join(f'<a href="#{arch}">{architecture_labels[arch]}</a>' for arch in grids)
        body += '<p class="meta">Architecture ' + navigation + '</p>\n'
    for arch, grid in grids.items():
        if len(grids) > 1:
            body += f'<section id="{arch}">\n  <h3>{architecture_labels[arch]}</h3>\n'
            if arch == "armhf" and any(r["execution"] == "armhf userspace on ARM64 kernel" for r in public_rows):
                body += '<p>These results include 32-bit ARM containers running on a 64-bit ARM host kernel.</p>\n'
        body += grid + '\n'
        if len(grids) > 1:
            body += '</section>\n'

    cross_distro = evidence_list(False)
    if cross_distro:
        body += f'''<details>
  <summary>Cross-distro experiments</summary>
  <p>Packages built for another OS. Dependency failures here are separate from the main compatibility results.</p>
{cross_distro}
</details>
'''
    historical = evidence_list(True)
    if historical:
        body += f'''<details>
  <summary>Historical package tests</summary>
  <p>Earlier package revisions, retained with their original evidence.</p>
{historical}
</details>
'''
    body += f'''<p class="meta">Generated {escape(generated)}. Latest supplied result per case; dates are shown in tested cells. <a href="results.json">Download public results JSON</a>.</p>
<section class="panel">
  <h2>About this archive</h2>
  <p>Dotnet Vault packages Microsoft’s upstream .NET SDK and runtime tarballs for Debian-family systems, including legacy and preview releases. These observations do not change upstream support or end-of-life status.</p>
  <p>Signed APT snapshot publication is separate from compatibility testing. Public signing key: <a href="/dotnet-vault-archive-keyring.asc">ASCII armored</a> · <a href="/dotnet-vault-archive-keyring.gpg">binary keyring</a>.</p>
</section>
'''
    (output / "index.html").write_text(page("Home", (ASSETS / "homepage.html").read_text()))
    (output / "compatibility.html").write_text(page("Compatibility", body))
    (output / "results.json").write_text(json.dumps({"generated": generated, "results": public_rows,
                                                  "unverified_experiments": experimental_public}, indent=2) + "\n")
    return {"output": str(output), "counts": counts, "cases": len(public_rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="*", type=Path, help="Explicit run directories containing plan/results JSON")
    parser.add_argument("--config", type=Path, help="Include configured but untested combinations")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--redact-file", type=Path, help="Ignored local JSON array of private strings to redact")
    args = parser.parse_args()
    private = json.loads(args.redact_file.read_text()) if args.redact_file else []
    print(json.dumps(build_site(args.runs, args.output, args.config, private)))


if __name__ == "__main__":
    main()

# Manual compatibility matrix

The opt-in Docker scaffold tests **built, released-format `.deb` packages** against a grid of OS images. It does not build packages, change admission profiles, or publish a repository. The normal GitHub Actions workflow covers the scaffold with mocked unit tests. Its Python orchestration uses the standard library and Python 3.12+ in the project venv.

The default grid in `config/compatibility.json` includes Debian 9, 10, 11, 12 and 13, and Ubuntu 16.04, 18.04, 20.04, 22.04, 24.04 and 26.04 on amd64. Add explicit `arm64` or `armhf` system/package-set pairs for separate architecture evidence. Docker must already support the requested platform; the scaffold does not install emulators or register binfmt handlers. Results record Docker-server architecture and distinguish native execution from emulated/cross-architecture execution. Containers share the server kernel; they do not establish old-kernel compatibility.

## Preserve OS images first

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m vault.container_images config/compatibility.json
```

Use `--system debian13-amd64` repeatedly to select a subset. Only explicit official `debian:<version>` and `ubuntu:<version>` references are admitted. Docker validates registry layer digests during pull. Each selected image is saved by its content ID, not by its mutable tag, as a Docker-loadable tar archive under ignored, owner-only `source/containers/sha256/`. A frozen manifest under `source/containers/evidence/<run-id>/` records source references, repository digests, platform, image ID, archive SHA-256 and byte length. The tar checksum is storage-integrity evidence, not a Microsoft upstream checksum. OS images are separate from the admitted .NET tarballs under `source/verified/`.

To preserve these exact files in the private **(source bucket)**, supply its name only through local environment or secrets:

```sh
python3 -m vault.container_images config/compatibility.json --preserve
# Or resume an interrupted acquisition, or preserve an already frozen run:
python3 -m vault.container_images config/compatibility.json \
  --resume RUN_ID --preserve
```

`--preserve` reads `DOTNET_VAULT_SOURCE_BUCKET`; AWS profile defaults to `fis-vault`. Uploads use an explicit allowlist of saved image archives, the frozen manifest and a final receipt. They use conditional create-only writes, S3-validated SHA-256, SSE-S3 and verified version IDs. The destination is pinned on the first upload; retry uses the same snapshot and bucket. Completion requires verification of the final receipt. Existing objects with conflicting bytes fail closed. Never sync all of `source/` back to S3. Private signing backups are not part of this workflow.

An interrupted acquisition resumes after the last recorded image. It rechecks the saved archives and pulls the remaining images in the original job. A completed acquisition retains unavailable images as gaps. Retrying those images uses a new run. An interrupted save may leave a `.partial.tar` in its evidence directory, which is never admitted for testing or upload. Individual archives larger than 5 GiB are rejected by the current single-PUT preservation implementation. The saved base images do not preserve distro APT repositories or NuGet dependencies; those remain separate network inputs.

## Supply explicit package sets

Copy the example config to an ignored local path and edit `package_sets`. Each set needs a unique ID, release `line`, `architecture`, `track` (`baseline` or `feature`) and a list of local `.deb` file globs. Globs are relative to the invocation working directory. Include exactly one integration package and the complete component dependency closure, without multiple versions of a package. The example looks under `artifacts/compatibility-input/<line>/`; missing inputs become visible `missing-packages` cells, not passes.

A baseline case excludes `*-feature` packages. A feature case requires a distinct feature SDK and installs both tracks, asserting the selected SDK version through normal highest-SDK selection. No `global.json` is created. Use a separate set ID for each package target/revision you want to compare. Every same-architecture package set is tested on every selected OS: intentionally trying Debian-targeted packages on Ubuntu can expose unsatisfied distro-specific dependencies. Such results do not authorize new build profiles. Package names, versions, architectures and SHA-256 hashes are retained per case.

```sh
# Print the grid; no Docker execution or downloads.
python3 -m vault.compatibility config/compatibility.json

# Execute selected cases using the preserved image manifest.
python3 -m vault.compatibility artifacts/my-compatibility.json \
  --image-manifest source/containers/evidence/RUN_ID/manifest.json \
  --case debian13-amd64--sdk10.0-baseline --run
```

Omit `--case` to execute the full configured grid. `--timeout` bounds each image/probe operation (default 1800 seconds); `--output` must name a new directory. Existing evidence is not overwritten. Tests load and checksum-verify the saved archives and match the entire OS definition against the frozen manifest. They do not refresh image tags.

The runner needs a local Docker daemon able to bind-mount local paths, `dpkg-deb` and enough free disk space for saved images, copied packages and disposable container layers. It mounts only an explicitly collected package directory and the probe code, both read-only. It never mounts `source/`, credentials, the Docker socket or the repository into a test container. Containers have CPU, memory and PID limits and are removed after each case, including failed runs. No host .NET packages or APT settings are changed.

## Interpret the results

Each run writes `plan.json`, `results.json`, `MATRIX.md` and per-case `result.json`/`probe.log` and frozen probe sources under ignored `artifacts/compatibility/`. The matrix is regenerated after each case. A nonzero exit means at least one cell was not a pass; other cases still run. Logs retain OS identity, kernel and installed dependency versions. JSON records image identities, saved-image provenance, package hashes, timestamps, Docker-server details, exit status and OOM state.

For SDK 2 and later, stages cover APT setup, package installation, host startup, console-template creation, restore, build, execution, publish, SDK removal and runtime-only execution, then final purge. The console probe checks ICU globalization, SHA-256, RSA signing/verification, gzip and task execution. The default console scope does not cover ASP.NET HTTP workloads or TLS. For SDK 6 and later, set `aspnet_http_tls: true` in a package set to additionally restore, build, run and publish a Kestrel application with loopback HTTP, TLS 1.2 and TLS 1.3 requests. It generates an ephemeral certificate and pins that certificate only in its test client, retaining hostname validation. Both console and web applications run again after SDK removal. The result scope explicitly records this extension. Neither scope covers databases, desktop workloads, NativeAOT, apphost execution or arbitrary applications. SDK 1 uses a separately labelled legacy compiler/runtime probe; template, restore and publish are marked not applicable, never passed. Its result is narrower than the modern probe.

Modern sets restore offline with package sources cleared. Historical SDK 1/2 config entries opt into online restore because required packages may not be bundled. An online restore failure can indicate feed/network unavailability rather than OS incompatibility. For EOL Debian images the config explicitly uses the Debian main and matching security archives and disables Release freshness checking only; signature verification remains enabled. Ubuntu archive overrides can be explicitly configured with `archive_family: ubuntu` and `archive_suite`; do not silently substitute a different OS or transplant old libraries.

`failed` identifies the last started stage, with later stages `not-run`. `missing-packages`, `infrastructure-error` and `timeout` are separate outcomes. Read the logs before attributing a failure to .NET or native-library compatibility. A green cell establishes only the stated test scope for those exact package bytes and image. Preserve existing hand-reviewed `docs/COMPATIBILITY.md`; a generated matrix is experimental evidence, not a support promise.

## Build and run the experimental grid unattended

Run from the repository root in the project venv. The manual batch scripts build
explicit experimental profiles and then test the actual packages. They do not
change `config/targets.json`, publish APT packages, or execute ARM tests.

```sh
. .venv/bin/activate
python scripts/prepare-compatibility-grid.py artifacts/validation/my-grid \
  --images source/containers/evidence/RUN_ID/manifest.json \
  --output artifacts/compatibility/my-grid --revision 1
python scripts/complete-compatibility.py artifacts/validation/my-grid --workers 4
```

Use a new directory for each run. The planner uses delivery revision 1
by default. Use the current release revision for compatibility reruns and
isolated candidate builds. Increment it only when preparing an imminent APT
release, and use that revision consistently for the release packages and
their test evidence. Run the full candidate grid for release qualification and
use that run's results to decide what to publish. `--previous-site-config` is for incremental experiments.
Review the generated `job.json`: it records
each OS, release line, SDK track, RID and native dependency list. Historical SDK
1.x inputs preserve the bundled runtimes rather than mixing conflicting host
bytes from a separate runtime archive. Missing native packages are attempted
through the matching distro's signed APT repositories; no foreign libraries are
installed to make a case pass.

The runner uses two package-build processes and up to four disposable Docker
containers. It freezes input hashes, records package hashes, and saves every
build log and per-stage probe result. Repeating the same command resumes missing
work without rebuilding completed sets or overwriting results. Recorded failures
are completed attempts too; investigate them and prepare a new job to retry with
changed inputs. Interrupted directories are retained. `execution.log` can be
captured with normal shell redirection; per-case results appear while the batch
runs, and the aggregate `MATRIX.md` is written as the batch finishes.

SDK 1.0.4 uses the operator's explicit checksum waiver. Its two exact artifact
records and local byte-identification hashes are pinned in
`vault/data/accepted-archives.json`, with payloads in private
`source/accepted/sha512/`. The ordinary package probes apply to these inputs;
package provenance records `operator-accepted`, never a Microsoft-verified
checksum. Other missing checksums remain rejected. The saved source archives and
OS images are prerequisites; this batch does not download .NET archives.

## Real retained-package upgrades

[`scripts/smoke-real-upgrade.sh`](../scripts/smoke-real-upgrade.sh) is an optional,
disposable-container probe. Supply explicit read-only `/old` and `/new` package
directories, with one version per package, and a `/probe` directory containing
the script and `tests/compatibility/Program.cs`. Never mount source storage or
credentials. Record the preserved image identity, package hashes, frozen probe
and full output separately from fresh-install matrix results.

The positional arguments are the space-separated release lines, the expected
default SDK after upgrade, and `upgrade` or `bundle-migration`. Normal split
patch upgrades use `upgrade`; they must not require downgrades. The explicit
pre-launch .NET 8–11 bundle migration uses `bundle-migration`, which verifies
that only the three historical SDK names move down to baseline versions before
allowing that operation. It requires integration revision 10 or newer. This
mode is a development migration fixture, not a recommendation for unattended
public clients.

The probe builds and publishes applications before the transition, checks that
they run afterward without rebuilding, verifies retained user-owned exact SDK
pins are unchanged, builds with the new SDKs, checks runtime-only execution and
purges the packages. A removed exact SDK pin should fail to resolve until the
application owner updates it; the package must not silently change the pin.
These results do not establish arbitrary-application or ASP.NET compatibility.

## Build the public compatibility page

The root of `https://dotnet-vault.fis.bm/` serves the project welcome and the
APT setup guide. The homepage links to the rolling matrix at the stable
`/compatibility.html` path. The site uses static HTML, CSS and JavaScript.
The setup guide uses the stable `/apt` URL. Public signing keys are served at the website root.

Edit the website assets in [`site/`](../site/README.md). The exporter reads
that directory directly from the checkout. The reviewed site export lives
there too, including the compatibility grid, case pages and redacted logs.
The homepage links to the versioned `install.sh` for adding a signed APT
source in modern or legacy format.

Export explicitly selected completed or partial runs:

```sh
. .venv/bin/activate
python3 -m vault.compatibility_site artifacts/compatibility/RUN_DIRECTORY \
  --config artifacts/my-compatibility.json \
  --output artifacts/website/NEW_SITE_DIRECTORY
```

Pass multiple run directories to combine observations. The latest timestamp per
case wins; equal timestamps with conflicting results fail. Use the same system
and package-set IDs across runs when they represent the same experiment. A
`--config` includes configured but untested combinations; omit it to use the
systems/package sets found in the supplied runs. Each current matrix cell keeps
its case page and log paths across package revisions. The paths identify the OS
release, architecture, .NET release line and SDK track. The case page records
the exact package versions and hashes, stages, image and available plain-text
log. Green means pass, red means failure, amber means missing inputs,
infrastructure error or timeout, and gray means not tested. Text labels preserve
meaning without color. Failed install stages are not labelled upstream runtime
incompatibility. Historical compiler-only passes remain explicitly scoped.

For the revision 1 launch matrix, supply only the new release runs. Earlier
test evidence remains in the local run records. The rolling site carries the
case pages and logs from the reviewed export.

Only an explicit public projection of results and each case's `probe.log` is
exported. The exporter never copies a run directory or `source/`. It escapes log
HTML and redacts local home paths, storage URLs and common credential markers.
Use `--redact-file artifacts/private-redactions.json` for an ignored JSON array
of additional private strings. Review the generated export before publication;
arbitrary log text is not guaranteed secret-free by pattern-based redaction.
Do not put bucket names, account identifiers or private signing material into
public configuration, logs or tracked files.

Serve the generated directory with any static HTTP server for local review.
The generated `results.json` is a public subset, not the original private run
record. The matrix uses relative links to its case pages and logs.

After review, refresh the generated files in `site/` from the repository root
and commit them together to retain their history. Run these commands against a
complete reviewed export. The two `--delete` operations remove stale generated
evidence within `site/cases/` and `site/logs/`.

```sh
export_dir=artifacts/website/NEW_SITE_DIRECTORY
cp "$export_dir/index.html" "$export_dir/compatibility.html" "$export_dir/results.json" site/
rsync -a --delete "$export_dir/cases/" site/cases/
rsync -a --delete "$export_dir/logs/" site/logs/
```

To publish the reviewed site, set `DOTNET_VAULT_DEB_BUCKET` and
`DOTNET_VAULT_DISTRIBUTION_ID` using ignored local configuration or environment,
then run:

```sh
python3 -m vault.website_publish site \
  --receipt artifacts/aws/site/NEW_PUBLICATION_RECEIPT.json
```

The publisher skips the homepage template and maintenance guide when
publishing from `site/`.

The publisher checks that the distribution serves `dotnet-vault.fis.bm` from the
specified bucket with no origin prefix. It updates an allowlist of website
objects at stable paths, using short cache lifetimes. It verifies assets and
evidence before updating `compatibility.html` and `index.html`. Matching objects
are reused. Writes use an ETag precondition or create-only condition, and the
publisher refuses to overwrite an object it does not own. After publication it
invalidates only website paths. The site uses rolling updates at
[/compatibility.html](https://dotnet-vault.fis.bm/compatibility.html).

A receipt marked `uploaded-awaiting-edge-verification` confirms origin writes,
not successful public delivery. Verify the root, the matrix, one result page, its text log
and both existing public signing-key URLs over HTTPS after CloudFront deployment.
Website publication is separate from signing/publishing APT snapshots and does
not promote candidate distro profiles to production compatibility.

### Public grid presentation

The website's main grid groups columns by .NET line, SDK track and architecture.
Supply `site_package_sets` in the export configuration, keyed by package-set ID,
with `target` (the exact system ID) and `current` (boolean). For example:

```json
"site_package_sets": {
  "debian13-sdk10.0-baseline-r8": {"target": "debian13", "current": true},
  "sdk10-baseline": {"target": "debian13", "current": false}
}
```

This presentation metadata does not alter execution or test outcomes. A current
package set contributes to the main grid only on its declared target; never infer
the target from a successful test. Duplicate current sets for the same target,
line, track and architecture are rejected. For a released matrix, supply
`published_sdks` with the complete SDK package names from the verified signed
indexes, keyed by exact system ID. For example, `"debian13-amd64"` maps to a list
of package names such as `"dotnet-sdk-10.0"` and `"dotnet-sdk-10.0-feature"`.
A dash identifies a combination without a published SDK. “Not tested”
identifies missing test evidence. Recorded results, including missing-package
checks, retain their case links. Main-page counts cover only the main grid.
Executed cross-distro experiments and historical package tests appear in
separate expandable sections, with original case pages and logs retained. The
public results JSON continues to contain all exported combinations.

The main grid uses two header rows: each .NET line spans its available SDK-track
subcolumns, labeled Baseline and Feature with architecture beneath. Vertical
separators continue through the data cells. Lines with only one selected track
have one subcolumn; no duplicate feature track is invented.

Presentation targets must match the complete system ID, including architecture
when present: for example, `debian13-amd64`, not `debian13`. Unknown target or
package-set references fail export before creating the output directory. Verify
the displayed main-grid counts against the selected matching results, in addition
to checking the exported evidence links.

For the retained 2026-11-17 historical builds, a repeatable local config is
`artifacts/validation/historical-20261117/matrix.json`. For example, rerun one
matching case into a fresh evidence directory:

```sh
. .venv/bin/activate
python3 -m vault.compatibility artifacts/validation/historical-20261117/matrix.json \
  --image-manifest source/containers/evidence/20261109T114201Z-b1d88a5cfbfd/manifest.json \
  --case debian12-amd64--debian12-sdk7.0-feature-r11 --run
```

These ignored local inputs are not included in a Git clone. The configuration
also contains the other OS rows; omitting `--case` requests cross-distro
experiments as well, not just the thirteen matching-OS cases.

### Historical raw-tarball experiments

The user authorized testing the retained SDK 1.0.4 input on 2026-11-17 without
further checksum research. These experiments do not enter the verified source
store or package matrix. A local digest identifies the input, without asserting
an upstream checksum match. Keep the raw-tarball scope, architecture, frozen
image identity, probe hash, dependency versions and failure stage in its receipt.
A dependency-install failure is a setup blockage, not a runtime verdict.
The November 19 waiver allowed the two pinned inputs to be packaged. The
current grid uses those package results. The earlier raw tests remain in the
historical receipts.

The website export configuration optionally accepts `unverified_experiments`.
Each record has `id`, `system`, `status` (`pass`, `failed`, or `blocked`), `scope`,
`local_sha512`, `source_url`, `image_id`, `explanation`, and a local `log` path.
The exporter projects only those public fields, redacts the log, writes linked
experiment pages, and explicitly sets `upstream_checksum_verified: false`.
Experiments have their own section and JSON collection; they do not contribute
to package-grid counts or turn a package cell green.

### Debian 11 archived repositories

The live security repository returned missing-payload errors on 2026-11-18. The current recipe uses the signed Bullseye main and `bullseye-security` archives. When replaying against an older frozen image manifest, retain that original receipt and supply an explicitly derived manifest recording the changed APT recipe and the original manifest hash; image archive bytes and their checksums must remain identical. The runner deliberately rejects mismatched system definitions.

### Replay the retained November expansion

On this working copy, the ignored configs contain exact package closures and
can be run directly without an assistant. From the repository root, activate
`.venv`, then use a fresh output directory. For example:

```sh
. .venv/bin/activate
python -m vault.compatibility \
  artifacts/validation/os-expansion-20261117/matrix-second.json \
  --image-manifest source/containers/evidence/20261109T114201Z-b1d88a5cfbfd/manifest.json \
  --case ubuntu22.04-amd64--ubuntu22.04-sdk11.0-baseline-r13 \
  --output artifacts/compatibility/my-ubuntu22-replay --run

python -m vault.compatibility \
  artifacts/validation/os-expansion-20261117/matrix-debian11-archive.json \
  --image-manifest artifacts/validation/os-expansion-20261117/debian11-archive-images.json \
  --output artifacts/compatibility/my-debian11-replay --run
```

The second command runs all ten matching Debian 11 SDK-track cases. The first
selects one Ubuntu 22.04 case; omitting `--case` runs every same-architecture
OS/package pair in that config, including cross-distro experiments. These local
configs and payloads are not included in a Git clone. A fresh machine must first
prepare the private sources/images and build its own package closures.

# Validation record

**Layout transition, 2026-11-04:** the earlier records below describe revision-2 isolated packages. They do not validate the new shared layout. New shared-layout tests are recorded in a separate dated section.

Executed on 2026-11-03. Tests below distinguish archive integrity, Debian packaging, signature verification and actual application execution.

## Automated tests

Run `python3 -m unittest discover -s tests -v` in the activated build
environment. GPG uses a fresh temporary test key, and APT uses temporary source
lists, keyrings, state and cache. The release sections below record the test
counts and separate the automated results from workloads on real packages.
[Test prerequisites](BUILDING.md#test)

## Historical GitLab CI environment

The commands in `.gitlab-ci.yml` passed locally in `python:3.12-slim-bookworm`, resolved to image digest `sha256:e697c81897302a4c4333bade000d98038fbb21eb064f8ee1fd42d02ebcd9d337`. All eleven tests ran, including GPG signing and APT tamper rejection, without skips. The YAML also parsed successfully with the available local YAML parser. This validates the job environment locally; no GitLab-hosted pipeline has been run. Log: `artifacts/validation/gitlab-job-local.log`.

## Actual upstream artifacts

Nineteen EOL SDK/runtime revision-2 candidate packages were built; all their control files carry `X-Dotnet-Vault-Lifecycle: eol` and none provide, replace or conflict with official packages. The original revision-1 development builds have been moved to `artifacts/superseded-debs/`.

The following representative EOL artifacts were downloaded from the official URLs in `catalog/releases.json`, verified against upstream SHA-512, and packaged locally:

| Product | Version | RID | Package target | Validation |
| --- | --- | --- | --- | --- |
| SDK | 1.1.14 | debian.9-x64 | debian9 | APT install, SDK startup, C# compile, managed execution |
| Runtime | 1.0.16 | ubuntu.16.04-x64 | ubuntu16.04 | Checksum and package build |
| Runtime | 3.1.32 | linux-x64 | debian10 | Checksum and package build |

The local `artifacts/mirror-receipt.json` is the authoritative list of downloads and failures from the amd64 collection (EOL plus approved early entries). `artifacts/build-receipt.json` records the current package builds. Revision 2 adds the required EOL lifecycle control field; earlier development packages cannot enter the current repository builder. Downloads are not equivalent to OS compatibility validation.

## Debian 9 SDK smoke test

Image: `debian@sha256:abaa313c7e1dfe16069a1a42fa254014780f165d4fd084844602edbe29915e70` (the `stretch-slim` image resolved during this run).

The test installs the real SDK package using APT and Debian's authenticated historical archive. It invokes SDK 1.1.14, compiles a tiny C# console application using the bundled Roslyn compiler, and runs it on the bundled 1.1.13 runtime. Expected and observed output: `vault-legacy-ok`.

```sh
docker run --rm \
  --mount type=bind,src="$PWD/artifacts/debs",dst=/packages,readonly \
  --mount type=bind,src="$PWD/scripts",dst=/checks,readonly \
  debian@sha256:abaa313c7e1dfe16069a1a42fa254014780f165d4fd084844602edbe29915e70 \
  sh /checks/smoke-sdk11.sh
```

The test uses the bundled runtime implementation assemblies to compile a minimal program without NuGet. It does **not** validate a general `dotnet restore`, MSBuild project build, external package restore, TLS/globalization, or a real inherited application. The package therefore remains a candidate, with this narrower validation recorded explicitly. Log: `artifacts/validation/sdk11-debian9.log`.

## Early .NET 8/9 admission

On 2026-11-03 the project owner authorized these two lines before their scheduled EOL. All thirteen tests passed locally, including a signed APT repository containing both an EOL package and an early-admitted package. New package metadata retains `maintenance` lifecycle, `user-approved-early` admission and the expected 2026-11-10 support end. No application compatibility claim follows from this admission exception.

## Debian 12 .NET 8/9 application smoke tests

Executed on 2026-11-03 on amd64, using `debian:bookworm-slim` resolved to `sha256:99c0b25c46d0214d5a2091092e7908907dcaecd6a962cde0ac700acee222b6f3`.

All four revision-2 candidate packages installed together using APT: SDK 8.0.427, runtime 8.0.33, SDK 9.0.320 and runtime 9.0.22. `/usr/bin/dotnet` remained absent. Each SDK created a console project, restored with all NuGet sources cleared, and built it with zero warnings or errors. The corresponding separate runtime launcher executed the application and printed `Hello, World!`.

```sh
docker run --rm \
  --mount type=bind,src="$PWD/artifacts/debs",dst=/packages,readonly \
  --mount type=bind,src="$PWD/scripts",dst=/checks,readonly \
  debian@sha256:99c0b25c46d0214d5a2091092e7908907dcaecd6a962cde0ac700acee222b6f3 \
  sh /checks/smoke-modern.sh
```

Log: `artifacts/validation/dotnet89-debian12.log`. Exact artifacts and upstream SHA-512 values are recorded in the mirror/build receipts and catalog. This run did not retain a full installed dependency-version inventory, and replaying the command resolves APT dependencies from the configured mirrors at replay time. The test covers simple offline console restore/build/run, not external NuGet restoration, ASP.NET hosting, TLS, globalization, native interop or an inherited application. It establishes no OS minimum or maximum. See [the compatibility matrix](COMPATIBILITY.md) for upstream bounds and outstanding combinations.

## ARM preservation and package checks

Executed on 2026-11-03. All 36 listed ARM SDK/runtime archives (18 `arm64`, 18 `armhf`) were downloaded and checked against the upstream SHA-512. All 36 built as revision-2 candidate packages: Debian 10 for Core 2.1–3.1/.NET 5, Debian 12 for .NET 6–9. The six absent Core 1.0/1.1/2.0 SDK/runtime entries per architecture are recorded as unavailable, not download failures or older-patch substitutions.

Each build rechecked the archive hash, inspected the `dotnet` host ELF class and machine (ELF64/AArch64 for arm64; ELF32/ARM for armhf), and checked Debian architecture, target, candidate status and absence of official-package substitution fields. Build receipts include archive SHA-512 and package SHA-256. All package hashes were checked again against the receipts after the collection completed.

All declared Debian 10 dependency names were found in the official archived `binary-arm64` and `binary-armhf` package indexes. Index URLs, SHA-256 identifiers and available dependency versions are retained in `artifacts/validation/arm-debian10-dependency-audit.json`. This checks availability only, not installation, dependency resolution or ABI compatibility. The dependency versions recorded there are index entries, not a record of installed packages.

The thirteen-test automated suite passed after enabling the Debian 10 ARM candidate RIDs, including signing and APT tamper rejection.

### APT delivery for real ARM packages

A separate disposable test constructed a signed `debian10-staging` repository containing runtime 2.1.30 revision-2 packages for amd64, arm64 and armhf. Both repository signatures verified, each architecture had its own package index with matching package hashes, and three isolated APT clients successfully updated and selected the package for their configured architecture. No package was installed. The temporary signing key and repository were removed after testing; no production key or public endpoint was created.

Reproduction script: `artifacts/validation/smoke-arm-apt.py` (run from the project root with `PYTHONPATH=.`). Log: `artifacts/validation/arm-apt.log`; exact package identities, hashes and results: `artifacts/validation/arm-apt-results.json`. These ignored local files are preservation-run evidence, not files included in a source clone.

**ARM execution compatibility remains unverified.** All checks above ran on an x86_64 development host without executing ARM payloads. Native installation, restore/build/run, TLS/globalization and inherited-application tests are still needed for each architecture and OS combination. See [ARM coverage](ARM.md) for the time ABI boundaries and [archive status](../catalog/ARCHIVE-STATUS.md) for the complete preservation results.

## Shared layout and full release coverage — 2026-11-04

The policy now admits supported, EOL and preview/RC lines. Catalog schema 4 selects 42 product lines through .NET 11 RC 3. New artifacts and receipts are separate from the historical private-layout collection above. All tests below ran in disposable containers or isolated filesystem/APT roots; no host .NET installation or APT preference was changed.

### Preservation and construction

- **71** SDK/runtime tarballs verified: amd64 27, ARM64 22, ARM32 22. The 12 additions are .NET 10/11 SDK/runtime archives across three architectures. The upstream SHA-512 was rechecked on all cached artifacts.
- **83 payload packages**, revision 3, in `artifacts/debs-shared/`: 71 architecture/product selections plus 12 additional amd64 distro-target builds. Seven `dotnet-integration` revision-5 packages cover their seven targets. Earlier integration revision-3/4 candidates are retained separately under `artifacts/superseded-shared-integration/`.
- New architecture-specific mirror receipts: `artifacts/mirror-receipt-current-{amd64,arm64,armhf}.json`. SDK 1.0.4 remains unresolved on amd64; Core 1.0/1.1/2.0 remain unavailable on ARM in the selected manifests. No fallback or invented checksum was used.
- Build receipts: `artifacts/build-receipt-shared.json` and `artifacts/build-receipt-shared-{architecture}.json`. Package SHA-256, source SHA-512, architecture and target are recorded. All 83 package hashes/control declarations were rechecked; all seven integration packages contain the current layout-manager source.
- No ARM binary was executed. New Debian 13 ARM packages remain construction evidence only. The profile rejects .NET 8 ARM32 on Debian 13 and Ubuntu 24.04/26.04 because of the documented time ABI mismatch.

### Debian 13 and Ubuntu 26.04 application/lifecycle checks

[`scripts/smoke-shared.sh`](../scripts/smoke-shared.sh) installed SDKs **8.0.427, 9.0.320, 10.0.403, 11.0.100-rc.3.26522.148**, plus standalone runtimes **10.0.14 and 11.0.0-rc.3.26522.148**, with integration revision 5. Both amd64 containers passed:

1. Shared root, standard `dotnet` command, SDK/runtime discovery and install-location records.
2. Each versioned host command, with `global.json` selecting its exact SDK; console template generation, offline restore with cleared NuGet sources, build and execution.
3. Removal of SDK 11 while retaining standalone runtime 11; removal of runtime 11 falling back to host/SDK 10; equivalent fallback through 9 and 8.
4. Successful SDK 9 build after removing SDK 10, exercising overlapping pack/manifest ownership.
5. Final payload purge removing generated commands/location records while preserving an operator-created file; integration purge removing empty manager state.

Ubuntu additionally began with distro SDK **10.0.114-0ubuntu1~26.04.1**, runtime/host **10.0.14-0ubuntu1~26.04.1**. A reviewed `apt-get purge dotnet-host-10.0` removed the old host conffiles and dependent distro SDK/runtime set. The new bundle installation then removed conflicting remaining component packs through APT. `artifacts/validation/ubuntu-host-package.log` records the original package's ownership and conffiles. Migration is explicit; the layout manager does not silently adopt residual conffiles.

| Environment | Pinned image | Log |
| --- | --- | --- |
| Debian 13 amd64 | `debian@sha256:f6b08b09a05725f9431502d3b5714f5c4576e82c1a84fa1debe0c24a7e0c3ec4` | `artifacts/validation/shared-debian13.log` |
| Ubuntu 26.04 amd64 | `ubuntu@sha256:6a06111c3b0a8600feadb270aec771dc239bf407b25625f93f44ab00e11f4d3c` | `artifacts/validation/shared-ubuntu26.04.log` |

The logs capture installed native dependency versions. Debian 13 used libc **2.41-12+deb13u4**, ICU **76.1-4**, OpenSSL **3.5.7-1~deb13u3**, Python **3.13.5-1**. Ubuntu used libc **2.43-2ubuntu2.4**, ICU **78.2-2ubuntu1**, OpenSSL **3.5.5-1ubuntu3.7**, Python **3.14.3-0ubuntu2**. Dependency resolution used the then-current authenticated distro repositories; the image digest alone is not a snapshot of later APT downloads.

### Legacy and parallel-build checks

[`scripts/smoke-shared-legacy.sh`](../scripts/smoke-shared-legacy.sh) passed on Debian 9 amd64, image `debian@sha256:abaa313c7e1dfe16069a1a42fa254014780f165d4fd084844602edbe29915e70`. Shared-layout SDK **1.1.14** started, compiled a minimal program with its bundled Roslyn compiler, executed it on bundled runtime **1.1.13**, and purged cleanly. This exercises the installed manager on Debian 9's historical Python. It does not establish general legacy restore/MSBuild compatibility. Log: `artifacts/validation/shared-debian9.log`.

[`scripts/smoke-parallel.sh`](../scripts/smoke-parallel.sh) passed on the Ubuntu 26.04 image above with upstream SDK **10.0.403** / runtime **10.0.14**. `ldd` showed **no external libunwind dependency for libcoreclr.so**. A twelve-project fixture restored offline and completed **20/20 rebuilds with four MSBuild nodes**, disabling node reuse between invocations. Log: `artifacts/validation/shared-parallel-ubuntu26.04.log`. This checks package delivery and a relevant parallel-build workload; it is **not** the original issue reporter's solution or proof that every intermittent failure is fixed.

### Automated checks and GitLab job

The **19-test** suite passes, covering semantic/prerelease ordering, admission, checksums, archive extraction, native ABI exclusions, shared ownership/fallback, modified-file and parent-symlink protection, interrupted-operation retry, architecture mixing rejection, signed multiarchitecture indexes and tamper rejection. A competing signed fixture feed with `Origin: Ubuntu` and a numerically newer package demonstrates that the opt-in APT preferences select the older `Origin: Dotnet Vault` package at priority 1001. APT sources, keys, status, lists, cache and preferences are isolated from host state.

The GitLab job additionally runs [`scripts/smoke-package-lifecycle.sh`](../scripts/smoke-package-lifecycle.sh): actual dpkg installation of tiny fixture packages, RC-to-final upgrade, repeated installation/configuration, remove and subsequent purge, including a purge invocation with Python unavailable on PATH. The fixtures are explicitly not Microsoft binaries. The complete job passed locally in `python@sha256:e697c81897302a4c4333bade000d98038fbb21eb064f8ee1fd42d02ebcd9d337`; this is not evidence of a hosted GitLab pipeline run. Logs: `artifacts/validation/shared-gitlab-job-local.log` and `artifacts/validation/shared-unit-tests.log`.

`artifacts/validation/shared-results.json` records image identifiers and log digests and binds the container results to the current build receipt. Broader application/TLS/globalization/native-interoperability testing, native ARM validation, SDK 1.0.4 checksum research, and production signing/hosting/promotion remained outstanding at completion of those container checks. No production key or public repository was created by those checks. The subsequently provisioned production key and its verified private S3 backup are documented in [PUBLISHING.md](PUBLISHING.md); CloudFront/public snapshot publication remains separate work.

## Source preservation and public key formats, 2026-11-04

All 71 cached tarballs were rechecked against their selected upstream SHA-512 values before preservation in **(source bucket)**. SDK 1.0.4 remains explicitly unverified under a separate quarantine prefix. Twenty catalog/provenance files, the archive manifest and the upload receipt were also preserved. Every upload was checked against S3's full-object SHA-256, byte count and version ID; bucket public-access blocking and versioning were rechecked afterward. Local receipts are in `artifacts/aws/source-archive/`.

The production RSA-4096 private backup was retrieved from **(source bucket)**, imported into a fresh GPG home, used to sign a test message, and verified with the public key. Temporary secret material was removed. The public-only binary `.gpg` and armored `.asc` exports contain identical OpenPGP bytes after dearmoring and are staged at **(deb bucket)**'s root. See `artifacts/aws/signing/` for provisioning and public-upload receipts.

All **19 tests passed** from the project-local Python venv after adding armored public-key export to snapshot generation. The isolated APT integration test now checks traditional `.list` configuration with a binary key and deb822 `.sources` configuration with an armored key, along with the existing pinning and signature-tampering checks. These are local tests; no hosted GitLab pipeline or public CloudFront endpoint was exercised.

## Single source directory — 2026-11-05

The **26-test** suite passed from the local venv, including GPG signing and isolated APT consumption, with no skipped tests. New checks cover a missing build source despite copies in the old cache and quarantine, corrupt bytes, symlink rejection, private sync permissions, retention of `.gitkeep` and quarantine, and the CLI handing only a verified source path to the packager. A mocked upstream response verifies that explicit `fetch` downloads a newly selected artifact into `source/verified/sha512/` and reuses it on the next request. This download test does not contact Microsoft.

The real authenticated source-bucket sync completed into `source/`. The 71 verified archives match the selected catalog's upstream SHA-512 values; the separate quarantined SDK 1.0.4 copy remains untrusted. Existing verified local archives seeded the migration, with remote sizes and timestamps checked to avoid redundant transfers. The source directory is mode 0700 and its synced private signing backup is mode 0600. Git status exposes only `source/.gitkeep` from that tree.

A real `dotnet-runtime-10.0` version **10.0.14**, Debian 13 amd64 package was built through the CLI using only the local source tree. No package was installed or published, and no production signing operation was performed. Existing package contents/revisions were not changed. The old cache was retired only after rechecking both copies; historical receipts, package outputs and quarantine evidence remain preserved.

Local evidence: `artifacts/validation/source-workflow/{tests.log,prepare.json,migration.json,result.json}` and the representative package under its `debs/` directory. This validates input preparation and package construction; the earlier OS/application compatibility evidence is unchanged.

## Acquisition preservation — 2026-11-05

All **36 tests passed**, including the isolated GPG/APT integration tests. The acquisition tests exercise download-to-preservation, conditional creation, same-object reuse, concurrent-creator verification, checksum/length/encryption/version rejection, denied access, corrupt upstream downloads, provenance mismatch, exclusion of private keys/quarantine/job state, upload failure with local files retained, and retry after failure to upload the frozen final receipt. AWS writes and new downloads are mocked in these unit tests; the ordinary GitLab test job requires no AWS credentials.

The real `acquire` command refreshed Microsoft metadata and found no newer selected versions than the current catalog. It verified and reused **71 existing tarball objects**, preserving their original S3 version IDs and SHA-256 values, and created **18 dated evidence objects**, including the final upload receipt. All remote objects passed checksum, size, SSE-S3 and version-ID checks. The receipt records **12 unavailable architecture variants** and **one unresolved checksum** (SDK 1.0.4); the command correctly returned status 2, `preserved-with-gaps`, rather than claiming complete coverage. The checked-in catalog and package payloads were unchanged.

The same run was resumed against the real bucket: all recorded object versions still matched, the frozen receipt's SHA-256 was unchanged, and the existing receipt verified without replacement. Both runs returned the same explicit gap status.

The run is `20261105T130935Z-ddf56ea21cdd`, under private `source/evidence/`. Local logs and verification results are in `artifacts/validation/acquisition/`. This checks preservation mechanics; it does not add OS compatibility evidence or publish APT packages.
# Package branding and metapackages — 2026-11-06

The complete 38-test suite passed with no skips, including disposable GPG signing and isolated APT consumption. The APT test asserts the actual `apt list` display uses `/dotnet-vault` while the configured index path and Release codename remain `debian9-staging`. It also verifies both public-key encodings, origin pinning, rejection of modified signed metadata, and rejection of a metapackage whose exact runtime dependency is absent from the snapshot.

Synthetic metapackages cover modern `dotnet10`/`dotnet11` names, legacy nonzero minor names, preview versions, exact dependencies, architecture mismatch rejection and empty payloads. New branded payload versions sort after the previous unbranded build revision. Payload defaults are now build revision 4; integration defaults to 6. Existing archives remain untouched.

The updated `scripts/smoke-package-lifecycle.sh` passed in a disposable `python:3.12-slim-bookworm` container with its own venv: APT installed and upgraded an SDK/runtime/metapackage set from RC to final, removing the metapackage retained its dependencies, removing the SDK retained the runtime, and final removal/purge cleaned the integration state, including the purge path without Python. Fixtures contain synthetic shell hosts; this is package lifecycle evidence, not a new .NET native compatibility result. No production key or source bucket was accessed, and no host packages were changed.

Ignored evidence is under `artifacts/validation/package-branding/` (`tests.log`, `lifecycle.log`, `container-image.txt`). The existing real-payload smoke scripts now select branded revisions; they were syntax-checked but their real SDK/OS matrix has not been rerun. No new production snapshot was published.

## SDK tracks and split components — evidence reviewed 2026-11-09

The current **45-test** suite passed with no skips on Python 3.14.4 in the project venv, including disposable GPG signing and isolated APT consumption. The initial sandbox run could not start the GPG fixtures; the unrestricted rerun passed all tests. The venv was created with `--without-pip` because this host lacks `ensurepip`; no third-party Python dependencies were needed. The rerun log is `artifacts/validation/sdk-tracks/tests-20261109.log`.

Existing November 6 logs record real Debian 13 amd64 checks of baseline/feature SDK pairs **9.0.123 / 9.0.320** and **10.0.114 / 10.0.403**, using component revision 7 and integration revision 9. Both runs passed runtime-only installation, baseline offline console restore/build/run, feature default selection with both tracks installed, a user-authored baseline pin, independent track removal and fallback, published application and apphost execution with only runtime components, and final purge. These are reviewed prior runs, not newly executed container checks. Logs: `artifacts/validation/sdk-tracks/debian13-{9,10}-final.log`.

The recorded Debian image is `debian@sha256:f6b08b09a05725f9431502d3b5714f5c4576e82c1a84fa1debe0c24a7e0c3ec4`. Both logs record libc 2.41-12+deb13u4, libgcc/libstdc++ 14.2.0-19, ICU 76.1-4, OpenSSL 3.5.7-1~deb13u3 and Python 3.13.5-1. The saved `ci-local-final.log` records 45 passing tests and both synthetic package/component RC-to-final APT lifecycle checks; it does not establish that hosted GitLab CI ran. `build-legacy.log` records construction of SDK 1.1.14 split packages, not execution compatibility.

The current unit suite covers split ownership/removal, runtime-only dependency closure, signed component snapshots, conflicting runtime bytes, duplicate feature suppression, refusal to overwrite packages, per-track selection without architecture fallback, and cross-line NETStandard pack sharing. Historical split layouts, native ARM execution, other distro targets, ASP.NET server workloads, Native AOT and workloads still need separate validation. SDK 1.0.4 checksum research remains unresolved. No signed APT snapshot was published by this continuation; production promotion and hosted pipeline validation remain separate work.

## Manual Docker compatibility scaffold — 2026-11-10

The opt-in runner and independent OS-image preservation workflow are documented in
[COMPATIBILITY-TESTING.md](COMPATIBILITY-TESTING.md). The standard CI workflow
tests orchestration and integrity with mocks, without downloading matrix images.
The example grid contains 11 amd64 OS versions and 23 SDK/track package sets
(253 planned cells). This is a plan, not a claim that all cells have run or that
all selected packages are available.

All five Debian images (9–13) and six Ubuntu images (16.04, 18.04, 20.04, 22.04,
24.04 and 26.04) were acquired on 2026-11-09. Their Docker-loadable archives total
469,735,936 bytes. The frozen local manifest is
`source/containers/evidence/20261109T114201Z-b1d88a5cfbfd/manifest.json`.
On 2026-11-10, all 11 archives, that manifest and the final receipt were preserved
in the private **(source bucket)** with conditional writes, SHA-256 validation,
SSE-S3 and verified version IDs. `upload-state.json` reports `preserved` only after
verification of the final receipt. Local archives remain under
`source/containers/sha256/`; no signing backups or unrelated source files were
uploaded by this workflow. Base images are preserved independently of Docker Hub;
distro package repositories and online NuGet feeds are not mirrored by this work.

Final executable evidence is under
`artifacts/compatibility/scaffold-verified-20261110/`, including `MATRIX.md`,
`results.json`, per-case logs, package SHA-256 hashes, frozen probe sources and
probe hashes. Inputs are recorded in `plan.json` and the ignored local config
`artifacts/compatibility-input/scaffold-validation.json`.

| OS / architecture | Packages tested | Observed result |
|---|---|---|
| Debian 9 amd64 | SDK 1.1.14, runtime 1.1.13, split revision 7; integration revision 9 | Install, host, direct C# compilation/execution, SDK removal, runtime-only execution and final purge passed. Template/restore/publish explicitly not applicable. |
| Debian 13 amd64 | SDK 10.0.114 baseline, runtime 10.0.14, split revision 7; integration revision 9 | All modern stages passed, including exact SDK selection, offline restore/build, globalization/crypto/compression/threading, publish, runtime-only execution and purge. |
| Debian 13 amd64 | SDK 10.0.403 feature plus baseline 10.0.114, same runtime/revisions | All modern stages passed; feature SDK selected normally without global.json. |
| Ubuntu 24.04 amd64 | The Debian 13 baseline package set above, intentionally cross-target | APT update passed; installation failed because `libicu76` is unavailable. Later stages were not run. This does not establish incompatibility of Ubuntu-targeted .NET 10 packages. |

The runner returned nonzero for the complete four-case run because the negative
cross-distro case failed, while retaining the three positive results. Earlier
scaffold-development runs remain preserved separately and are superseded by this
final run. Debian 9 initially lacked the matching archived security repository;
adding it resolved the `libcurl3` dependency failure without relaxing signature
verification. The probe's early logging and SDK-version-parsing defects were also
corrected before the final run.

Docker reported native x86_64 execution, server 29.9.3 and host kernel
`7.0.0-43-generic`. Reported image IDs were:

- Debian 9: `sha256:c5c5200ff1e9c73ffbf188b4a67eb1c91531b644856b4aefe86a58d2f0cb05be`.
- Debian 13: `sha256:9c6e381421d0f48d1b8133e573f33c185ee16cbf505eda9c4a8a4791b25ea8a6`.
- Ubuntu 24.04: `sha256:fe81560990fae86dc4743202b2cb4d3df98d0bcf949173cecef15ce1127ef852`.

Debian 9 dependency evidence includes libc6 `2.24-11+deb9u4`, libcurl3
`7.52.1-5+deb9u16`, libicu57 `57.1-6+deb9u5`, libssl1.0.2
`1.0.2u-1~deb9u7` and Python `3.5.3-1`. Debian 13 includes libc6
`2.41-12+deb13u4`, libicu76 `76.1-4`, libssl3t64 `3.5.7-1~deb13u3` and
Python `3.13.5-1`. Full installed-package lists and registry digests are retained
with each result. These container runs share the host kernel and do not establish
historical-kernel, ARM, ASP.NET, TLS, apphost or NativeAOT compatibility.

The Python 3.14.4 project-venv suite passed **55 tests**, including GPG/APT
integration, with no skips. The final log is retained as
`artifacts/compatibility/scaffold-verified-20261110/unit-tests.log`.
Shell syntax and `git diff --check` passed. Source-bucket conflict checks,
corruption rejection, retry destination pinning, receipt completion and
missing-input reporting have automated coverage. No hosted GitLab execution or
signed APT publication was performed. SDK 1.0.4 still lacks an authoritative
checksum, and unexecuted matrix cells remain unverified.

## Public compatibility page — 2026-11-10

The static website exporter was checked against the final four-case scaffold
run, with all 11 preserved OS definitions and three actual package sets. It
exports 33 linked cells: three passes, one installation failure and 29 untested
combinations. Executed cases expose their scope, image ID, exact SDK selection,
stage outcomes, package versions/hashes and redacted text logs. The exporter
projects selected public fields and never copies private run/source directories.
Logs are HTML-escaped, local paths/common secret markers are redacted, and the
actual export was checked for local private storage/account identifiers.

The full suite passed **61 tests**, including GPG/APT integration with no skips.
Site-specific coverage checks log escaping/redaction, untested-cell links,
traversal rejection, immutable output directories, origin/hostname checks,
private-material rejection, upload ordering and preservation of CloudFront
configuration except `DefaultRootObject`. All relative links/assets in 34 HTML
pages resolved locally. A temporary local HTTP server returned 200. Interactive
visual/browser verification was unavailable because the browser-access host
reported unavailable, including after the user's authorization to use it.

The reviewed site was published under
`compatibility/1feece4b1caedeee161ad5c1da9dd3e03d22ccadceb5c361ff6aaec2d4d2db28/`.
Public HTTPS checks returned 200 for the domain root, the Ubuntu dependency-failure
explanation, its plain-text log and both existing public signing-key encodings.
The root's SHA-256 matched the uploaded root index. S3 writes used checksums,
SSE-S3 and verified version IDs; the mutable root used a conditional write and
CloudFront configuration used its ETag. Immutable evidence URLs remain available
when the landing page is refreshed. No APT snapshot was published by this work.

Evidence: `artifacts/aws/site/publication-20261110.json`,
`http-verification-20261110.json`, `cloudfront-verification-20261110.json` and
`completion-20261110.json`; generated files under
`artifacts/website/compatibility-20261110/`. The test log is retained as
`artifacts/aws/site/unit-tests-20261110.log`. Deployment-specific identifiers
remain in ignored local receipts, not tracked files.

## November servicing catalog refresh — 2026-11-11

Official Microsoft release metadata was fetched into the new owner-only snapshot
`source/upstream/refresh-20261111-86045662/`. Its source URLs and SHA-256 digests
are recorded in the regenerated `catalog/releases.json`; the generated inventory
contains 49 selections as of 2026-11-11. Previous generated catalog/inventory
copies are retained under `artifacts/catalog-refresh/20261111/`.

The November 10 releases select runtime/ASP.NET 8.0.34, 9.0.23, 10.0.15 and
11.0.0; baseline SDKs 8.0.134, 9.0.124, 10.0.115 and 11.0.100; and distinct
feature SDKs 8.0.428, 9.0.321 and 10.0.404. SDK/runtime associations were checked
against the per-channel `sdks` entries, not inferred from version numbers.
.NET 11 final supersedes the RC. Upstream marks .NET 8 and 9 EOL with end dates
2026-11-10, while 10 and 11 are active. No assertion is made that exceptional
future servicing of an EOL line is impossible.

The SDK selection examples and compatibility mapping were reconciled. Pinned OS
support sources, architecture restrictions and exact historical test evidence
remain unchanged. The public matrix still describes the package bytes actually
tested; its old passes do not validate the newly selected versions. This was a
metadata/catalog refresh only: no new payload acquisition, remote preservation,
package build, container compatibility run or APT publication was performed.
SDK 1.0.4's authoritative-checksum gap remains unresolved.

All 61 tests passed, including GPG/APT integration with no skips, in the project
Python 3.14.4 venv. The log is
`artifacts/catalog-refresh/20261111/unit-tests.log`; `git diff --check` passed.

## November selection preservation — 2026-11-14

Acquisition `20261111T120124Z-675e39630640`, started November 11 and resumed
after interruptions on November 13 and 14, completed against its unchanged
November 11 catalog and metadata snapshot. Of 147 product/track/architecture
selections, **124 distinct archives** passed upstream SHA-512 verification and
remote preservation: 56 SDK, 36 runtime and 32 ASP.NET archives; 46 amd64,
38 arm64 and 40 armhf. Archive bytes total **12,246,742,057**.

All **142 remote objects**, including provenance, manifest and final receipt,
passed the acquisition workflow's SHA-256, length, SSE-S3 and version-ID checks.
The completion audit checked receipt coverage for every verified selection,
local archive sizes and owner-only permissions, recorded remote version IDs,
and the final receipt checksum. Evidence is in
`artifacts/acquisition-20261111/verification.json` and the frozen private run
directory under `source/evidence/`. The command returned the expected exit 2,
`preserved-with-gaps`: **22 unavailable architecture variants** and **one
unresolved authoritative checksum (SDK 1.0.4 amd64)**.

Two interrupted, unverified partial downloads were moved to private quarantine
with local hashes and origin records; those hashes are not authoritative upstream
checksums. No superseded verified archive or package build was deleted. The
replacement candidate report remains planning-only: replacement packages still
need validation for each applicable target and architecture before cleanup.

This milestone establishes archive preservation only. No replacement package
build, container compatibility test, website result update, signing or APT
publication was performed. Historical compatibility results remain attached to
the versions actually tested. The completion audit and `git diff --check` passed;
no production code changed during this completion step.

## November replacement package build — 2026-11-15

Built the frozen 2026-11-11 selection from preserved acquisition
`20261111T120124Z-675e39630640` for **amd64 Debian 13 and Ubuntu 26.04**.
Each target was planned as one canonical .NET 8–11 component set, using
component/metapackage revision 8 and unchanged integration revision 9.
The two builds produced **110 packages (2,950,796,568 bytes)** under
`artifacts/debs-shared/replacements-20261115/`. Exact package identities,
SHA-256 hashes and dependency closures are recorded under
`artifacts/validation/replacements-20261115/` in `packages.json`,
`build-receipt.json` and the matrix configurations.

The initial build correctly rejected an unclassified root `dnx` script in
Microsoft's .NET 11.0.0 runtime archive. The splitter now preserves this script
unchanged in the host component without introducing an SDK dependency; the
layout manager continues to generate the public entry point. The initial
failure log is retained alongside the successful build log. No incomplete
component set was exposed by the failed build.

All **62 unit/integration tests passed**, including the new runtime-script
preservation test, isolated signed snapshots and APT verification, with no
skips. The test log is `artifacts/validation/replacements-20261115/unit-tests.log`.
These builds do not establish ARM compatibility or validate other distro
profiles. No old packages or source payloads were deleted, and no APT snapshot
was signed or published by this build operation.

### Replacement Docker matrix

All **14 native amd64 cases passed**, seven per target, using the previously
preserved Debian 13 and Ubuntu 26.04 images from
`source/containers/evidence/20261109T114201Z-b1d88a5cfbfd/manifest.json`.
Each case passed all ten recorded stages: APT setup, installation, host startup,
template creation, offline restore, build, execution, publish, runtime-only
execution after SDK removal, and purge. The console probe exercised ICU,
SHA-256, RSA, gzip and tasks. No user SDK pin was generated.

| Line | Baseline SDK | Feature SDK | Selected runtime |
| --- | --- | --- | --- |
| 8.0 | 8.0.134 | 8.0.428 | 8.0.34 |
| 9.0 | 9.0.124 | 9.0.321 | 9.0.23 |
| 10.0 | 10.0.115 | 10.0.404 | 10.0.15 |
| 11.0 | 11.0.100 | None (no distinct band) | 11.0.0 |

Each feature case installed its baseline alongside the feature SDK and asserted
normal selection of the feature version. Cases used only the matching line's
component dependency closure, not all four SDK lines. Frozen probe sources,
image identities, package hashes, dependency versions and per-stage logs are in
`artifacts/compatibility/replacements-20261115-debian13/` and
`artifacts/compatibility/replacements-20261115-ubuntu26.04/`.

For a repeat run, activate the venv and use the manual runner with
`artifacts/validation/replacements-20261115/debian13-matrix.json` or
`ubuntu26.04-matrix.json`, the image manifest above, `--run` and a **new**
`--output` directory. `matrix.json` in the same validation directory offers
all 11 preserved OS images crossed with these 14 package sets; the observations
above cover only the 14 matching-target cases, not that full 154-cell grid.

These are console/native-library checks, not ASP.NET HTTP, TLS, NativeAOT,
workload, arbitrary-application, old-kernel or ARM validation. A fresh install
and purge pass is not RC-to-final or legacy-bundle-to-component upgrade evidence.
The retained earlier upgrade fixtures remain separate evidence. Cleanup still
requires exact old-to-new target/architecture mapping and applicable upgrade
validation; no replacement is marked cleanup-eligible by these observations alone.

### Public evidence update

Published the reviewed results at `https://dotnet-vault.fis.bm/`, retaining the
four earlier observations. The combined 187-cell grid contains 17 passes,
one earlier cross-target dependency failure and 169 untested combinations.
The export passed 957 local link checks and a scan for configured private
values/credential markers. All 209 immutable files were remotely verified
before switching the root. CloudFront invalidation completed, and **212 HTTPS
checks passed**, including every case page/log, the root, data/styles/scripts
and both public key encodings against the pinned production fingerprint.
Export, publication and HTTP receipts are retained under
`artifacts/website/compatibility-20261115/`,
`artifacts/validation/replacements-20261115/` and `artifacts/aws/site/`.
This evidence update used the existing renderer; browser visual QA was not
repeated. No source storage, private signing material or `.deb` payloads were
included in the website export. Signed APT publication remains outstanding.

## Expanded targets and real upgrade investigation — 2026-11-15

Ten additional offline build jobs completed for the frozen November 11
selection: Debian 12 (8/9), Debian 13 (8–11), Ubuntu 24.04 (8–11) and Ubuntu
26.04 (8–11), across the approved architectures not built in the earlier
amd64 run. Newer ARM32 targets exclude .NET 8 as required by their ABI profiles.
The jobs produced **433 package files (11,365,378,868 bytes)**, including ten
historical revision-9 integration builds. Package hashes and the ELF
class/machine of 31 host components were checked. The current combined modern
inventory instead selects one revision-10 integration package per target:
**535 unique package identities**, with complete internal dependency closure
for all **12 target/architecture groups**. ARM execution remains unverified.
Evidence: `artifacts/validation/coverage-20261115/{builds,packages.json,build-audit.json,current-modern-packages.json,component-closure.json}`.

The initial expanded modern grid, using integration revision 9, covered all
**275 combinations** of 25 SDK/package sets and 11 preserved OS images:
**25 passed and 250 failed at package installation**. The failed cross-target
cases lack the package target's native dependency versions; they are not
upstream-runtime compatibility verdicts. These runs are retained separately
from the subsequent integration-10 verification.

Real retained bundle upgrades exposed two distinct issues. First, old bundles
put the feature SDK under the standard package name; moving that name to the
baseline is a deliberate downgrade of the package version. Unattended APT
correctly refused it. The explicit development migration probe allows only
`dotnet-sdk-8.0`, `dotnet-sdk-9.0` and `dotnet-sdk-10.0` to decrease, installing
new feature packages alongside them. This is not a public-client migration or
a reason to change version policy before go-live.

Second, after unpacking the new SDK-only payloads, integration refresh used
stale registered bundle manifests and tried to read a host that had moved to
its own component. Revision 10 refreshes manifests for already-registered
identities during refresh/registration, keeps explicit enrollment of new
packages, rejects missing/redirected/mismatched manifests, and retains all
ownership-journal checks. Earlier failure logs remain under `upgrades/` and
`upgrades-validated/` in the validation directory.

All **66 unit/integration tests passed**, without skips, including unpack-before-
configure, registration during another package's replacement, manifest safety,
isolated signed snapshots/APT checks, and the website publisher's asset-failure
barrier. Immutable website uploads now use four workers but cannot switch the
root before all assets verify. Test log: `unit-tests-integration10.log`.

### Integration-10 modern and legacy matrix

The complete modern grid was rerun with revision 10: **275 native amd64 cases,
25 passes and 250 package-dependency installation failures**, with no
infrastructure errors. Every case inventory records the exact revision-10
integration package. Every failure stopped at installation with unmet or
unavailable dependencies; none was promoted to an upstream-runtime verdict.
All matching-target cases passed every recorded stage. Results and frozen logs:
`artifacts/compatibility/integration10-20261115/`; audit: `matrix-audit.json` in
the coverage validation directory.

A separate Debian 9 SDK 1.1.14/compiler probe passed installation, compilation,
execution, runtime-only execution and purge with integration 10. The container
recorded Python **3.5.3-1** / **3.5.3-1+deb9u5**. Template/restore/publish remain
explicitly not applicable for this historical compiler-only test. Evidence:
`artifacts/compatibility/legacy-integration10-20261115/`.

The ARM preparation added eight digest-pinned official images, totaling
324,731,392 bytes, with a verified private final receipt and no gaps. Four
images per architecture support prepared plans of 100 ARM64 and 76 ARM32 cases.
These are not execution results. The user deferred native ARM testing until
non-ARM work is complete and a later AWS runner is available. See [ARM
preparation](ARM.md#november-replacement-component-builds) for exact inputs.

### Real bundle migration with integration 10

The real .NET 8–11 bundle-to-component migration passed on **Debian 13 amd64**
and **Ubuntu 26.04 amd64**, including SDK 11.0.100 RC3 / runtime 11.0.0 RC3 to
final. Both runs installed the retained revision-3 bundles with integration 5,
compiled/published the console/native-library probe before migration, and then
installed the exact revision-8 components with integration 10.

Both passed all seven upgrade stages: old installation, old application builds,
the explicit APT migration, execution of pre-migration assemblies **and apphosts
without rebuilding**, builds with every new SDK, runtime-only execution after
SDK removal, and final purge. Exact application-owned SDK pins were unchanged;
the retired SDK pins correctly failed to resolve rather than being silently
rewritten. The three reviewed feature-to-baseline package downgrades were
explicitly allowed only in this pre-launch migration fixture. RC directories
were absent after the final packages configured.

Frozen package hashes, probes, image identities and full logs are under
`artifacts/validation/coverage-20261115/upgrades-integration10/` in
`debian13-bundle/` and `ubuntu26.04-bundle/`. These are scoped console/native
library migration results, not arbitrary legacy application certification.
Earlier failed attempts remain retained; no old payload was deleted.

The ordinary Debian 13 split-package upgrades for .NET 9 and 10 also passed
with integration 10, without allowing downgrades. Both retained baseline and
feature tracks upgraded, old published applications and apphosts ran without
rebuilding, all new SDKs built the probe, and runtime-only execution and purge
passed. These logs are `debian13-split9/` and `debian13-split10/` under the same
upgrade evidence directory. `upgrade-audit.json` records all four passing real
upgrade/migration cases. The optional probe is
[`scripts/smoke-real-upgrade.sh`](../scripts/smoke-real-upgrade.sh).

### Expanded public evidence — verification completed 2026-11-16

The root at `https://dotnet-vault.fis.bm/` now serves the expanded 308-cell grid:
**28 passes, 251 failures and 29 untested historical combinations**. This combines
the complete 275-cell modern grid with retained earlier experiments and the
updated Debian 9 legacy probe. The 250 modern failures are cross-target package
dependency failures, not claims that the corresponding upstream runtime cannot
run on those systems.

The export passed **1,823 local link checks** and a scan for configured private
values/credential markers. All **591 immutable files** were remotely verified
before the root switch. After CloudFront invalidation completed, **594 HTTPS
checks passed**, covering the root, every case page/log, data/styles/scripts and
both public signing keys against the pinned production fingerprint. No browser
visual QA was repeated for this evidence-only update of the existing renderer.

Immutable prefix:
`compatibility/816bd0fc1fb0f9ba0a520f65114c87d33cba278b1e6ea51121acfc84206e3e19/`.
Receipts: `artifacts/aws/site/publication-20261115-expanded.json` and
`artifacts/aws/site/http-verification-20261115-expanded.json`. Local export:
`artifacts/website/compatibility-20261115-expanded/`.

No old payloads were deleted and no APT snapshot was published. Cleanup remains
an explicit, separately reviewed operation with exact replacement mappings and
S3 version allowlists; `cleanup-readiness.json` records that status. Native ARM
execution is deferred by the user's instruction. Historical amd64 component
coverage, broader application workloads and production APT promotion/publication
still require work; the current console matrix is not general compatibility
certification. SDK 1.0.4's authoritative-checksum gap remains unresolved.

### 2026-11-16 — compatibility grid presentation

Changed the public matrix to OS rows and .NET line/SDK track/architecture columns,
with explicit package-target metadata. The main grid has 26 matching-target passes
and 62 untested cells (11 OS rows × 8 SDK-track columns). The 250 current
cross-target failures and three executed historical cases remain separately
accessible; all 308 original case pages and 279 logs are retained. No tests were
rerun or compatibility outcomes changed. Four focused website tests passed,
including isolation of cross-target failures from the main grid and counters.
The export passed 1,794 local link checks and the private-data scan.
The corrected page was published at the domain root under immutable prefix
`compatibility/4ea6592e223116aa0e63721d0aee3706d2dd26a974789dd37481e8d34ad2903d/`.
All 594 HTTPS checks passed after retrying a transient connection reset; both
public key encodings matched the pinned fingerprint. The four publisher tests
also passed. Receipts: `artifacts/aws/site/publication-20261116-readable.json`
and `artifacts/aws/site/http-verification-20261116-readable.json`.

### 2026-11-16 — grouped SDK-track headers

The main compatibility grid now has .NET-line column groups and Baseline/Feature
subheaders, with architecture labels and vertical group separators. A structural
check verified spans of 1/2/2/2/1 across .NET 1.1/8.0/9.0/10.0/11.0, totaling eight
track columns. Four focused site tests and 1,794 local link checks passed; the
private-data scan passed. No test outcomes or evidence were changed. Export:
`artifacts/website/compatibility-20261116-grouped/`.

The grouped-header export was published and all 594 HTTPS checks passed.
Active immutable prefix: `compatibility/149d4e2b400513cc75d20fe785fb476aeae8d6730e874db508a796d8ec599fa3/`.
Receipts: `artifacts/aws/site/publication-20261116-grouped.json` and
`artifacts/aws/site/http-verification-20261116-grouped.json`.

## Historical amd64 SDK tracks — 2026-11-17

Built 97 revision-11 component/metapackages from the frozen
`source/evidence/20261111T120124Z-675e39630640/catalog.json` and checksum-verified
local source archives. The two target sets use their existing integration
revision-10 packages. All 13 SDK dependency closures validate. Receipts, exact
package hashes, build logs and the explicit matrix configuration are under
`artifacts/validation/historical-20261117/`; the 99-file inventory includes the
two reused integration packages (2,133,652,206 bytes in total).

The split-package planner now admits the reviewed
`shared/Microsoft.AspNetCore.All` trees only for .NET Core 2.1/2.2, preserving
them alongside `Microsoft.AspNetCore.App` in the ASP.NET runtime component.
The runtime component has no SDK dependency. Tests cover preservation and
rejection of that tree on an unreviewed release line.

All 13 matching-OS Docker cases passed natively on amd64:

- Debian 10: SDK 2.1.818, 2.2.402, 3.0.103; baseline/feature pairs
  3.1.120/3.1.426, 5.0.104/5.0.408 and 6.0.136/6.0.428.
- Debian 12: baseline/feature pairs 6.0.136/6.0.428 and 7.0.120/7.0.410.

Each passed all ten stages: distro APT setup, package installation, host/version
check, console template, restore, build, run, publish, SDK removal/runtime-only
execution, and final purge. The console exercises ICU, SHA-256, RSA, gzip and
tasks. SDK 2 restores used the network; newer cases restored with package sources
cleared. OS images came from the preserved
`20261109T114201Z-b1d88a5cfbfd` manifest. Per-case evidence under
`artifacts/compatibility/historical-20261117/` records image identity, package
hashes, frozen probe hashes, dependency versions and full output. This does not
establish ASP.NET HTTP/TLS, arbitrary application, ARM or old-kernel compatibility.

The full suite passed **69 tests with no skips**, including isolated signed APT
and GPG integration tests, in `unit-tests-unrestricted.log`. The first sandboxed
attempt could not create GPG agent sockets; the successful run used disposable
keys in an environment permitting those sockets. After the website guard change,
all five focused website tests passed; `git diff --check` passed.

The website presentation configuration previously used distro names without the
`-amd64` suffix, while execution system IDs included it. As a result the grouped
export showed zero main-grid passes despite retaining successful case evidence.
Corrected mappings use exact system IDs, and unknown presentation target/package
references now fail before creating an export. The new export is checked for
**39 main-grid passes, zero main-grid failures, and 192 untested cells**, with
14 version groups and 21 real SDK-track columns. All selected catalog lines are
represented; no nonexistent feature track is invented. All 473 case pages and
292 logs remain available, including historical and cross-distro experiments.
The local verifier passed 2,480 links and the explicit private-value/secret scan.

Remaining historical gaps: SDK 1.0.4 still lacks an authoritative SHA-512;
the Ubuntu 16.04-specific .NET 1.1 input was not available locally; SDK 2.0's
`store/` and `additionalDeps/` layout still needs reviewed component handling.
The earlier Debian 9 SDK 1.1 compiler-only evidence remains unchanged. These are
acquisition/packaging gaps, not failed native-runtime tests. No payload cleanup,
ARM execution, APT production promotion or hosted GitLab pipeline occurred.

Published this reviewed export at `https://dotnet-vault.fis.bm/`; all **772 live
HTTPS checks passed**, including evidence hashes and both public key encodings
against the pinned fingerprint. Publication and verification receipts are
`artifacts/aws/site/publication-20261117-historical.json` and
`artifacts/aws/site/http-verification-20261117-historical.json`.

## Legacy recovery and HTTP/TLS expansion — 2026-11-18

This continuation retains all original results under the `20261117` acquisition
and build directories; the final archive rerun and website publication use
2026-11-18. No superseded payloads were removed.

SDK 2.0.3's unchanged `store/` and `additionalDeps/` trees are delivered in
`dotnet-runtime-store-2.0`. Integration revision 11 links them into SDK views.
The Ubuntu 16.04 revision-12 package set passed all ten stages, including a
separate check that every runtime-store path remains usable after SDK removal.
Evidence: `artifacts/compatibility/legacy-store-retention-20261117/`.

The Ubuntu-specific SDK 1.1.14 and runtime 1.1.13 archives were acquired,
upstream-SHA-512 verified and privately preserved with the final receipt in
`source/evidence/20261117T173445Z-ubuntu11-supplement/` (20 verified objects).
The SDK bundle contains both 1.0.1/1.1.13 resolvers and 1.0.16/1.1.13 runtimes.
A narrow reviewed bundle rule retains them. Combining its root host with the
standalone runtime still rejects conflicting bytes; the tested SDK-only plan
avoids that conflict without weakening the guard. The corrected compiler probe
explicitly selected SDK 1.1.14 and runtime 1.1.13 and passed on Ubuntu 16.04.
Template, restore and publish remain not applicable for this compiler-only case.
Evidence: `artifacts/compatibility/legacy-exact-runtime-20261117/`.

The historical cross-distro expansion ran 150 cases: all stopped at dependency
installation. These are package-target experiments, not evidence that .NET
cannot execute on those systems. Original logs are in
`artifacts/compatibility/{historical-cross,legacy-cross}-20261117/`.

Four isolated SDK 1.0.4 observations are explicitly outside verified packaging:

| Raw input and userspace | Observation |
| --- | --- |
| Debian-targeted tarball / Debian 9 | CoreCLR initialization failed; diagnostics retained |
| Debian-targeted tarball / Ubuntu 16.04 | CoreCLR initialization failed; diagnostics retained |
| Debian-targeted tarball / Debian 8 | Blocked during authenticated archive dependency setup; no runtime verdict |
| Ubuntu 16.04-targeted tarball / Ubuntu 16.04 | SDK 1.0.4 startup, bundled Roslyn compilation and execution using runtime 1.0.5 passed |

The matching Ubuntu input's local SHA-512 identifies bytes only; its provenance
is `artifacts/quarantine/sdk-1.0.4-ubuntu16.04/provenance.json`. Raw results and
logs are under `artifacts/validation/legacy-followup-20261117/unverified-*`.
The independently acquired Debian 8 image was privately preserved in
`source/containers/evidence/20261117T173651Z-8be6c365e167/`. No unverified .NET
tarball entered the verified source store or became a verified APT package.
These raw tests do not establish project restore, MSBuild or publish support.

The opt-in `aspnet_http_tls` workload adds Kestrel HTTP and independently forced
TLS 1.2 and TLS 1.3 requests to SDK 6+ cases. It restores/builds/publishes offline,
uses an ephemeral certificate pinned only in its own client, and repeats both
web and console execution after SDK removal. The original 31 matching-OS
cases all passed this expanded workload in
`artifacts/compatibility/http-tls-{pilot,remaining}-20261117/`. This does not test
public certificate chains, external NuGet, databases, arbitrary applications,
NativeAOT, or historical kernels.

Four additional amd64 profiles produced 317 packages and 43 dependency-closed
SDK-track sets under `artifacts/debs-shared/os-expansion-20261117/`, with
revision-13 components and revision-11 integration. Build receipts, package
hashes, frozen catalog and profiles are in
`artifacts/validation/os-expansion-20261117/`. The initial ten Debian 11 cases
failed at installation because the live security repository returned HTTP 404
for OS dependencies. The rerun uses signed Bullseye main/security archives and
the same independently preserved image. Its explicitly derived image manifest
records the parent manifest hash and recipe change; original acquisition and
failed-run receipts are unchanged. An intermediate manifest-definition mismatch
was also retained as infrastructure-error evidence, without executing .NET.

The full standard-library suite passed **75 tests without skips**, including
isolated signed APT and GPG integration coverage. Final log:
`artifacts/validation/os-expansion-20261117/unit-tests-final.log`.
Native ARM testing remains deferred as requested. No production APT promotion,
hosted GitLab pipeline run, or payload cleanup occurred in this continuation.

The final matching-OS expansion passed **43/43 cases**: Debian 11 (10), Ubuntu
18.04 (11), Ubuntu 20.04 (11), and Ubuntu 22.04 (11). SDK 6+ sets include the
HTTP/TLS workload. Results are in `artifacts/compatibility/os-expansion-first-20261117/`,
`os-expansion-second-20261117/`, and `os-expansion-debian11-archive-20261118/`;
the first directory retains the ten superseded live-repository failures.
`artifacts/validation/os-expansion-20261117/final-audit.json` summarizes scopes
and outcomes without replacing individual receipts.

The reviewed export `artifacts/website/compatibility-20261118-expanded/` has
**84 matching-OS passes, zero matching-OS failures, and 147 untested cells**.
Four unverified-input experiments remain separate from all package/grid counts.
The export preserves 957 package case pages plus four experiment pages and all
selected logs. All 4,830 local links passed, along with explicit private-value
and secret-marker scanning. The shared header now reads “Sourced from official
upstream .NET tarballs” to describe provenance without implying official-project
status. The local HTTP preview passed; interactive visual verification was
unavailable because the browser access host was unavailable.

Across the final 84 passing main-grid cells, scopes are: 58 console plus
HTTP/TLS cases, 24 console/native-library cases, and two legacy compiler cases.
The successful raw SDK 1.0.4 experiment is excluded from these totals.

Published at `https://dotnet-vault.fis.bm/` under immutable prefix
`compatibility/38cc4e9c22cb8f89137d30ee6a7bc4fca836c66b0128b7bc09a02d69727983f6/`.
All 1,456 immutable website objects were verified before the conditional root
switch. Supplemental parallel upload used the same create-only verification;
only the main publisher changed the root. CloudFront invalidation completed,
and **all 1,459 live HTTPS checks passed**, including exact page/log/asset hashes
and both public signing-key encodings against the pinned fingerprint.
Receipts: `artifacts/aws/site/publication-20261118-expanded.json` and
`artifacts/aws/site/http-verification-20261118-expanded.json`. The temporary
local preview server was stopped.

## Complete amd64 Docker grid — November 2026

The November 19 batch built 105 package sets and attempted all 147 previously
untested cells against the preserved amd64 Debian and Ubuntu images. An initial
profile added an extra curl dependency on two older distributions. The revised
profiles used the matching distro's curl package and passed all 14 affected
cells at revision 15. Both runs retain their original logs and package hashes in
`artifacts/compatibility/grid-completion-20261119/` and
`artifacts/compatibility/grid-native-curl-20261119/`.

With the prior evidence included, the main grid covers 231 attempted cells
across 11 OS versions and 21 SDK tracks. Of these, **163 passed** and
**68 failed**. The passes cover 115 console plus HTTP/TLS cases, 45
console/native-library cases, and three legacy compiler cases. Of the
failures, 24 stopped during package installation, 29 at host startup, and
15 during template creation. Template logs show missing usable OpenSSL
versions. No main-grid cells were untested or ended in infrastructure errors
or timeouts.

Ubuntu 16.04 amd64 passed the packaged SDK 1.0.4 probe with the bundled compiler
and runtime 1.0.5, including runtime-only execution after SDK removal and the
final purge. The Debian 9 package installed and failed at CoreCLR startup.
Both SDK 1.0.4 inputs were preserved under the private `accepted/` prefix with
the operator waiver and a verified storage receipt. Their upstream checksum
status remains unresolved. Native ARM evidence is pending.

The final local suite passed all 78 tests. The reviewed website export contains
648 evidence pages and their logs. It passed 3,892 local link checks and the
private-value scan. The browser access host was unavailable for a visual check.

The completed matrix was published at `https://dotnet-vault.fis.bm/` on
2026-11-23 under immutable prefix
`compatibility/c508520b1adb196e200c4284d188306cd904eae067ac184b1705f87f947bc5bc/`.
The publisher verified all 1,300 immutable files before switching the root.
CloudFront finished the invalidation, and all 1,304 HTTPS checks passed,
including the root page and both public signing key encodings. The receipts are
`artifacts/aws/site/publication-20261119-complete.json` and
`artifacts/aws/site/http-verification-20261119-complete.json`. APT publication
remains at the staging stage.

## Project homepage and APT guide — 2026-11-23

The domain root now explains the project and provides setup tabs for deb822
`.sources`, traditional `.list`, and optional APT preferences. The guide
uses signed staging snapshot templates. The compatibility matrix is linked
from the homepage and retains the 648 published case records and logs.

All 12 website tests, 4,547 local link checks, and 1,305 live HTTPS checks
passed. The tab script passed click and keyboard checks with a simulated DOM.
The browser access host was unavailable for visual verification. Publication
and HTTPS receipts are under `artifacts/aws/site/` with the label
`homepage-20261123`.

## Shared APT pool — 2026-11-24

The revision-8 .NET 10.0 amd64 build used SDK 10.0.115 and 10.0.404 and the
10.0.15 runtime. Debian 13 and Ubuntu 24.04 signed indexes referenced the
same 11 payload paths and SHA-256 hashes. The local pool contained 19 files
and occupied 422.80 MiB, compared with 845.58 MiB for the two complete suite
inputs. Each suite selected its own runtime dependency package and native ICU
library, `libicu76` on Debian and `libicu74` on Ubuntu.

Both containers installed the two SDK tracks through the signed local APT
repository. Each restored a console application with NuGet sources cleared,
built and ran it, purged the SDK installation, and ran the same application
after installing the runtime on its own. All 80 unit and integration tests
passed. The suite manifest, shared package checksums, frozen image digests and
logs are in `artifacts/validation/shared-pool-r8-20261124/`. This check covered
two amd64 suites through a local repository with a disposable signing key.

## Frozen amd64 APT release candidate — 2026-11-24

The November 24 catalog matched the previous version and artifact selections
in all 49 rows. The freeze includes the matching upstream metadata and target
profiles, and the archived audit covers 246 configured SDK and runtime
inputs. The 19 files and upload receipt were verified in the private
`evidence/20261124-release-candidate/` prefix. This includes provenance for
the operator-accepted SDK 1.0.4 input. Its Microsoft checksum remains unresolved.

All 12 amd64 suites built and signed with a disposable test key. The final
pool contains 271 `.deb` files totaling 3.643 GiB, compared with 14.499 GiB for
the separate suite inputs. The local audit verified 381 files and matched 181
SDK, runtime and ASP.NET Core package versions to the frozen catalog.

All 85 SDK-track cases passed through signed APT in 11 frozen Debian and
Ubuntu images. The 1.x cases exercised the legacy compiler. Later cases
restored, built, ran and published a console project. The .NET 6+ cases also
tested ASP.NET HTTP and TLS. Each case checked runtime-only execution and
purge. The two .NET 2.2 suites were rebuilt at revision 9 to include the
selected ASP.NET Core 2.2.8 archive alongside the framework files bundled
with SDK 2.2.402. Debian 10 and Ubuntu 18.04 both returned HTTP 200 using
ASP.NET Core 2.2.8 with the SDK installed and again after SDK removal.

The reviewed manifest, signed test repository, upload plan, exact package
hashes and logs are under `artifacts/validation/apt-candidate-20261124/`.
All 81 unit and integration tests passed. Native ARM execution remains
unverified. This was local signed APT validation, with public package delivery
requiring the S3 and HTTPS publication rehearsal.

The public compatibility export added the 85 signed APT cases and retained
the previous 648 cases and log bytes.
All 5,145 local links and 1,477 live HTTPS checks passed. Publication and
readback receipts are under `artifacts/aws/site/` with the label
`apt-candidate-20261124`.

## Frozen ARM APT compatibility matrix — 2026-11-24

The ARM run used the frozen November 24 catalog, a signed local APT
repository, and ten preserved Debian and Ubuntu images. The Graviton2 runner
executed ARM64 natively and armhf in 32-bit userspace on an ARM64 Linux kernel
without an emulator. Native ARM32 kernel behavior remains unverified.

| Suite | ARM64 passed | armhf passed |
| --- | ---: | ---: |
| Debian 10 | 7/9 | 9/9 |
| Debian 12 | 8/8 | 8/8 |
| Debian 13 | 7/7 | 5/5 |
| Ubuntu 24.04 | 7/7 | 5/5 |
| Ubuntu 26.04 | 7/7 | 3/5 |
| **Total** | **36/38** | **30/32** |

All four failures reproduced in fresh containers. On Debian 10 ARM64,
.NET Core SDKs 2.1.818 and 2.2.402 installed and restored, then Roslyn's
`csc.dll` exited with code 139 during compilation. On Ubuntu 26.04 armhf,
both .NET 9 SDK tracks installed and passed the host checks, then hit a bus
error during `dotnet new`. These results record the failing stages and do
not establish the underlying causes.

The audit matched all 70 cases to the frozen manifest and verified 330
distinct installed package files against the signed indexes and local pool.
The result and retry logs are under
`artifacts/validation/arm-run-20261124/remote/`. All 83 local unit and
integration tests passed.

The merged report groups AMD64, ARM64, and armhf in separate grids. Its
export retained the original 733 AMD64 cases and their log bytes. The
temporary instance, EBS volume, network, IAM role and input bucket were
removed after collecting the results.

The merged compatibility report passed 5,635 local link checks and 1,617
public HTTPS checks. Publication and
readback receipts are under `artifacts/aws/site/` with the label
`arm-run-20261124`.

## ARM grid expansion — 2026-11-24

The frozen catalog was tested against all 11 Debian and Ubuntu versions in the
amd64 grid. The expansion built experimental ARM package sets for 320 additional
OS, architecture, and SDK-track combinations. It reused nine completed build
receipts after the local session stopped. The image tool resumed from eight
verified archives and finished preserving the rest. The two Ubuntu 22.04 ARM
archives needed a separate acquisition with the registry digest and platform
specified.

The 22 preserved images ran on a Graviton2 ARM64 kernel. The armhf results cover
32-bit userspace on that kernel. Native 32-bit kernel behavior remains
unverified. This run skipped the six .NET 8 armhf cells on Debian 13,
Ubuntu 24.04, and Ubuntu 26.04 under the package profiles' time ABI guard.
The isolated time64 follow-up below tested those cells.

| Suite | New ARM64 cases passed | New armhf cases passed |
| --- | ---: | ---: |
| Debian 9 | 13/18 | 11/18 |
| Debian 10 | 9/9 | 4/9 |
| Debian 11 | 16/18 | 13/18 |
| Debian 12 | 3/10 | 3/10 |
| Debian 13 | 4/11 | 4/11 |
| Ubuntu 16.04 | 13/18 | 11/18 |
| Ubuntu 18.04 | 16/18 | 13/18 |
| Ubuntu 20.04 | 16/18 | 13/18 |
| Ubuntu 22.04 | 11/18 | 11/18 |
| Ubuntu 24.04 | 4/11 | 4/11 |
| Ubuntu 26.04 | 4/11 | 0/11 |
| **Total** | **109/160** | **87/160** |

All 33 initial installation failures came from the test profiles requesting
`libcurl4` on armhf in Debian 13, Ubuntu 24.04, and Ubuntu 26.04. The rechecks
used revision-19 native dependency packages that request `libcurl4t64`, with
the original SDK and runtime packages. All 33 rechecks installed and eight
passed. Both .NET 6 and .NET 7 tracks passed on Debian 13 and Ubuntu 24.04 armhf.
The same four tracks installed and started on Ubuntu 26.04 armhf, then
reported a bus error in `dotnet new`. The probes did not establish time ABI
compatibility or the cause of those bus errors.

The final 124 failures stopped at host startup (66), template creation (48),
or compilation (10). Debian 10 armhf .NET 9–11 installed, then reported the
missing `GLIBC_2.34` symbol version. On Debian 9 ARM64, .NET 10 and .NET 11
reported a missing `GLIBC_2.27` symbol version from `libcoreclr.so`. All 320
final cases passed the signed APT index and installation checks.

The two audits checked 690 distinct installed package files for the initial
run and 121 for the retry against their respective signed indexes. Both runs'
logs, manifests, and audits are in
`artifacts/validation/arm-grid-completion-20261124/`. All 84 unit and
integration tests passed. The merged site retains the previous 803 result
records and their log bytes, and adds the 320 new results. The site export
passed 7,875 local link checks.

The published matrix passed all 2,257 HTTPS checks after edge invalidation.
The publication receipts
use the label `arm-grid-completion-20261124`. The runner, EBS volume, temporary
network, IAM resources, and private test handoff bucket were removed after
collecting and auditing the results.

## .NET 8 armhf time64 follow-up — 2026-11-24

An isolated signed APT repository supplied .NET 8 armhf SDKs 8.0.134
(Baseline) and 8.0.428 (Feature) to the six previously untested cells.
Only the experimental profiles admitted these packages. The repository
profiles still enforce the time ABI guard. The containers used the
preserved armhf images on a Graviton2 ARM64 kernel.

| OS | Baseline | Feature |
| --- | --- | --- |
| Debian 12 control | Pass | Pass |
| Debian 13 | HTTPS certificate chain returned `NotTimeValid` | Same failure |
| Ubuntu 24.04 | HTTPS certificate chain returned `NotTimeValid` | Same failure |
| Ubuntu 26.04 | Bus error from `dotnet new` | Same failure |

All eight cases passed signed APT and installation. The local HTTPS probe
issued a certificate valid at the time of the test and trusted its
ephemeral CA through the client's certificate chain policy. The two
Debian 12 controls passed TLS 1.2 and 1.3, including the runtime-only
stage. The four `NotTimeValid` results match the symptom documented in
[Microsoft's ARM32 time64 report](https://github.com/dotnet/runtime/issues/101444).
The Ubuntu 26.04 cases stopped before the TLS probe. The bus error's
cause remains undetermined.

The audit verified 28 distinct installed packages against their signed
indexes. The fixtures, signed test repository, and eight case logs are in
`artifacts/validation/armhf-net8-time64-20261124/`. The compatibility
matrix adds the six new outcomes and preserves the earlier Debian 12
results.

The published matrix passed 2,269 HTTPS checks. The temporary runner and its dedicated AWS
resources were removed after the audit.

The current results are available at the permanent matrix address.
[ARM32 compatibility](https://dotnet-vault.fis.bm/compatibility.html#armhf)

## Signed APT publication rehearsal (2026-11-25)

The S3 publisher uploaded a signed Debian 13 amd64 fixture through the
existing CloudFront distribution at `/apt-rehearsal/20261125`. The fixture
contained two versions of a harmless package and used a disposable RSA
signing key. The production `/apt` probe continued to return HTTP 403.

- The first release passed HTTPS readback and APT downloads with both
  deb822 and traditional sources.
- The second upload was interrupted before `InRelease`, after the new
  canonical indexes and detached signatures were reachable over HTTPS.
  Fresh APT clients still read the first signature and its by-hash index.
- After resuming, both exact versions were listed and their downloads
  matched the signed checksums. The original by-hash indexes stayed
  reachable. A repeat upload reused the same S3 object versions. The
  local review also rejected a signed update that omitted the first package.
- Renewal extended signed validity from November 26 to November 30 with
  identical package and index bytes. Both APT source formats consumed
  the renewed release over HTTPS.
- A copy of `site/install.sh` pointed at the rehearsal URL and key passed
  in Debian 13 with APT 3.0.4 and Ubuntu 16.04 with APT 1.2.35 and
  `apt-transport-https`. Both containers installed the first version by
  exact version and then upgraded to the second. The Ubuntu run used a
  suite override to select the fixture's Debian 13 index.

The signed fixtures, stage receipt, HTTPS receipt and container logs are
in `artifacts/validation/apt-publication-20261125/`. This run exercised
the publication mechanics with fixture packages. The launch inventory
still needs its exact suite and architecture checks and production signing.

## Launch inventory audit (2026-11-25)

The refreshed Microsoft release metadata and all 49 product selections
match the November 24 freeze, including artifact URLs and hashes. The
12 configured suites use the same target profiles. The proposed manifest
contains 581 unique package files (9.19 GiB) across 22 suite and architecture
indexes. The audit traced each proposed package to its exact hash in the
signed test index and a passing install log for that suite and architecture.

| Architecture | Passing SDK-track cases | Cases withheld after a failed probe |
| --- | ---: | ---: |
| amd64 | 85 | 0 |
| ARM64 | 36 | 2 |
| armhf | 30 | 2 |

The candidate leaves out .NET Core 2.1 and 2.2 on Debian 10 ARM64 after
compiler failures and both .NET 9 tracks on Ubuntu 26.04 armhf after
template creation failed. The existing armhf time ABI profiles exclude
both .NET 8 tracks on Debian 13, Ubuntu 24.04, and Ubuntu 26.04. The armhf
evidence covers un-emulated 32-bit userspace on an ARM64 kernel.

The review retains the record of 22 catalog selections without an upstream
archive for the requested architecture. The Ubuntu 16.04 SDK 1.0.4 package
uses the operator-accepted input with its pinned local hash.

The combined manifest built successfully with a disposable signing key.
Signature and checksum verification matched all 581 files and 22 indexes
to the audit. Isolated APT clients accepted all 22 indexes and listed the
exact package sets. Production signing and upload followed during the first
public release.

The exact `manifest.json`, package hashes, per-case evidence in `audit.json`,
verification receipt and fresh catalog are under
`artifacts/validation/launch-inventory-20261125/`.

## First public APT release (2026-11-26)

The November 26 refresh matched all 49 approved product selections, artifact
URLs, and checksums. The upload resumed from 289 package files in S3 and
verified all 751 objects, including 581 distinct `.deb` files (9.19 GiB).
After CloudFront propagation, 170 metadata objects matched the locally
verified production release over HTTPS. Isolated APT clients authenticated
and read all 22 indexes across 12 suites and matched the exact audited
package lists and hashes.

The production installer passed in two disposable amd64 containers:

- Debian 13 with APT 3.0.4 automatically chose deb822 and the armored key.
  It installed `dotnet10` from the public repository and restored, built,
  and ran a console application with SDK 10.0.115. Image ID
  `sha256:9c6e381421d0f48d1b8133e573f33c185ee16cbf505eda9c4a8a4791b25ea8a6`.
- Ubuntu 16.04 with APT 1.2.35 automatically chose the one-line source and
  the binary key. It installed SDK 1.0.4 from the public repository and
  `dotnet --version` returned `1.0.4`. Image ID
  `sha256:1f1a2d56de1d604801a9671f301190704c25d604a416f59e03c04f5c6ffee0d6`.

The published inventory retains the launch audit exclusions and archive
gaps. The public APT checks validate the ARM indexes. The matching execution
evidence comes from the earlier architecture-specific matrix. Native 32-bit
ARM kernel behavior remains unverified.

After both install checks passed, the homepage was updated with the published
suites and setup instructions. HTTPS readback matched the homepage, its
explicit `/index.html` path, the compatibility matrix, `install.sh`, and
`site.js` to the reviewed site files.

The signed repository, November 26 refresh, upload and verification
receipts, and smoke logs are in `artifacts/validation/apt-release-20261125/`.

### Five-year metadata renewal (2026-11-26)

Re-signed the 12 published suites with the existing production key and set
`Valid-Until` to November 25, 2031 at 09:21:46 UTC. Only `Release`,
`Release.gpg`, and `InRelease` received new S3 versions. The remaining 715
objects retained their S3 versions, including both public keyrings, all
indexes, and all 581 packages.

HTTPS readback verified all 170 metadata objects. Isolated APT clients verified
all 22 suite and architecture indexes against the launch audit. All 85 local
tests passed. The renewed repository and receipts are in
`artifacts/validation/apt-renewal-20261126/`.

### Installer prerequisites on Ubuntu (2026-11-26)

The Ubuntu 24.04 amd64 image (`fe81560990fa`, APT 2.8.3) started with
`gpgv` and lacked `gpg`, `curl`, and the CA bundle. The installer added
`gpg`, `curl`, and `ca-certificates`, verified the Vault fingerprint,
and loaded the signed `ubuntu24.04` index through a deb822 source. A
repeat run skipped prerequisite installation.

The Ubuntu 16.04 amd64 image (`1f1a2d56de1d`, APT 1.2.35) had `gpg`.
The installer added `curl`, `ca-certificates`, and `apt-transport-https`,
then loaded the signed `ubuntu16.04` index through a one-line source.
Both checks ran in disposable containers. Logs are in
`artifacts/validation/install-bootstrap-20261126/`.

### Optional installer APT priorities (2026-11-26)

In disposable Debian 13 and Ubuntu 24.04 amd64 containers, default setup
left the preference file absent. Rerunning with `--deprioritize` installed
the documented rules and raised the tested Vault SDK version from priority
100 to 1001. On Ubuntu 24.04, the distro .NET 8 SDK versions fell from
priority 500 to 1, and APT selected the Vault version. Repeating the flagged
setup left the identical preference file in place. An edited preference
file was preserved with or without the flag. On Ubuntu 16.04 amd64, an
offline APT check with the retained signed index also showed the Vault SDK
priority rising from 100 to 1001. The full installer retry for that image
stopped during prerequisite setup when the Ubuntu mirror connection failed.
Logs are in `artifacts/validation/install-deprioritize-20261126/`.

A follow-up made pinning the default. In a fresh Debian 13 amd64 container,
`--no-deprioritize` skipped creating the preference file and kept the Vault
.NET 8 SDK at priority 100. A default run installed the documented rules
and raised it to 1001. Rerunning with `--no-deprioritize` or the previous
`--deprioritize` flag preserved the existing file. See
`artifacts/validation/install-priority-default-20261126/debian13.log`.

On Debian 13 amd64, `--remove` removed both Vault source filenames and
the preference file after a signed setup. APT stopped listing Vault .NET 8
versions. The installed package list, public keyring, and unrelated APT
files were preserved. In an offline Ubuntu 16.04 amd64 container, the
same command removed the legacy source and preferences. Repeated removal
succeeded in both environments. The Debian log is in
`artifacts/validation/install-remove-20261126/`.

### Distro jq in setup and integration metadata (2026-11-26)

Built revision 12 of `dotnet-integration` for all 12 suites and inspected
each package for `Depends: python3 (>= 3.5), jq`. In a disposable Debian 13
amd64 container, upgrading the integration package from revision 11 to 12
installed distro `jq`, `libjq1`, and `libonig5` through APT. In a separate
fresh container, `install.sh` installed the same packages, loaded the signed
Vault index, and skipped prerequisite installation on its second run. All 85
unit and integration tests passed. Builds and logs are in
`artifacts/validation/integration-jq-20261126/`.

## Revision 1 baseline — 2026-11-26

Rebuilt the frozen launch inventory at Debian revision 1 across 12 suites and
22 architecture indexes. The audit matched all 581 packages to the preliminary
release. The upstream payloads, provenance and maintainer scripts matched.
Generated files and directories received stricter write permissions.
`dotnet-integration` carries the distro `jq` dependency.

The signed candidate matrix recorded 85 amd64 passes, 36 ARM64 passes and
30 armhf passes. The armhf cases ran 32-bit userspace on a Graviton2 ARM64
kernel. All 581 packages appeared in a passing installation. Four additional
checks confirmed that Debian 10 ARM64 lacked .NET 2.1 and 2.2 SDK packages
and Ubuntu 26.04 armhf lacked both .NET 9 SDK tracks. All 85 unit and
integration tests passed.

Build, package audit, matrix and site export records are under
`artifacts/validation/launch-r1-20261126/`. The compatibility export contains
155 revision 1 case pages and their logs.

The production HTTPS checks matched all 22 signed APT indexes to the
audited inventory. Fresh Debian 13 amd64 installed revision 1 of the .NET
10 SDK and restored, built and ran a console app. Fresh Ubuntu 16.04
amd64 installed and started revision 1 of SDK 1.0.4 through the legacy
APT setup. Both installations verified revision 1 of `dotnet-integration`
and ran the distro `jq`.

The rolling website matched the reviewed export over HTTPS. The origin
listed exactly 155 case pages and 155 logs after versioned deletion of
2,258 superseded paths. The temporary ARM runner and its supporting
resources were removed and verified.

## Bash integration revision 2 — 2026-11-26

Builds of `dotnet-integration` revision 2 declare `jq (>= 1.5)` and
use Bash for layout management. All 85 project tests passed, including
the signing and isolated APT tests.

Targeted Docker checks used published revision 1 payloads and a local
revision 2 integration package. On Ubuntu 16.04 amd64, a fresh install
started SDK 1.0.4 with Bash 4.3 and jq 1.5. On Debian 9 amd64, the
upgrade from integration revision 1 preserved the ownership journal.
SDK 1.1.14 started with Bash 4.4 and jq 1.5 after Python was removed.
Both containers completed package removal and purge without Python.

On Debian 13 amd64, upgrading with .NET SDK 10.0.115 and 10.0.404
installed preserved the ownership journal. With Python removed, the
newer SDK restored, built, and ran a console application using Bash 5.2
and jq 1.7 for package integration. The SDKs and integration package
purged cleanly.

The public refresh used revision 1 for Bash integration across all 12
suites. HTTPS verification matched all 22 architecture indexes, both
keyrings, and all 12 replacement packages. A fresh Debian 13 amd64
container installed it through signed HTTPS APT with runtime 10.0.15.
The package declared `jq (>= 1.5)`, used the Bash helper, and purged
cleanly without Python. Release records are in
`artifacts/validation/integration-r1-bash-20261126/`.

## Revision 1 compatibility refresh with Bash integration — 2026-11-28

All 85 amd64 cases passed across the 12 suites using the frozen launch
images and the signed public release inventory. The cases exercised every
package in the amd64 indexes, covering 271 distinct packages. All 12
`InRelease` files and the 12 integration packages matched the public HTTPS
objects. Each passing case reported a Bash layout helper whose SHA-256
matched the helper extracted from its suite's signed package.

The only failed attempt was the Debian 10 ASP.NET Core 2.2 test. Its HTTP
probe invoked Python after the package had installed successfully. A Bash
loopback HTTP probe verified the HTTP response and selected framework on
Debian 10 and Ubuntu 18.04, both before and after SDK removal. No failure
was attributable to the packaged Bash integration scripts.

Reviewed results, original attempts, and audit records are in
`artifacts/validation/matrix-r1-bash-20261128/`.

On 2026-11-30, the same signed release passed 36 ARM64 cases and 30 armhf
cases on an AWS Graviton2 runner. The armhf cases used 32-bit userspace
on a 64-bit ARM kernel without emulation. A native 32-bit ARM kernel
remains unverified. Signed APT reconfirmed that Debian 10 ARM64 lacks the
.NET Core 2.1 and 2.2 SDKs and Ubuntu 26.04 armhf lacks both .NET 9 SDK tracks.
No ARM case failed because of the Bash integration scripts.

The combined audit recorded 151 passes and four package-unavailable results.
All 581 distinct packages in the 22 signed indexes were exercised by passing
cases. All 155 case pages and their logs retained their existing URLs in the
reviewed export. The temporary runner and its dedicated AWS resources were
removed and verified.

The rolling compatibility matrix was published at `/compatibility.html`.
All 321 HTTPS checks passed, covering the site assets, root URL, two public
keyrings, 155 case pages, and 155 logs. The origin contained exactly the
evidence paths in the reviewed export.

## Full independent candidate sweep — 2026-11-30

The sweep built packages from the frozen catalog and ran the SDK-track
combinations in fresh containers. The plan used the available upstream
SDKs and frozen OS images. Earlier test outcomes were excluded from
candidate selection. These isolated candidate packages used Debian revision 2.
The signed APT repository stayed at revision 1.

| Architecture | Cases | Passed | Failed |
| --- | ---: | ---: | ---: |
| amd64 | 231 | 163 | 68 |
| ARM64 | 198 | 145 | 53 |
| armhf | 198 | 121 | 77 |
| Total | 627 | 429 | 198 |

The Graviton2 runner exercised ARM64 natively and armhf userspace on a
64-bit ARM kernel without emulation. Native 32-bit ARM kernel behavior
remains unverified. Docker initially stalled before it started the first
test containers. A restart, verified image preloading, serialized
container creation, and higher temporary storage throughput let the full
run complete.

Of the 198 failures, 24 stopped at package installation, 95 at host
startup, 67 at template creation, and 12 during application compilation.
The failure logs showed no errors from the packaged Bash integration
helper. All 627 outcomes matched the frozen plans, per-case logs, and
package build receipts.

The comparison with the signed APT inventory found 278 passing
combinations without a published SDK. Those candidates are ready for
validation of their signed release packages. Evidence and the admission
shortlist are under `artifacts/validation/candidate-grid-20261130/`.

The rolling compatibility matrix and its 627 case pages and logs were
published and verified over HTTPS. The temporary ARM runner and its
dedicated AWS resources were removed and verified.

## Revision 1 candidate matrix rerun — 2026-12-01

The rerun rebuilt all 396 package sets at Debian revision 1 in fresh output
directories and executed the same 627 planned cases using the frozen catalog
and container images. The audit matched each case to its build receipt and
checked the package revisions, SHA-256 hashes, and logs. All 429 passes and
198 failures reproduced across amd64, ARM64, and armhf. The .NET 6.0 and 7.0
feature SDK cases on Ubuntu 26.04 armhf stopped with a bus error during host
startup. The November 30 run reached template creation in those cases. No
failure logs showed an error from the Bash integration package.

The ARM runner tested ARM64 natively and 32-bit armhf userspace on a 64-bit ARM
kernel without emulation. Native 32-bit ARM kernel behavior remains unverified.
The run plans, build receipts, and audit are under
`artifacts/validation/candidate-grid-r1-20261201/`. The reviewed export uses the
same case and log URLs for all 627 cells.

The revision 1 export replaced the rolling website evidence. HTTPS
verification matched all 1,256 published files to the export, including the
matrix page, results JSON, 627 case pages, and 627 logs. The temporary ARM
runner and its dedicated AWS resources were removed and verified.

## Complete revision 1 APT release — 2026-12-01

The full inventory includes every passing matrix combination in its matching
suite. The 279 additions comprise 79 amd64, 109 ARM64, and 91 armhf combinations.
The Ubuntu 16.04 .NET Core 2.0 entry was previously available through
`ubuntu16.04portable` and is now also available in `ubuntu16.04`.

The release was validated by installing its exact shared-pool packages
through signed APT indexes in the frozen Debian and Ubuntu containers.

| Architecture | Passing matrix cells | Other signed APT checks |
| --- | ---: | ---: |
| amd64 | 163 | 1 (Ubuntu 16.04 portable suite) |
| ARM64 | 145 | 0 |
| armhf | 121 | 0 |
| Total | 429 | 1 |

Eight Ubuntu 26.04 ARM64 runs encountered distro mirror connection failures.
They passed through Ubuntu's signed regional mirror with the same Vault
package bytes. ARM64 ran natively. The armhf tests ran un-emulated armhf
userspace on an ARM64 kernel. All 87 unit and integration tests passed.

The production signature covers the same package hashes and architecture
indexes tested in staging. All 1,337 pool files had successful signed APT
install evidence, including the 581 files retained from the earlier
inventory. HTTPS verification matched 242 index and signature files.
The run plans, raw logs, inventory audits, and publication receipts are under
`artifacts/validation/complete-r1-20261201/`. The temporary runner and its
dedicated AWS resources were removed and verified.

Isolated clients read all 34 production indexes over HTTPS and matched them
to the tested inventory. The live homepage and compatibility export matched
the reviewed files. Each of the 429 passes links to its signed APT test, and
the 198 failed combinations retain their qualification logs at the existing
case and log URLs.

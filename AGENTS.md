# Working on dotnet vault

## Purpose and scope

This project takes responsibility for delivering Microsoft's upstream .NET SDK/runtime tarballs as Debian-family packages, including both current development and legacy recovery. NuGet mirroring is out of scope.

- User policy changed on **2026-11-04**: select the newest official version per product major/minor, including **supported, EOL, RC and preview** releases. This supersedes the EOL-only policy and the temporary 8/9 exception.
- Preserve upstream lifecycle as descriptive metadata; never label an active or preview release EOL. Select by semantic version and exclude releases dated after `as_of`. A final release supersedes its prereleases; a higher patch preview is eligible. Future official preview lines require no admission allowlist, but new OS/dependency profiles still require review.
- Use Microsoft-published tarballs and checksums, not distro rebuilds. OS native dependencies still come from the matching distro; using upstream .NET does not remove all native dependencies.
- User policy on 2026-11-06 adds SDK tracks: SDK 3+ selects latest 1xx as `baseline` plus the newest distinct band as `feature`; SDK 1/2 use historical single selection. Never emit a duplicate feature package. Do not create/modify `global.json` or override normal SDK selection: both installed means the highest SDK is the default unless the user already pins it.
- SDK versions and runtime versions are separate numbering systems. Do not derive one from the other or only inspect a channel's `latest-sdk` field.
- Prefer Debian and derivatives. Use Ubuntu builds when a suitable Debian artifact is unavailable. Generic glibc builds are candidates for explicit distro profiles.
- Preserve amd64, ARM64 (`arm64` / `linux-arm64`) and ARM32 hard-float (`armhf` / `linux-arm`) SDK/runtime archives where listed. Keep architecture-specific mirror/build receipts; do not overwrite the initial amd64 receipts. Native compatibility requires separate evidence for each architecture. Do not infer ARM32 time ABI compatibility from amd64 or ARM64 results.
- User sequencing on **2026-11-24**: run the approved ARM compatibility matrix on temporary AWS infrastructure before the remaining APT publication rehearsal. Preserve architecture-specific test evidence. Record un-emulated armhf userspace on an ARM64 kernel as observed on that kernel. Native ARM32 kernel behavior remains unverified without a matching runner.
- Microsoft .NET Framework for Windows and Mono are separate compatibility tracks; do not silently add them to the native .NET archive.
- The source repository is [fisbm/dotnet-vault on GitHub](https://github.com/fisbm/dotnet-vault). CI runs through GitHub Actions using `.github/workflows/ci.yml`.

## Retention and go-live policy

- User policy agreed on **2026-11-11**: before the first public APT release, maintain the latest selected upstream versions per product major/minor and SDK track, rather than a complete historical patch archive. The initial public release is selected as of its release date. The compatibility website being public does not constitute APT go-live.
- Superseded development tarballs and package builds may be removed only after their replacement archives are acquired, upstream-checksum verified and preserved, and replacement packages pass the applicable validation. Keep explicit old-to-new replacement evidence for each product major/minor, SDK track, RID/architecture and package target; a newer major/minor is not a replacement for an older release line, and an amd64 result does not validate an ARM replacement.
- Retain catalog snapshots, upstream metadata, hashes, build/preservation receipts and test logs after payload cleanup. Preserve unresolved/quarantined checksum evidence, OS container images used for testing, signing material and unrelated selected legacy lines. Historical receipts describe historical state; do not rewrite them to claim deleted payloads remain available.
- Once APT goes live, keep published package versions in the APT pool and indexes and retain their provenance and signing records for reproducibility and rollback. This does not require backfilling Microsoft patch versions we never published.
- User decision on **2026-11-26**: replace the preliminary launch indexes with the same package inventory at Debian revision 1. Retain signed preliminary release records and immutable pool and index objects. Treat revision 1 as the public retention baseline. Export only revision 1 evidence for the reset compatibility matrix.
- User decision on **2026-12-01**: increment the Debian build revision only for an imminent APT release. Use the current release revision for compatibility reruns and isolated candidate builds. Use a new run directory to separate their evidence. Public logs must record the revision actually tested. The baseline is revision 1, and the next package release uses revision 2.
- Compatibility testing qualifies the release inventory. Include every passing distro, architecture, SDK line, and track in its matching signed APT suite. Validate the release packages and verify coverage against the live indexes before marking the release complete.
- Publish the compatibility website as rolling updates at stable paths, with the matrix at `/compatibility.html`. Keep the case pages and logs referenced by the current matrix. Do not create hash-named website snapshots.
- Cleanup is a separate, explicit operation using a reviewed allowlist of superseded objects and local files, never a whole-tree sync/delete or blanket S3 lifecycle expiration. In versioned S3, distinguish hiding current objects with delete markers from permanently removing object versions. Record what was removed and which verified replacements justify it. Do not delete anything during acquisition or as a fallback for upload conflicts.
- This supersedes earlier blanket retention of superseded pre-launch development payloads. Preserve them until the replacement/validation conditions above are met.

## Repository map

- `vault/policy.py`: official-upstream admission shared by download, packaging and repository checks.
- `vault/catalog.py`: Microsoft metadata discovery, stable/prerelease selection, artifact verification and inventory generation.
- `vault/mirror.py`: preferred artifact selection and bulk preservation receipts.
- `vault/sources.py`: authenticated preparation of `source/` and local-only build input verification.
- `vault/acquisition.py`: discovery, local collection and conditional, verified preservation to the private source bucket.
- `vault/packaging.py`: integration/metapackage construction and historical bundle fixtures.
- `vault/components.py`: canonical SDK-track/component planning, unchanged payload splitting and per-component provenance; CLI `build-set`.
- `vault/repository.py`: signed distro suites and the common APT package pool.
- `vault/compatibility.py`: opt-in Docker package matrix runner; frozen images, per-stage evidence and reports.
- `vault/compatibility_site.py`, `vault/website_publish.py`: public compatibility page export and publication at the existing domain root; export only selected public evidence, never source storage.
- `site/`: version the homepage source, shared assets and reviewed public export, including the compatibility matrix, case pages and redacted logs. Refresh from a separate export directory and publish with the existing S3 publisher.
- `vault/container_images.py`: independent official Debian/Ubuntu image acquisition and private source-bucket preservation.
- `config/compatibility.json`, `tests/compatibility/`: manual OS grid and application/compiler probes; see `docs/COMPATIBILITY-TESTING.md`.
- `vault/cli.py`: command-line entry points; run with `python3 -m vault`.
- `config/targets.json`: explicit candidate distro/RID/dependency profiles.
- `docs/COMPATIBILITY.md`: sourced OS bounds, exact SDK/runtime mapping and separate vault evidence. Reconcile selected versions on catalog refresh; retain pinned historical sources, architecture restrictions and unknown bounds.
- `catalog/releases.json`, `catalog/INVENTORY.md`: generated selection, not hand-maintained release tables.
- `catalog/ARCHIVE-STATUS.md`: historical local download verification report; not a claim that binaries are included in a clone.
- `tests/`: standard-library unit and integration tests.
- `scripts/smoke-sdk11.sh`: Debian 9 compiler/runtime smoke test.
- `scripts/smoke-modern.sh`, `scripts/smoke-sdk11.sh`: historical revision-2 checks.
- `scripts/smoke-shared.sh`, `scripts/smoke-shared-legacy.sh`: current shared-layout application and purge checks in disposable containers.
- `scripts/smoke-sdk-tracks.sh`: real baseline/feature SDK, template, application, runtime-only and purge checks in disposable targets.
- `scripts/smoke-component-lifecycle.sh`: split-package RC-to-final APT upgrade fixture in GitHub Actions.
- `scripts/smoke-package-lifecycle.sh`: tiny RC-to-final dpkg upgrade fixtures, also run in GitHub Actions.
- `scripts/smoke-parallel.sh`: Ubuntu 26.04 / upstream .NET 10 native-linkage and parallel-build fixture.
- `docs/`: recovery, compatibility, signing and validation records.
- `artifacts/` and `catalog/upstream/`: ignored local binaries, receipts, logs and metadata snapshots. Preserve evidence and keep binaries until the pre-launch replacement/validation conditions above are met; do not commit large binaries or delete the archive as routine cleanup.
- `source/`: sole local upstream payload store; only `.gitkeep` is tracked. `prepare-source` syncs the private source bucket, including signing backups. Never upload this directory to the public bucket or collect it in CI artifacts/caches. Historical `catalog/upstream/` evidence is retained; new metadata acquisition uses `source/upstream/`. Explicitly acquired OS container images belong separately under `source/containers/`, with frozen registry identities and storage checksums; they are not admitted .NET upstream tarballs.

## Implementation conventions

Use one agent for this project. Do not spawn subagents or delegate work to agent swarms. Automate builds, Docker tests and result collection with scripts in the project venv instead.

Build tools use Python 3.12+ and the standard library. Avoid adding dependencies unless they solve a concrete problem. Installed legacy packages must not require modern Python.

Every local build and CI job must create its own Python virtual environment (`python3 -m venv .venv`) and activate it before running the vault tools or tests. Use Python 3.12+ to create it, keep `.venv/` out of Git, and recreate it when changing Python versions. Install any future build dependencies only inside that environment; do not use system-wide pip or `--break-system-packages`. The installed package layout helper runs in Bash with the target distro's jq.

Keep the command-line interface reproducible and explicit about product, release line, RID and distro target. Read existing docs and implementation before changing conventions. Keep edits scoped to the requested work; preserve user changes.

Except for the explicitly pinned SDK 1.0.4 waiver below, package builds must read only `source/verified/sha512/<upstream-sha512>.tar.gz`, verify it against the selected catalog and fail on missing/corrupt files. No automatic network fetch, `--archive` override, or alternate cache is permitted in the build CLI. Explicit `fetch`/`mirror` acquisition writes to this same source tree. Prepare sources with authenticated AWS access before building; bucket names belong in local environment/CI secrets. Keep source directory permissions owner-only, including the locally synced private signing backup. Retire old cache copies only after verifying their replacement; preserve historical receipts and quarantined evidence.

## Archive integrity

- Use `acquire` for the complete discovery/download/preservation workflow. Keep each run's metadata, catalog and manifest frozen under `source/evidence/<run-id>/`. Resume upload failures against that same snapshot and bucket; a new discovery/download attempt gets a new run. Keep low-level fetch/mirror local-only and document that distinction.
- Preserve only catalog-admitted, upstream-checksum-verified archives and explicit dated provenance, plus the two explicitly operator-accepted SDK 1.0.4 inputs described below under their separate `accepted/` prefix. Never sync the entire source tree back to S3. Use conditional create-only writes with S3-validated SHA-256 and SSE-S3; verify remote length, checksum and version ID, including when reusing existing objects. Fail on conflicts rather than overwriting. Do not report preservation complete until the final receipt upload verifies. Preserve local downloads after failures and report missing/unverified selections explicitly.

- Fetch authoritative upstream metadata over HTTPS and retain its source URLs and digests.
- Include previews/RCs; exclude releases after the catalog's `as_of` date. Inspect both `sdk` and `sdks` entries. Encode prerelease separators as `~` in Debian versions so final releases upgrade correctly.
- Do not silently choose an older patch when the selected latest version lacks an artifact for an architecture.
- Verify downloads against the upstream digest before packaging and verify cached files again before reuse. Current tooling requires valid SHA-512.
- Preserve missing, malformed or conflicting checksum evidence. Never manufacture an authoritative checksum by hashing an unverified download. SDK 1.0.4 has an unresolved upstream checksum.
- User decision on **2026-11-19** supersedes the isolated-experiment restriction: accept the two retained SDK 1.0.4 tarballs for packaging and the ordinary compatibility grid. Pin their exact artifact records and local hashes in `vault/data/accepted-archives.json`; retain the original missing/malformed upstream checksum evidence and label provenance `operator-accepted`. Store these bytes separately under `source/accepted/sha512/`; never describe their local hashes as Microsoft checksums. No other checksum waiver is implied.
- Retain original licenses and third-party notices. Preserve payloads and provenance rather than silently rebuilding or patching upstream binaries.
- Keep platform distinctions: musl and Android/bionic archives are not Debian glibc runtimes; targeting/apphost packs are not complete runtimes.

## Packages and compatibility

Packages use standard names (`dotnet-sdk-<line>`, `dotnet-runtime-<line>`, `dotnet-sdk-<line>-feature`, component packs, templates, hosts and `aspnetcore-runtime-<line>`), with a shared `/usr/lib/dotnet` layout, `/usr/bin/dotnet` and `/etc/dotnet/install_location`. This intentionally replaces distro .NET delivery. The `dotnet-integration` package conflicts only with unversioned `dotnet-host` and `dotnet-common`; implemented versioned component names must not conflict with our own packages; it does not fabricate `Provides` for component contracts we have not implemented.

Package versions identify delivery as `<upstream>-<build-revision>+dotnet-vault+<target>`. `build-set` plans baseline and feature SDKs plus the selected standalone runtime together; it emits SDK-only, SDK-versioned `dotnet10` / `dotnet10-feature` metapackages. `build-meta --sdk` pins the exact SDK; the explicit SDK/runtime pair API is historical compatibility only. Runtime packages must not depend on SDKs/templates/targeting packs. Shared pack collisions select unchanged files from the highest SDK, with hashes and source recorded; same-identity runtime/host byte conflicts fail closed. Templates belong to separate track packages. Keep direct journaled pack-file links in SDK private roots (directory aliases break apphost link resolution), and link each SDK to its own template tree. Generated SDK-root links must not be included in immutable manifests. Validate the complete component dependency closure before signing a snapshot. Release `Suite` is `dotnet-vault` for APT listings; the CLI `--suite`, index path and `Codename` use the unqualified distro target, such as `debian13`.

The dpkg-owned original payloads live in `/usr/lib/dotnet/.packages/<package>`. `vault/data/layout.sh` registers their files into the common tree with a persistent ownership journal. Keep it compatible with Bash 4.3 and jq 1.5 for historical targets. Do not overwrite foreign or administrator-modified paths, follow unmanaged parent symlinks, or recursively delete the shared root. Maintainer scripts must not execute downloaded .NET binaries. Test install, upgrades, overlap, partial failures, removal, purge and host fallback in disposable roots/containers.

The newest installed upstream host (including previews) supplies the main command. `dotnet-vault-<major.minor>` launches an unchanged `dotnet` binary through a per-line host root sharing SDKs/runtimes/packs. Upstream rejects renamed host binaries. These launchers choose hosts, not SDK pins. User-owned `global.json` remains optional and respected; packages never generate one. The generated `dnx` entry point uses `dotnet dnx` and the same resolver; upstream dnx scripts stay preserved in payloads. Last payload removal cleans generated entry points; never infer ownership solely from matching filenames. APT preference changes are opt-in and must not modify the development host.

`artifacts/debs/` and the original receipts document the superseded private-layout revision-2 experiment. Preserve the receipts; old experimental package binaries are eligible only for explicit pre-launch cleanup under the retention policy above. New packages go in `artifacts/debs-shared/` and new receipts; old smoke evidence does not validate the shared layout.

Use distro-specific dependency profiles, root-owned package contents, safe tar extraction and compression readable by old dpkg. Build into a fresh output directory and keep existing package files intact. Increase the Debian revision for packaging changes being prepared for an imminent release.

Distinguish these claims in code and documentation:

1. An artifact is listed in metadata.
2. Its bytes were downloaded and verified.
3. A package built successfully.
4. It installs and starts on a named OS/architecture.
5. It restores, builds and runs an actual application there.

Do not promote a profile to general compatibility based on `--info` or one console program. Capture test scope, image digest, artifact hashes and dependency versions. Old libraries belong in a matching container/VM, not transplanted into modern system directories. EOL status does not change because a package is signed.

## APT publication

Never include actual S3 bucket names or AWS account identifiers in files intended for Git. Refer to storage as `(deb bucket)` and `(source bucket)`, including examples and policy templates. Keep deployment-specific values only in ignored local configuration/receipts or CI secrets. The public hostname and public signing fingerprint remain public.

Use the APT trust chain: signed `InRelease` and detached `Release.gpg`, index hashes and package hashes. Never add `trusted=yes`, unsigned publication fallbacks or global APT trust changes. Scope client trust with `signed-by`.

Publish the same public signing key as binary `dotnet-vault-archive-keyring.gpg` and ASCII-armored `dotnet-vault-archive-keyring.asc`, both at the repository root and within generated snapshots. Preserve traditional `.list` and modern deb822 `.sources` client examples; key encoding and source-list format are separate choices. Validate both encodings against the same fingerprint and keep secret material out of every repository upload.

Build and verify complete distro suite indexes before public deployment at the stable `/apt` URL. Use `build-set --shared-pool` and `repo-multi` for the release pipeline. A suite lists its own native dependency, integration and metapackages alongside explicitly selected shared payloads. Shared payload versions use `+dotnet-vault+shared.<fingerprint>`; differing bytes at one pool identity fail closed. Bump the build revision to replace a variant in the same suite at the same upstream version. Publish versioned payloads and hashed indexes before updating signed Release metadata. Keep older versions indexed after go-live. Production deployment requires applicable compatibility evidence.

Use an operator-owned signing identity for production. Keep private keys and credentials out of the repository. Tests use disposable keys and isolated GPG homes. Do not generate a production trust root, invent a public hostname or claim a public repository exists as part of local scaffolding. Existing user authorization governs any actual deployment.

The user-selected public hostname is `dotnet-vault.fis.bm`. The production OpenPGP signing identity must be exactly `Dotnet Vault <dotnet-vault@fis.bm>`, with at least ten years of validity from creation (including any signing subkey used for releases). Record and verify the actual full fingerprint and expiration when provisioning; the identity label alone is not proof of trust. This key is separate from the ACM HTTPS certificate.

The user explicitly authorized the private OpenPGP backup in the **root of the private `(source bucket)` S3 bucket** and syncing that bucket into ignored `source/`. The production primary fingerprint is `BC6B9EC6E41B46D8E3999E7BE55536702A9523FC`; both RSA-4096 primary and signing subkey expire on 2036-11-05. `dotnet-vault-signing-private.asc` and `dotnet-vault-signing-revocation.asc` are private source-bucket objects, never repository-bucket objects or Git files. The backup has no separate passphrase; S3 encryption and IAM control access. Source-bucket readers with access to the private key can sign releases. Import the local source backup into a temporary mode-0700 GPG home for signing, pin the expected fingerprint, and clean up the temporary keyring afterward. The protected source backup remains for subsequent builds. Only the public keyring may be published.

## Validation and handoff

For catalog selection, verification, packaging or signing changes, run:

```sh
python3 -m unittest discover -s tests -v
```

The suite requires `dpkg-deb`, `gpg`, `gpgv`, `apt-get` and `jq` for its integration coverage. Ensure those tests execute rather than silently accepting skipped integration coverage. The APT test uses temporary lists, sources, keys, cache and status; never point tests at host package state. GPG needs a local agent socket. Use a supported execution environment if a sandbox blocks that socket.

For legacy compatibility changes, run the relevant disposable container/VM checks and update `docs/VALIDATION.md` with the exact observed scope. Do not install historical runtimes or OS libraries into the development host for tests. Run focused checks appropriate to documentation-only changes rather than creating tests that merely repeat text.

GitHub Actions runs the same suite in the configured Python/Debian container. The normal test workflow must not mirror gigabytes of artifacts, publish archives or access production signing keys. Verify runs in the repository's Actions tab when available, and record local container checks separately.

When finishing work, report concrete changes, verification, unresolved archive gaps and any remaining publication requirements. Preserve the distinction between an initial working pipeline and a production service.

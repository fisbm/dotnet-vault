# Delivery and preservation architecture

Policy changed on 2026-11-04: deliver Microsoft's upstream binaries for **all** official SDK/runtime major/minor lines, including supported releases, EOL releases, previews and RCs. The archive also preserves legacy toolchains. The project source lives on GitHub. [fisbm/dotnet-vault](https://github.com/fisbm/dotnet-vault)

The project grew out of a failure in Ubuntu's .NET build that did not occur
with Microsoft's upstream binaries. The Vault takes responsibility for package
delivery while preserving those binaries. Its scope is native Linux .NET on
Debian-family systems. NuGet mirroring, Windows .NET Framework and Mono are
outside that scope. [Upstream runtime issue #130577](https://github.com/dotnet/runtime/issues/130577)

## Sources and selection

Microsoft's [release index](https://dotnetcli.blob.core.windows.net/dotnet/release-metadata/releases-index.json) supplies per-channel metadata. Read both `sdk` and `sdks`; select each product line independently with semantic-version ordering. Numeric prerelease identifiers sort numerically, a final release sorts after its RC, and a higher patch preview is eligible. Exclude future-dated releases. A missing architecture at the selected version remains missing; never silently choose an older patch.

Lifecycle is descriptive, not an admission gate. Catalog schema 5 marks entries `official-upstream` and retains their real upstream phase and support-end date. New preview channels are discovered on refresh, while distro dependency profiles remain explicit. SDK 3+ has two selections: latest 1xx baseline and latest distinct feature band. SDK 1/2 retain one historical selection. The catalog does not retain intermediate feature bands or every patch; see [SDK tracks](SDK-TRACKS.md).

`acquire` closes the preservation loop: freeze upstream metadata and selection in a dated source-tree run, collect missing verified archives, then conditionally create missing private-bucket objects. It reuses matching objects only after checking their checksum, size, encryption and version ID. Dated provenance and a verified final receipt establish preservation; local downloads alone do not. Resume uses the same frozen manifest and never overwrites conflicting objects. Discovery snapshots do not silently update the checked-in catalog. Missing architectures and unresolved checksums remain explicit gaps, with successful acquisitions still preserved. See [acquisition and retries](HOSTING.md#collect-and-preserve-updates).

Only Microsoft-published Debian/Ubuntu/glibc tarballs qualify. A tarball named for Ubuntu in Microsoft's manifest is still an upstream artifact, not Canonical's rebuilt package. Exclude musl, Android, Windows, macOS and auxiliary/composite variants from ordinary SDK/runtime selection. Verify authoritative SHA-512 before packaging and on local source reuse; retain metadata URLs and SHA-256. Metadata consistency is not an independent publisher signature. Preserve notices and original binaries.

Microsoft's authoritative checksum for SDK 1.0.4 remains unresolved. The two
retained SDK 1.0.4 inputs are pinned by exact artifact records and local
SHA-512 digests in [accepted-archives.json](../vault/data/accepted-archives.json).
Their bytes live under `source/accepted/sha512/` and their package provenance
records `operator-accepted`. Preserve the original missing or malformed
checksum evidence. All other admitted archives require an upstream checksum.

## Shared package ownership

Build input preparation is explicit. Independent builds can fetch from
Microsoft, and authorized maintainers can sync the private source bucket
with `prepare-source`. Both use ignored, owner-only `source/`. Builds verify
the selected archive in the content-addressed source store before packaging.
Generated packages, logs and receipts remain under `artifacts/`.
[Build instructions](BUILDING.md)

The component planner emits separate SDK tracks, host, hostfxr, native runtime dependencies, managed runtimes, targeting/apphost packs and track-specific templates. SDK-versioned metapackages select their corresponding SDK package. Runtime-only installations have no SDK dependency. A new patch upgrades the same package. Different lines can be installed together. Debian versions translate the prerelease hyphen to `~`, for example `11.0.100~rc.3.26522.148-7+dotnet-vault+debian13`, so the final release upgrades naturally.

SDK tarballs overlap standalone runtimes, packs, manifests and notices. `build-set` partitions both SDK tracks and the newest standalone runtime into a single common component set; original SDK/MSBuild/compiler and workload files remain with their SDK. Same-version runtime bytes must agree. Overlapping pack files come unchanged from the highest SDK, and each differing path is recorded with both hashes in provenance. Simply unpacking them over each other would let dpkg removal break another installed SDK. Each package therefore owns its original tree under `/usr/lib/dotnet/.packages/<package>`. A single `dotnet-integration` package depends on Python 3.5+ and `jq` and installs a layout manager. It exposes the union of registered files under `/usr/lib/dotnet` using individual relative symlinks. Highest bundled host version, then highest product version, then package name determine a consistent provider for duplicate paths. Removing a provider falls back to another registered copy.

The host is special: `/usr/lib/dotnet/dotnet` is an unchanged copy of the newest installed host, and `/usr/bin/dotnet` points there. `/etc/dotnet/install_location` and its architecture-qualified equivalent identify `/usr/lib/dotnet`. No .NET binary runs from a maintainer script. Each SDK private root has journaled links to its matching templates and direct links to common pack files so upstream SDK-relative discovery works. The public `dnx` wrapper delegates to `dotnet dnx` without selecting an SDK. Original licenses and third-party notices stay with each payload; provenance is also stored under `/usr/share/doc/<package>`.

`dotnet-vault-<major.minor>` wraps an unchanged host named `dotnet` under `/usr/lib/dotnet/.hosts/<line>/`. Microsoft rejects a renamed native executable. This root has the selected line's hostfxr and links to the shared SDK/runtime/pack directories. The commands select a host line, **not an SDK or application runtime pin**. Use `global.json` for the SDK and normal runtime configuration for application framework selection. The main host includes prereleases when they are newest; no automatic stable-only policy is applied.

Registration state and generated-file ownership live in `/var/lib/dotnet-integration/state.json`. The manager locks updates, preflights collisions, journals intent before mutation, and replaces files atomically. It refuses to overwrite foreign files, changed generated files or symlinked parent directories. Repeating configuration or removal is safe. It removes only recorded owned paths, then empty created directories; it never recursively removes `/usr/lib/dotnet`. Final payload removal removes the entry points even if `dotnet-integration` remains installed. Removing integration clears its empty state while its Python dependency is still available. A later purge also succeeds when Python has been removed.

On upgrades, old `postrm upgrade` does nothing; new `postinst configure` updates the registration. `postrm remove/purge/disappear` unregisters the payload. Interrupted configuration can be retried with `dpkg --configure -a` after correcting any reported collision. During dpkg unpack/configure, running builds may observe an incomplete upgrade, as with ordinary package updates; no transaction-wide zero-downtime guarantee is made.

## Replacing distro delivery

`dotnet-integration` conflicts with unversioned `dotnet-host` and `dotnet-common`. Implemented versioned component names no longer appear in that conflict list. Payload packages use standard names but do not pretend to satisfy all distro component contracts with synthetic `Provides`. There are no cross-line or cross-track `Breaks`/`Conflicts`; new patches replace the same package identity. Unknown distro layouts fail closed on filesystem collisions.

APT must remove the old component set or upgrade it coherently to these components. Do not force file overwrites. Foreign residual conffiles or manually extracted installations need explicit migration; see [migration](MIGRATION.md). Optional origin-scoped preferences favor our signed source and lower distro .NET priorities. The tools do not change host APT settings.

## Distro profiles and evidence

`config/targets.json` maps each product line and RID to native dependencies. Debian 9/10 and Ubuntu 16.04 retain legacy recovery profiles; Debian 12 covers .NET 6–9. Debian 13 and Ubuntu 24.04/26.04 have current 8–11 candidates. Generic glibc tarballs are shared upstream sources, but dependency names and compatibility are distro-specific. ARM32 time ABI limits remain independent of amd64/ARM64; see [compatibility](COMPATIBILITY.md) and [ARM](ARM.md).

Using Microsoft's binaries avoids distro rebuilding decisions for bundled components. It does not remove dependencies such as libc, OpenSSL and ICU. Do not transplant legacy system libraries into modern hosts. Native dependency versions, artifact hashes, OS image digests and actual workload results belong in [validation](VALIDATION.md); an archive listing or successful package build is not an execution test.

## Publication boundary

Each APT suite includes the integration package and validates the dependency
closure for its selected components. The repository builder requires
`shared-v1` layout and checks upstream admission and provenance before
signing the indexes. Client trust is scoped with `signed-by`.

The public APT archive went live on 2026-11-26. The revision 1 baseline
contains 581 package files across 12 suites and 22 architecture indexes.
Each published combination has scoped validation evidence. The public
compatibility matrix uses the stable `/compatibility.html` path and links to
per-case explanations and logs. [Release validation](VALIDATION.md#revision-1-baseline--2026-11-26)

## Repository map

| Path | Responsibility |
| --- | --- |
| `vault/cli.py`, `vault/policy.py`, `vault/catalog.py` | Command-line entry points, upstream admission and release selection. |
| `vault/mirror.py`, `vault/sources.py`, `vault/acquisition.py` | Local collection, source verification and private archive preservation. |
| `vault/components.py`, `vault/packaging.py`, `vault/data/layout.py` | Package construction, component provenance and installed layout management. |
| `vault/repository.py` | Signed APT suites and the shared pool. |
| `vault/compatibility.py`, `vault/container_images.py` | Docker matrix, OS image preservation and per-stage test evidence. |
| `vault/compatibility_site.py`, `vault/website_publish.py`, `site/` | Static website, reviewed evidence export and publication. |
| `config/`, `catalog/` | Distro and dependency profiles, matrix configuration, and generated release catalog. |
| `tests/`, `scripts/` | Unit and integration tests, application probes and smoke checks. |
| `source/`, `artifacts/` | Ignored upstream inputs and local build outputs, logs and receipts. |

# Linux compatibility matrix

OS sources reviewed 2026-11-04; SDK track selections reconciled 2026-11-11 for the versions in [the vault catalog](../catalog/INVENTORY.md). This documents the OS on which the SDK or runtime **executes**, not the framework an SDK can target. All bounds below describe upstream records unless explicitly marked as a vault test.

## Reading the bounds

- **Historical minimum** is the oldest version named in the reviewed support records for that release family. It is a recovery lead, not proof that the vault's selected final patch works there. Support tables change as distributions retire.
- **Listed versions** preserves the later upstream table, including gaps. `9+` means upstream specified a minimum without an upper bound; it does not certify every future Debian release. A comma-separated list does not imply support for intervening releases.
- **Highest named** is the newest OS version explicitly named in the later support list or its support-addition notes, not a hard compatibility maximum. Retired-OS sections supply historical leads separately. `Unknown` means the reviewed evidence does not establish an upper version. Known ABI restrictions are listed separately below.
- **Vault tested** describes an exact product, OS, architecture and test scope. A package build or an upstream support entry alone does not establish this. Current packages remain candidates.

These are **amd64/x64** tables. Other architectures need their own artifact and dependency checks, especially ARM32. The referenced documents also cover operating systems that this APT archive does not package.

See [ARM archive coverage](ARM.md) for separate ARM32/ARM64 SDK, runtime and ASP.NET availability, architecture-specific limits, preservation commands and validation gaps.

## Debian

| .NET runtime family | Historical minimum | Later upstream listed versions | Highest named in later support evidence | Sources |
| --- | --- | --- | --- | --- |
| Core 1.0 | 8.2 | 8.2+ | Unknown | [1.x][os1] |
| Core 1.1 | 8.2 | 8.2+ | Unknown; vault SDK test on 9 below | [1.x][os1] |
| Core 2.0 | 8.7 | 9, 8.7+ | 9 | [2.0][os2] |
| Core 2.1 | 8.7 | 9+ | Unknown | [early][early21], [later][os21] |
| Core 2.2 | 8.7 | 9 | 9 | [early][early22], [later][os22] |
| Core 3.0 | 9 | 9+ | Unknown | [3.0][os3] |
| Core 3.1 | 9 | 9+; explicitly adds 11 from 3.1.19 | 11 | [3.1][os31] |
| .NET 5.0 | 9 | 9+; explicitly adds 11 from 5.0.10 | 11 | [5.0][os5] |
| .NET 6.0 | 10 | 11, 12 | 12 | [early][early6], [later][os6] |
| .NET 7.0 | 10 | 11, 12 | 12 | [early][early7], [later][os7] |
| .NET 8.0 | 11 | 12, 13 | 13 | [early][early8], [later][os8] |
| .NET 9.0 | 12 | 12, 13 | 13 | [9.0][os9] |
| .NET 10.0 | 12 in installation guidance | 13 in release support table; installation guide also lists 12 | 13 | [10.0][os10], [Debian installation](https://learn.microsoft.com/en-us/dotnet/core/install/linux-debian) |
| .NET 11.0 RC | 13 in reviewed preview table | 13 | 13 | [11.0 RC][os11]; preview bounds may change |

The later 2.2 table names Debian 9 only. The vault's `debian10` profile for 2.2 is a **candidate outside that explicit list**. The 2026-11-17 native amd64 console test passed with SDK 2.2.402, but this is not evidence of upstream support on Debian 10. Likewise, the `debian10` profile for .NET 6 preserves an older recovery environment that disappeared from the later support list.

## Ubuntu

| .NET runtime family | Historical minimum | Later upstream listed versions | Highest explicitly named | Sources |
| --- | --- | --- | --- | --- |
| Core 1.0 | 14.04 | 16.04 | 16.04 | [initial release][initial1], [1.x][os1] |
| Core 1.1 | 14.04, in retired-OS section of shared 1.x table | 16.04, 18.04 | 18.04 | [1.x][os1] |
| Core 2.0 | 14.04 | 14.04, 16.04, 18.04 | 18.04 | [2.0][os2] |
| Core 2.1 | 14.04 | 16.04, 18.04, 20.04, 21.04 | 21.04 | [early][early21], [later][os21] |
| Core 2.2 | 14.04 | 16.04, 18.04, 18.10 | 18.10 | [early][early22], [later][os22] |
| Core 3.0 | 16.04 | 16.04+ | Unknown | [3.0][os3] |
| Core 3.1 | 16.04 | 18.04, 20.04, 21.04 | 21.04 | [early][early31], [later][os31] |
| .NET 5.0 | 16.04 | 16.04, 18.04, 20.04, 21.04 | 21.04 | [5.0][os5] |
| .NET 6.0 | 16.04 | 20.04, 22.04, 24.04 | 24.04 | [early][early6], [later][os6] |
| .NET 7.0 | 18.04 | 20.04, 22.04, 23.10, 24.04 | 24.04 | [early][early7], [later][os7] |
| .NET 8.0 | 20.04 | 22.04, 24.04, 26.04 | 26.04 | [early][early8], [later][os8] |
| .NET 9.0 | 22.04 | 22.04, 24.04, 26.04 | 26.04 | [9.0][os9] |
| .NET 10.0 | 22.04 in reviewed table | 22.04, 24.04, 26.04 | 26.04 | [10.0][os10] |
| .NET 11.0 RC | 22.04 in reviewed preview table | 22.04, 24.04, 26.04 | 26.04 | [11.0 RC][os11]; preview bounds may change |

For example, the early .NET 6 table explicitly listed Ubuntu 16.04; the later table does not. This is historical support evidence, not a claim that SDK 6.0.428 has been tested there. Upstream's .NET 7 table was updated after .NET 7's support end; its entries are a documentation snapshot, not evidence that support was extended.

## Exact SDK and runtime versions

Every selected SDK track and runtime line is covered below. Historical OS bounds are unchanged; a newly selected baseline SDK needs its own execution evidence. SDK numbering is independent of runtime numbering: in particular, SDK 2.0.3 does not bundle the separately selected runtime 2.0.9, and SDK 2.2.402 is associated with runtime 2.2.7, not 2.2.8. OS evidence for a runtime family is a starting point for SDK testing, not a substitute for restoring and building with that exact SDK.

| Product line | Selected standalone runtime | Selected SDK | Runtime association in SDK release metadata | Consult OS family |
| --- | --- | --- | --- | --- |
| 1.0 | 1.0.16 | baseline: 1.0.4 | baseline: 1.0.5 / 1.1.2 | Core 1.0 and 1.1; SDK checksum unresolved |
| 1.1 | 1.1.13 | baseline: 1.1.14 | baseline: 1.0.16 / 1.1.13 | Core 1.0 and 1.1; inspect chosen RID payload |
| 2.0 | 2.0.9 | baseline: 2.0.3 | baseline: 2.0.3 | Core 2.0 |
| 2.1 | 2.1.30 | baseline: 2.1.818 | baseline: 2.1.30 | Core 2.1 |
| 2.2 | 2.2.8 | baseline: 2.2.402 | baseline: 2.2.7 | Core 2.2 |
| 3.0 | 3.0.3 | baseline: 3.0.103 | baseline: 3.0.3 | Core 3.0 |
| 3.1 | 3.1.32 | baseline: 3.1.120; feature: 3.1.426 | baseline: 3.1.20; feature: 3.1.32 | Core 3.1 |
| 5.0 | 5.0.17 | baseline: 5.0.104; feature: 5.0.408 | baseline: 5.0.4; feature: 5.0.17 | .NET 5.0 |
| 6.0 | 6.0.36 | baseline: 6.0.136; feature: 6.0.428 | baseline: 6.0.36; feature: 6.0.36 | .NET 6.0 |
| 7.0 | 7.0.20 | baseline: 7.0.120; feature: 7.0.410 | baseline: 7.0.20; feature: 7.0.20 | .NET 7.0 |
| 8.0 | 8.0.34 | baseline: 8.0.134; feature: 8.0.428 | baseline: 8.0.34; feature: 8.0.34 | .NET 8.0 |
| 9.0 | 9.0.23 | baseline: 9.0.124; feature: 9.0.321 | baseline: 9.0.23; feature: 9.0.23 | .NET 9.0 |
| 10.0 | 10.0.15 | baseline: 10.0.115; feature: 10.0.404 | baseline: 10.0.15; feature: 10.0.15 | .NET 10.0 |
| 11.0 | 11.0.0 | baseline: 11.0.100 | baseline: 11.0.0 | .NET 11.0 |

Versions and SDK associations come from the [Microsoft release metadata index](https://dotnetcli.blob.core.windows.net/dotnet/release-metadata/releases-index.json) and its per-channel manifests, retained in the local `source/upstream/refresh-20261111-86045662/` snapshot (earlier `catalog/upstream/` evidence remains preserved) with digests in [releases.json](../catalog/releases.json). The two 1.x associations reflect entries across both upstream channels; they do not assert that every RID archive contains both runtimes. SDK 1.0.4 is not verified or packaged.

The November 10 release metadata now marks .NET 8 and 9 EOL and .NET 10 and 11 active. The pinned OS support sources above were reviewed earlier; the .NET 11 final selection does not itself validate new OS bounds or supersede earlier RC-only execution evidence. Newly selected patch versions require new package/application tests.

ASP.NET entries of these families are inventoried separately in [INVENTORY.md](../catalog/INVENTORY.md). Use the corresponding runtime OS table as a prerequisite, with **ASP.NET compatibility unverified** for every line. Core 1.x lacks standalone Linux ASP.NET runtime tarballs in the manifests, and 2.0 uses hosting/store bundles. No ASP.NET package or web-server integration has been validated by the vault.

## Other distributions and derivatives

These are the later upstream **named versions or open-ended minima**, not newly established compatibility ranges. Earlier retired versions can be found in each linked source. They are reference information for selecting a recovery userspace; the vault has no RPM or SUSE packaging profiles.

| Runtime family | Linux Mint | Fedora | RHEL | openSUSE / SLES | Source |
| --- | --- | --- | --- | --- | --- |
| Core 1.0 | 17 | 27 | 7 | Not specified for 1.0 in this later table | [1.x][os1] |
| Core 1.1 | 17 | 27, 28 | 7 | 42.3+ / not listed | [1.x][os1] |
| Core 2.0 | 17, 18 | 27, 28 | 6, 7 | 42.3+ / 12 SP2+ | [2.0][os2] |
| Core 2.1 | 17, 18 | 33+ | 7+ | 15+ / 12 SP2+ | [2.1][os21] |
| Core 2.2 | 17, 18 | 29, 30 | 6, 7 | 15+ / 12 SP2+ | [2.2][os22] |
| Core 3.0 | 18+ | 30+ | 6+; also explicitly 7, 8 | 15+ / 12 SP2+ | [3.0][os3] |
| Core 3.1 | 18+ | 33+ | 7+ | 15+ / 12 SP2+ | [3.1][os31] |
| .NET 5.0 | 18+ | 33+ | 7+ | 15+ / 12 SP2+ | [5.0][os5] |
| .NET 6.0 | Not listed | 39, 40 | 8, 9 | Leap 15.5, 15.6 / 12.5, 15.5, 15.6 | [6.0][os6] |
| .NET 7.0 | Not listed | 39, 40 | 7, 8, 9 | Leap 15.5, 15.6 / 15.4, 15.5 | [7.0][os7] |
| .NET 8.0 | Not listed | 43, 44 | 8, 9, 10 | Leap 16.0 / 15.7, 16.0 | [8.0][os8] |
| .NET 9.0 | Not listed | 43, 44 | 8, 9, 10 | Leap 16.0 / 15.7, 16.0 | [9.0][os9] |
| .NET 10.0 | Not listed | 43, 44 | 8, 9, 10 | Leap 16.0 / 15.7, 16.0 | [10.0][os10] |
| .NET 11.0 RC | Not listed | 44, 45 | 8, 9, 10 | Leap 16.0 / 15.7, 16.0 | [11.0 RC][os11] |

For Linux Mint releases not explicitly listed, LMDE, Pop!_OS, Raspberry Pi OS and other derivatives, record the actual Debian/Ubuntu base version, architecture, native library versions and test outcome. `ID_LIKE=debian` alone establishes no minimum or maximum. In particular, Raspberry Pi OS needs ARM-specific evidence. Alpine uses musl and is outside this vault's glibc/APT artifact selection; its versions in upstream tables do not apply to our packages.

## Known native-library and architecture limits

| Scope | Documented constraint | Effect on recovery |
| --- | --- | --- |
| Core 1.x | Distro-specific artifacts and old native dependencies; the original release lists ICU, OpenSSL 1.0, curl and unwind dependencies | Match the exact RID and userspace; no general modern-Debian claim follows. [Original dependencies][initial1] |
| Core 3.1 and .NET 5 | Require OpenSSL 1.x; Ubuntu 22.04 supplies OpenSSL 3 instead | The upstream notes explicitly rule out an ordinary OpenSSL-3-only userspace. Use an older matching container/VM; there is no universal numeric OS maximum across distributions. [3.1][os31], [5.0][os5] |
| .NET 6/7, portable glibc | Documented glibc baseline: x64 2.17; Arm64 2.23; Arm32 2.23 for 6, 2.27 for 7 | A libc floor is only one dependency, not proof of full OS compatibility. [6][os6], [7][os7] |
| .NET 8, portable glibc | Documented glibc baseline 2.23 | Same distinction between a library floor and supported distro versions. [8][os8] |
| .NET 6–8, Microsoft portable ARM32 | Requires the older 32-bit time ABI; latest named Debian/Ubuntu versions for this ABI are Debian 12 / Ubuntu 22.04 | Do not apply the amd64 table's Debian 13 or Ubuntu 24.04+ entries to these ARM32 binaries. [6][os6], [7][os7], [8][os8], [upstream explanation][time64] |
| .NET 9, Microsoft portable ARM32 | glibc baseline 2.35 and time64 compatibility; earliest named OSes Debian 12 / Ubuntu 22.04 | A real architecture-specific minimum. .NET 9 x64/Arm64 instead have a documented glibc floor of 2.23. [9][os9], [upstream explanation][time64] |

No hard amd64 OS maximum has been established by vault testing for any selected line. A successful startup does not prove TLS, globalization, native interop, restore, or application correctness. Keep old OS libraries inside the matching container/VM, rather than installing them into modern host system directories.

## Shared-layout transition

The current packages use the shared layout described in [ARCHITECTURE.md](ARCHITECTURE.md). Historical revision-2 tests below establish their recorded workload scope only, not validation of the replacement layout. Current shared-layout evidence is recorded separately in [VALIDATION.md](VALIDATION.md).

Debian 13 and Ubuntu 24.04/26.04 profiles cover 8–11, but **explicitly reject .NET 8 ARM32** because of the known time ABI boundary. .NET 9–11 ARM32 and current ARM64 packages remain candidates without native execution evidence. Older lines still require their matching userspace; sharing an install prefix does not make old native dependencies work on new distributions.

## Historical vault evidence and package targets

| Exact products | OS / architecture tested | Observed result |
| --- | --- | --- |
| SDK 1.1.14, bundled runtime 1.1.13 | Debian 9 / amd64 | APT installation, SDK startup, bundled Roslyn compilation and execution; no general MSBuild/restore test |
| SDK 8.0.427, separate runtime 8.0.33 | Debian 12 / amd64 | APT installation, console project creation, offline restore, build and execution with separate runtime launcher |
| SDK 9.0.320, separate runtime 9.0.22 | Debian 12 / amd64 | Same console restore/build/run test |
| Every other product/OS/architecture combination | Unverified | Archive verification and package construction are not execution tests |

See [VALIDATION.md](VALIDATION.md) for dates, image digests, commands and scope. These successes establish neither a lower nor an upper OS boundary. Candidate recipes in [targets.json](../config/targets.json) remain narrower than the upstream lists and now include Debian 9–13 and Ubuntu 16.04–26.04, with explicit release-line and architecture restrictions. A listed upstream OS does not automatically have a vault package or APT suite.

## Maintaining this document

When refreshing the catalog, reconcile the exact-version table with selected SDK/runtime versions and SDK `runtime-version` metadata. Review source changes before updating bounds. Record each new test against an exact artifact hash, distro release, architecture, container image digest or VM image, installed dependency versions and command/result log. Record failures with their cause; absence from an upstream support table is not itself a failed compatibility test.

The later OS tables below are pinned to upstream commit `ecab73977111148e1ba2745ba41ca6bfeb565298`, retrieved 2026-11-03. Historical links pin separate snapshots near the corresponding release launch. This retains old recovery leads when mutable upstream pages remove retired distributions. These sources describe .NET upstream, although this project's hosting is GitLab.

[os1]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/1.0/1.0-supported-os.md
[initial1]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/1.0/1.0.0.md
[os2]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/2.0/2.0-supported-os.md
[os21]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/2.1/2.1-supported-os.md
[os22]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/2.2/2.2-supported-os.md
[os3]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/3.0/3.0-supported-os.md
[os31]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/3.1/3.1-supported-os.md
[os5]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/5.0/5.0-supported-os.md
[os6]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/6.0/supported-os.md
[os7]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/7.0/supported-os.md
[os8]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/8.0/supported-os.md
[os9]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/9.0/supported-os.md
[early21]: https://github.com/dotnet/core/blob/51c2ee17df1b9ed9e96aa8fc1ab81d6540c9bcca/release-notes/2.1/2.1-supported-os.md
[early22]: https://github.com/dotnet/core/blob/bd7102fa07af71d1d094abb32b001ce540b48ecf/release-notes/2.2/2.2-supported-os.md
[early31]: https://github.com/dotnet/core/blob/4b6510cb4e37ff9e9a123d88bb62fb7ca31704c3/release-notes/3.1/3.1-supported-os.md
[early6]: https://github.com/dotnet/core/blob/8c3ee126a52169a578f4e859836ebd6332b2fe18/release-notes/6.0/supported-os.md
[early7]: https://github.com/dotnet/core/blob/e50ca074c56b0618ca0ab20b40a7f26b158cb4ad/release-notes/7.0/supported-os.md
[early8]: https://github.com/dotnet/core/blob/849cba3dd33611f1aa30739067f6787eb82255a9/release-notes/8.0/supported-os.md
[time64]: https://github.com/dotnet/core/discussions/9285

[os10]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/10.0/supported-os.md
[os11]: https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/11.0/supported-os.md

## Repeatable cross-OS experiments

Use the [manual Docker matrix scaffold](COMPATIBILITY-TESTING.md) to test explicit
package sets against independently preserved Debian and Ubuntu images. Its
stage-level results distinguish dependency installation, host startup, actual
application/compiler execution and cleanup. The [2026-11-10 validation record](VALIDATION.md#manual-docker-compatibility-scaffold--2026-11-10)
contains the initial observed cases; the configured grid itself is not evidence
of compatibility and does not change approved build profiles.

## Additional amd64 recovery candidates — 2026-11-18

New explicit profiles cover Debian 11 (.NET 3.1, 5–8), Ubuntu 18.04 (.NET 2.1, 2.2, 3.0, 3.1, 5–7), Ubuntu 20.04 (.NET 2.1, 3.1, 5–8), and Ubuntu 22.04 (.NET 6–11). These are recovery/testing candidates, not extensions of upstream support. Native dependencies are resolved from the matching distribution; ICU versions are respectively 67, 60, 66 and 70, with OpenSSL 1.1 on the first three and OpenSSL 3 on Ubuntu 22.04. Their exact outcomes and scope are recorded in [VALIDATION.md](VALIDATION.md).

The explicitly unverified Ubuntu 16.04 SDK 1.0.4 tarball passed SDK startup, direct bundled-compiler compilation and execution with runtime 1.0.5 in an isolated amd64 container. This is separate from verified package compatibility and does not establish project restore/build/publish support. The Debian-targeted tarball failed CoreCLR startup on Debian 9 and Ubuntu 16.04; Debian 8 dependency setup was blocked by archive authentication. No SDK 1.0.4 checksum was promoted to authoritative provenance.

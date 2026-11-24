# ARM archive coverage

Selection audit: 2026-11-11, preserved on 2026-11-14, against [releases.json](../catalog/releases.json). ARM64 (`arm64`, upstream RID `linux-arm64`) and 32-bit ARM hard-float (`armhf`, upstream RID `linux-arm`) are separate archive targets. The architecture describes the installed userspace as well as the CPU; a 64-bit-capable board can run a 32-bit OS.

## Artifact availability

### First releases and Linux x86

Microsoft describes [.NET Core 2.1](https://devblogs.microsoft.com/dotnet/announcing-net-core-2-1/) as the first release with supported Linux ARM32. Earlier **2.0 ARM32 container images existed in preview**, as documented in the [2.1 RC1 announcement](https://devblogs.microsoft.com/dotnet/announcing-net-core-2-1-rc-1/); absence from this vault's selected tarball catalog does not mean ARM work began at 2.1. Official Linux ARM64 support arrived with [.NET Core 3.0](https://learn.microsoft.com/en-us/dotnet/core/whats-new/dotnet-core-3-0#arm64-linux-support). The preserved 2.1/2.2 ARM64 artifacts predate that supported-platform milestone.

The local upstream release manifests contain no non-Windows `*-x86` SDK/runtime/ASP.NET artifacts. Microsoft did distribute **Windows x86** packages; the [2.1 platform list](https://devblogs.microsoft.com/dotnet/announcing-net-core-2-1/) explicitly distinguishes Windows x86 from Linux x64/ARM32. Thus this Linux vault currently has no official 32-bit Intel/AMD payload to package as `i386`. Generic architecture handling in the tooling does not establish artifact availability. This finding does not rule out separate community ports or Mono.

`Listed` means the selected latest patch has a matching glibc Linux artifact and a syntactically valid upstream SHA-512 in the catalog. It does **not** mean downloaded, checksum-verified, packaged or tested. `Absent` means no matching artifact in this catalog, not proof that no historical/community build ever existed.

| Product line | ARM32 SDK | ARM64 SDK | ARM32 runtime | ARM64 runtime | ARM32 ASP.NET | ARM64 ASP.NET |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0 | Absent | Absent | Absent | Absent | Absent | Absent |
| 1.1 | Absent | Absent | Absent | Absent | Absent | Absent |
| 2.0 | Absent | Absent | Absent | Absent | Absent | Absent |
| 2.1 | Listed | Listed | Listed | Listed | Listed | Absent |
| 2.2 | Listed | Listed | Listed | Listed | Listed | Absent |
| 3.0 | Listed | Listed | Listed | Listed | Listed | Listed |
| 3.1 | Listed | Listed | Listed | Listed | Listed | Listed |
| 5.0 | Listed | Listed | Listed | Listed | Listed | Listed |
| 6.0 | Listed | Listed | Listed | Listed | Listed | Listed |
| 7.0 | Listed | Listed | Listed | Listed | Listed | Listed |
| 8.0 | Listed | Listed | Listed | Listed | Listed | Listed |
| 9.0 | Listed | Listed | Listed | Listed | Listed | Listed |
| 10.0 | Listed | Listed | Listed | Listed | Listed | Listed |
| 11.0 | Listed | Listed | Listed | Listed | Listed | Listed |

There are **29 selected SDK/runtime archives per ARM architecture**: 18 SDK-track selections and 11 runtimes, 58 altogether. Including ASP.NET, the frozen acquisition verified and preserved **38 ARM64 archives** (9 ASP.NET) and **40 ARM32 archives** (11 ASP.NET). The line table combines baseline/feature availability; the counts include each distinct selected SDK track. Preservation is not execution evidence. Exact selected SDK/runtime versions and their associations are in [COMPATIBILITY.md](COMPATIBILITY.md#exact-sdk-and-runtime-versions); URLs, RIDs and checksums are in the catalog. Missing architectures must not cause automatic fallback to an older patch.

Artifact availability and official OS support are separate. For example, the catalog lists ARM64 SDK/runtime artifacts for 2.1 and 2.2, while the reviewed [2.1](https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/2.1/2.1-supported-os.md) and [2.2](https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/2.2/2.2-supported-os.md) Debian/Ubuntu tables name x64 and ARM32 only. Do not infer official ARM64 OS bounds from those amd64 rows.

## OS and ABI boundaries

The main [compatibility matrix](COMPATIBILITY.md) records native-library floors and historical OS evidence. Its main distro tables are amd64-specific; use architecture-qualified upstream entries for ARM.

| Architecture / runtime | Debian and Ubuntu evidence | Limitation |
| --- | --- | --- |
| ARM32, Core 2.1/2.2 | Later upstream notes specify Debian 9 and Ubuntu 16.04 minima | Earlier launch tables said Ubuntu 18.04. Keep the snapshot and exact patch attached to a claim; no vault ARM test establishes a minimum. See the sources above and the historical links in the main matrix. |
| ARM64, Core 2.1/2.2 | No ARM64 bounds established by the reviewed Debian/Ubuntu support tables | Listed artifacts need separate validation. |
| ARM64, Core 3.0 | Linux kernel 4.14 or later | The [3.0 announcement](https://devblogs.microsoft.com/dotnet/announcing-net-core-3-0/) notes that Ubuntu 18.04 meets this requirement while its 16.04 comparison does not. A distro userspace version alone does not establish the running kernel version. |
| ARM32/ARM64, Core 3.0–.NET 9 | Architecture entries and libc floors are available in the per-release sources linked from the main matrix | Review OS list, native dependencies and ABI notes together; a libc floor alone is insufficient. |
| Microsoft portable ARM32, .NET 6–8 | Debian 12 / Ubuntu 22.04 are the latest named versions for the older time ABI | Do not use the amd64 table to claim compatibility with Debian 13 or Ubuntu 24.04+. |
| Microsoft portable ARM32, .NET 9 | Debian 12 / Ubuntu 22.04 are the earliest named versions; glibc baseline 2.35 | Uses the newer time64 ABI; older ARM32 userspaces are not interchangeable. |

The .NET 8/9 ARM32 boundary is documented in [Microsoft's time64 explanation](https://github.com/dotnet/core/discussions/9285) and the [8.0](https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/8.0/supported-os.md) / [9.0](https://github.com/dotnet/core/blob/ecab73977111148e1ba2745ba41ca6bfeb565298/release-notes/9.0/supported-os.md) OS matrices. It does not impose the same boundary on ARM64.

Record a Raspberry Pi installation's exact OS release and userspace architecture instead of treating the board model as a compatibility guarantee. Raspberry Pi OS derivatives and CPU instruction requirements need explicit validation; an `armhf` label alone is not a promise for every older Pi.

## Historical shared-layout packages

The 2026-11-04 selection adds .NET 10 and 11 RC on both ARM architectures. Their 8 SDK/runtime tarballs were SHA-512 verified and are repackaged for Debian 13 candidates. New shared packages live under `artifacts/debs-shared/`; no ARM binaries have been executed in this work. The common integration package is required. Debian 13 and Ubuntu 24.04/26.04 profiles reject .NET 8 ARM32 because of its old time ABI.

The original 2026-11-03 ARM receipts and revision-2 packages remain historical evidence. They are not overwritten; use the new receipt filenames below for refreshes.

## Preservation and packaging

The CLI already accepts both architectures. Use distinct receipts so an ARM run does not overwrite the existing amd64 verification record:

```sh
python3 -m vault mirror --architecture arm64 \
  --receipt artifacts/mirror-receipt-current-arm64.json
python3 -m vault mirror --architecture armhf \
  --receipt artifacts/mirror-receipt-current-armhf.json
```

Both commands select SDKs and runtimes. With this catalog, the six absent Core 1.0/1.1/2.0 product entries per architecture will be recorded as unavailable and produce exit status 2 even if all 29 available SDK/runtime selections verify. Read each receipt rather than interpreting exit status 2 as total failure.

The `debian12` candidate profile accepts `linux-arm` and `linux-arm64` for SDK/runtime 6–9. The `debian10` profile now also accepts both ARM RIDs for Core 2.1–3.1 and .NET 5–6. All declared Debian 10 dependencies were found in Debian's archived indexes for both architectures; this is package-availability evidence, not an installation or ABI test. The local ARM collection uses Debian 10 for Core 2.1–3.1/.NET 5, and Debian 12 for .NET 6–9.

Build examples after mirroring (supply the real maintainer identity):

```sh
python3 -m vault build-set 3.1 --rid linux-arm64 --target debian10 \
  --maintainer 'Your Name <you@example.org>'
python3 -m vault build runtime 8.0 --rid linux-arm --target debian12 \
  --maintainer 'Your Name <you@example.org>'
```

Packages cannot be overwritten. If a matching shared-layout candidate already exists under `artifacts/debs-shared/`, use it or increment `--revision` for a new packaging build. Historical development candidates retained the placeholder maintainer `Dotnet Vault Development <development@example.invalid>`. The November replacement builds use `Dotnet Vault <dotnet-vault@fis.bm>`; that metadata alone does not constitute publication.

## Validation status

Collection completed on 2026-11-03: **all 36 listed ARM SDK/runtime archives are SHA-512 verified**, with **36 revision-2 candidate packages** under `artifacts/debs/`. The original availability table above describes catalog coverage; preservation and package results are recorded separately in [ARCHIVE-STATUS.md](../catalog/ARCHIVE-STATUS.md). Architecture-specific mirror/build receipts are retained under `artifacts/`. Each build rechecked the archive hash and checked the host ELF class/machine against its package architecture.

A temporary signed APT repository containing real Core 2.1 runtime packages passed isolated index updates and package selection for amd64, ARM64 and ARM32. **No ARM package has been installed or executed by the vault.** The development host is x86_64. Application smoke tests still cover amd64 only; see [VALIDATION.md](VALIDATION.md).

For each preserved ARM artifact, retain checksum verification and an architecture-specific receipt. For each package/OS pair, validate installation, SDK restore/build, execution, globalization, TLS and relevant native dependencies on matching ARM hardware or a native ARM runner. Record exact OS, architecture, image digest, dependency versions and scope. Emulated smoke tests, if added, must be identified as emulated and cannot establish native ARM compatibility on their own.

## November replacement component builds

On 2026-11-15 the frozen November 11 selection produced **191 ARM64** and
**149 ARM32 architecture-specific component/metapackages**. These counts exclude
the shared `Architecture: all` integration package. Four canonical integration
revision-10 packages serve the four modern targets; duplicate historical
revision-9 integration builds are not included in the current package inventory.

| Candidate target | ARM64 selected lines built | ARM32 selected lines built |
| --- | --- | --- |
| Debian 12 | 8.0, 9.0 | 8.0, 9.0 |
| Debian 13 | 8.0, 9.0, 10.0, 11.0 | 9.0, 10.0, 11.0 |
| Ubuntu 24.04 | 8.0, 9.0, 10.0, 11.0 | 9.0, 10.0, 11.0 |
| Ubuntu 26.04 | 8.0, 9.0, 10.0, 11.0 | 9.0, 10.0, 11.0 |

Builds include each available baseline/feature SDK track, with no duplicate
feature SDK for 11.0. Upstream SHA-512 was rechecked during each offline build.
The audit verified all package SHA-256 hashes, the ELF class/machine of all
25 ARM host components, and complete internal component dependency closure.
It retained architecture-specific build receipts under
`artifacts/validation/coverage-20261115/builds/`; the canonical current inventory
and closure audit are `current-modern-packages.json` and
`component-closure.json` in that validation directory.

**No ARM payload was executed.** The available Docker context is local amd64;
no native ARM runner is configured. These builds and structural checks do not
establish installation, time ABI, restore/build/run or application compatibility.
The ARM32 .NET 8 exclusion on newer targets remains enforced. Old ARM packages
and source payloads remain retained pending native replacement evidence and
reviewed cleanup.

Eight additional official base images were saved and privately preserved on
November 15: Debian 12/13 and Ubuntu 24.04/26.04, each for ARM64 and ARM32 v7.
Each pull used the selected platform's immutable registry digest. The independent
Docker archives total **324,731,392 bytes**; all **10 remote objects**, including
the manifest and final receipt, have verified checksums and version IDs. No
image gaps were observed. Frozen manifest:
`source/containers/evidence/20261115T182634Z-a266e080265c/manifest.json`.
The separate audit is `artifacts/validation/coverage-20261115/arm-image-audit.json`.

Prepared, **unexecuted** configurations in that validation directory contain
100 ARM64 combinations (`arm64-matrix.json`, 25 SDK sets × four images) and
76 ARM32 combinations (`armhf-matrix.json`, 19 SDK sets × four images). The
matching `*-plan.json` files are plan output only, not compatibility results.
Use the frozen ARM image manifest above with the manual runner on suitable
hardware and a new output directory. Exact execution mode must be recorded for
each architecture; an ARM64 instance alone does not establish native ARM32
compatibility.

The user explicitly deferred native ARM execution on 2026-11-15, planning to
rent an AWS ARM instance when the remaining non-ARM work is complete. No
instance was provisioned or emulation installed during this preparation.

`artifacts/validation/coverage-20261115/arm-handoff-files.json` records an explicit
331-file handoff allowlist with hashes. It includes the package dependency
closures required by the ARM matrix, pinned image archives/manifest, probe and
tool code, and configurations. It excludes credentials, signing backups and a
whole-source-directory sync. Nothing was transferred to an AWS instance.

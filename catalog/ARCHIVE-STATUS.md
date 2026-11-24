# Local archive status

**Historical baseline:** the tables below describe the 2026-11-03 EOL/early-admission selection and revision-2 private packages. Policy changed on 2026-11-04 to include every official line, including supported and preview/RC releases, using a shared installation. Current metadata is in [INVENTORY.md](INVENTORY.md); new package evidence is recorded separately at the end of this file.

Collection checked on 2026-11-03T13:07:15.717955+00:00. Catalog selection: 2026-11-03.

23 of 24 selected amd64 SDK/runtime archives were downloaded and verified against upstream SHA-512 (2,187,018,651 bytes).

Admission is EOL by default, with .NET 8 and 9 admitted early on 2026-11-03 at the project owner's request. Their actual lifecycle remains maintenance. .NET 10 is excluded. Newer stable patches are selected on metadata refresh.

The verified binaries live in the local ignored `artifacts/cache/` directory; they are not embedded in this source tree or hosted publicly. Preserve this directory and `catalog/upstream/` in the archive backup. The per-file local receipt is `artifacts/mirror-receipt.json`.

| Product | Version | RID | Download verification | Admission |
| --- | --- | --- | --- | --- |
| runtime | 1.0.16 | ubuntu.16.04-x64 | verified | eol |
| runtime | 1.1.13 | debian.9-x64 | verified | eol |
| runtime | 2.0.9 | linux-x64 | verified | eol |
| runtime | 2.1.30 | linux-x64 | verified | eol |
| runtime | 2.2.8 | linux-x64 | verified | eol |
| runtime | 3.0.3 | linux-x64 | verified | eol |
| runtime | 3.1.32 | linux-x64 | verified | eol |
| runtime | 5.0.17 | linux-x64 | verified | eol |
| runtime | 6.0.36 | linux-x64 | verified | eol |
| runtime | 7.0.20 | linux-x64 | verified | eol |
| runtime | 8.0.33 | linux-x64 | verified | user-approved-early |
| runtime | 9.0.22 | linux-x64 | verified | user-approved-early |
| sdk | 1.0.4 | debian-x64 | unresolved | eol |
| sdk | 1.1.14 | debian.9-x64 | verified | eol |
| sdk | 2.0.3 | linux-x64 | verified | eol |
| sdk | 2.1.818 | linux-x64 | verified | eol |
| sdk | 2.2.402 | linux-x64 | verified | eol |
| sdk | 3.0.103 | linux-x64 | verified | eol |
| sdk | 3.1.426 | linux-x64 | verified | eol |
| sdk | 5.0.408 | linux-x64 | verified | eol |
| sdk | 6.0.428 | linux-x64 | verified | eol |
| sdk | 7.0.410 | linux-x64 | verified | eol |
| sdk | 8.0.427 | linux-x64 | verified | user-approved-early |
| sdk | 9.0.320 | linux-x64 | verified | user-approved-early |

SDK 1.0.4 is preserved separately as **unverified** under `artifacts/quarantine/`. Its chosen Debian artifact has an incomplete upstream checksum. The computed local digest is only an identifier, not an authoritative checksum. This copy cannot enter package builds or signed repositories.

Package builds and OS execution tests are separate evidence; consult [validation](../docs/VALIDATION.md).

## ARM collection

Collected on 2026-11-03. All **36 listed ARM SDK/runtime archives** were downloaded and verified against upstream SHA-512, and all 36 have revision-2 candidate Debian packages. The local archive now contains **59 verified SDK/runtime archives and 59 candidate packages** across amd64, ARM64 and ARM32.

| Architecture | Verified archives | Candidate packages | Verified archive bytes | Missing catalog entries |
| --- | --- | --- | --- | --- |
| arm64 | 18 | 18 | 1,629,499,529 | 6 |
| armhf | 18 | 18 | 1,666,036,285 | 6 |

Each ARM architecture lacks SDK/runtime artifacts for selected Core 1.0, 1.1 and 2.0. These are recorded as unavailable; no earlier patch was substituted. ASP.NET remains inventory-only.

Local receipts: `artifacts/mirror-receipt-arm64.json`, `artifacts/mirror-receipt-armhf.json`, `artifacts/build-receipt-arm64.json`, and `artifacts/build-receipt-armhf.json`. The original amd64 receipts remain unchanged. Each ARM build receipt includes its archive SHA-512, package SHA-256, ELF class/machine and unverified execution status.

| Product | Version | Target | ARM64 | ARM32 |
| --- | --- | --- | --- | --- |
| runtime | 2.1.30 | debian10 | Verified / candidate built | Verified / candidate built |
| runtime | 2.2.8 | debian10 | Verified / candidate built | Verified / candidate built |
| runtime | 3.0.3 | debian10 | Verified / candidate built | Verified / candidate built |
| runtime | 3.1.32 | debian10 | Verified / candidate built | Verified / candidate built |
| runtime | 5.0.17 | debian10 | Verified / candidate built | Verified / candidate built |
| runtime | 6.0.36 | debian12 | Verified / candidate built | Verified / candidate built |
| runtime | 7.0.20 | debian12 | Verified / candidate built | Verified / candidate built |
| runtime | 8.0.33 | debian12 | Verified / candidate built | Verified / candidate built |
| runtime | 9.0.22 | debian12 | Verified / candidate built | Verified / candidate built |
| sdk | 2.1.818 | debian10 | Verified / candidate built | Verified / candidate built |
| sdk | 2.2.402 | debian10 | Verified / candidate built | Verified / candidate built |
| sdk | 3.0.103 | debian10 | Verified / candidate built | Verified / candidate built |
| sdk | 3.1.426 | debian10 | Verified / candidate built | Verified / candidate built |
| sdk | 5.0.408 | debian10 | Verified / candidate built | Verified / candidate built |
| sdk | 6.0.428 | debian12 | Verified / candidate built | Verified / candidate built |
| sdk | 7.0.410 | debian12 | Verified / candidate built | Verified / candidate built |
| sdk | 8.0.427 | debian12 | Verified / candidate built | Verified / candidate built |
| sdk | 9.0.320 | debian12 | Verified / candidate built | Verified / candidate built |

Payload host architectures and package control fields were checked without executing ARM code. A temporary signed repository with real Core 2.1 runtime packages passed isolated APT updates and architecture-specific selection for amd64, arm64 and armhf. **No ARM installation or execution test has run.** See [ARM coverage](../docs/ARM.md) and [validation](../docs/VALIDATION.md).

## Shared-layout collection — 2026-11-04

The current selection includes supported and preview/RC releases. Microsoft SDK **10.0.403** / runtime **10.0.14**, and SDK **11.0.100-rc.3.26522.148** / runtime **11.0.0-rc.3.26522.148**, were verified for amd64, ARM64 and ARM32: **12 new archives**, bringing the SDK/runtime total to **71**.

| Architecture | Verified SDK/runtime archives | Unresolved | Unavailable selected entries |
| --- | --- | --- | --- |
| amd64 | 27 | SDK 1.0.4 checksum | 0 |
| arm64 | 22 | 0 | Six Core 1.0/1.1/2.0 SDK/runtime entries |
| armhf | 22 | 0 | Six Core 1.0/1.1/2.0 SDK/runtime entries |

All 71 verified selections have new shared-layout candidate packages. Additional amd64 builds for Debian 13 and Ubuntu 26.04 bring the total to **83 payload packages plus seven integration packages** in `artifacts/debs-shared/`. Their package names omit `vault`; payloads use revision 3 and integration uses revision 5. Earlier private-layout packages and receipts are retained unchanged. New receipts are `artifacts/mirror-receipt-current-{architecture}.json` and `artifacts/build-receipt-shared.json`, with architecture-specific build receipts alongside it.

Debian 13 and Ubuntu 26.04 amd64 passed shared SDK 8–11 console/build and cleanup tests; Debian 9 amd64 passed the shared SDK 1.1 compiler/runtime check. ARM execution remains unverified. Exact scope, images and logs are in [VALIDATION.md](../docs/VALIDATION.md). These are local preservation/build results, not a public repository or blanket compatibility certification.

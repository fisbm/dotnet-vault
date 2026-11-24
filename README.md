# Dotnet Vault

Dotnet Vault packages Microsoft's upstream .NET SDKs and runtimes as signed
APT packages for Debian and Ubuntu. It covers current toolchains and legacy
releases needed to maintain older applications. The catalog selects the newest
official runtime in each major/minor line. For SDK 3 and later it selects the
latest 1xx baseline and, when available, the newest distinct feature band.
Supported releases, end-of-life releases, previews and release candidates are
eligible.

This repository includes the release catalog, packaging and signing tools,
compatibility tests and public website source. To install packages or see what
has been tested on your distro and architecture, see the [APT setup guide](https://dotnet-vault.fis.bm/#apt-setup)
and [compatibility matrix](https://dotnet-vault.fis.bm/compatibility.html).

Only the maintainers can publish updates to the public website or APT archive.
Website updates require private deployment credentials, and APT releases
require the private signing key. We do not accept external commits or pull
requests into this repository. You're welcome to use the code to build and
host your own vault with your own signing key and hosting credentials.
[Build your own vault](docs/BUILDING.md)

## Documentation

| Document | What it covers |
| --- | --- |
| [Architecture](docs/ARCHITECTURE.md) | Project motivation, release selection, shared package layout and repository map. |
| [Building](docs/BUILDING.md) | Build packages from upstream tarballs and sign an independent local APT repository. |
| [SDK tracks](docs/SDK-TRACKS.md) | Baseline and feature SDKs, metapackages and component ownership. |
| [Migration](docs/MIGRATION.md) | Replacing distro packages, APT priorities, runtime discovery and cleanup. |
| [Recovery](docs/RECOVERY.md) | Rebuilding inherited applications in an isolated environment. |
| [Compatibility](docs/COMPATIBILITY.md) | Upstream OS bounds, dependency limits and the scope of Vault testing. |
| [ARM](docs/ARM.md) | ARM64 and armhf archive coverage, packaging and test limits. |
| [Compatibility testing](docs/COMPATIBILITY-TESTING.md) | Running the Docker matrix and exporting public test results. |
| [Validation](docs/VALIDATION.md) | Dated build, execution, upgrade and release evidence. |
| [Publishing](docs/PUBLISHING.md) | Signing APT suites, publishing updates and configuring clients. |
| [Hosting](docs/HOSTING.md) | Source preservation, private storage, HTTPS serving and retention. |
| [Website source](site/README.md) | Editing and regenerating the static website. |
| [Catalog inventory](catalog/INVENTORY.md) | Generated list of selected SDK and runtime releases. |
| [Archive status](catalog/ARCHIVE-STATUS.md) | Historical verification records and upstream archive gaps. |

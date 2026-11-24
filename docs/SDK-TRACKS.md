# SDK tracks and component packages

The baseline package, for example `dotnet-sdk-10.0`, contains the latest 1xx SDK patch. `dotnet-sdk-10.0-feature` contains the newest distinct feature band, currently 10.0.404. `dotnet10` and `dotnet10-feature` are SDK-versioned metapackages depending on the corresponding SDK at its exact package version. Intermediate bands are not selected. When only 1xx exists, as with the current .NET 11.0.100 selection, there is no feature package.

This rule applies from SDK 3 onward. SDK 1 and 2 retain one historical latest-per-line selection because their numbering and runtime associations predate the modern policy. Runtime selection remains latest per major/minor, independently of SDK selection. Preview ordering, future-date exclusion, lifecycle metadata and missing-architecture rules apply to each track separately. A 1xx label describes a feature band, not a promise that upstream will service it indefinitely.

## Selection and installation

| Installed SDK packages | Default without a user SDK pin |
| --- | --- |
| `dotnet-sdk-10.0` | 10.0.115 |
| `dotnet-sdk-10.0-feature` | 10.0.404 |
| Both | 10.0.404 |

The unmodified .NET resolver chooses the SDK. Packages never write `global.json`, set SDK roll-forward policy, or force the baseline. An existing user pin still applies. Another higher installed SDK, including an eligible preview, can win across release lines under normal .NET rules. Host launchers such as `dotnet-vault-10.0` choose a host, not an SDK. `dnx` delegates to `dotnet dnx` and therefore uses the same SDK resolver; original upstream root scripts are retained as provenance payloads.

Each SDK keeps its own compiler, MSBuild, SDK tasks and versioned workload manifests. Installing a feature SDK does not replace the baseline SDK's MSBuild. Shared native runtime libraries still come from distro dependency profiles; no tarball binary is rebuilt.

`build-set` generates the metapackages alongside the SDKs. Nonzero minor
lines keep the minor in the metapackage name, for example `dotnet3.1`.
`build-meta --sdk PATH --maintainer 'Name <email>'` can generate one from
an existing SDK package. The explicit `--runtime` pair mode is retained for
historical bundle fixtures. Removing a metapackage alone leaves its
dependencies installed until they are explicitly removed or APT removes
them through a reviewed `autoremove`.

## Package ownership

| Package | Contents / dependency contract |
| --- | --- |
| `dotnet-host-<line>` | Unchanged upstream host; depends on native runtime dependencies |
| `dotnet-hostfxr-<line>` | Versioned host resolver; depends on host |
| `dotnet-runtime-deps-<line>` | Distro native library dependencies; no upstream payload |
| `dotnet-runtime-<line>` | `Microsoft.NETCore.App`; depends on hostfxr and runtime-deps |
| `aspnetcore-runtime-<line>` | ASP.NET shared framework; depends on .NET runtime |
| `dotnet-targeting-pack-<line>` | Supplied .NET reference pack |
| `aspnetcore-targeting-pack-<line>` | Supplied ASP.NET reference pack |
| `dotnet-apphost-pack-<line>` | Supplied apphost pack |
| `netstandard-targeting-pack-2.1` | NETStandard reference pack, when present |
| `dotnet-templates-<line>` / `-feature` | Each SDK track's original template archives |
| `dotnet-sdk-<line>` / `-feature` | That track's SDK; depends on its common components, exact templates and CA certificates |

Only components actually supplied by admitted archives are emitted. An unfamiliar upstream directory or pack fails the build for review. Older hosting-only ASP.NET archives are not silently treated as complete runtimes. Historical layouts still need split-package validation; their previous bundle tests remain separate evidence.

The .NET 11 runtime archive also includes a root `dnx` script. Runtime builds
preserve that original script in the host package without adding an SDK
dependency. The layout manager generates the public `dnx` entry point as usual;
using SDK commands still requires an installed SDK.

`build-set` takes one or more lines and plans all their selected SDK tracks plus newest standalone runtimes together. Build lines sharing packs in one invocation, for example:

```sh
python3 -m vault build-set 9.0 10.0 --rid linux-x64 --target debian13 \
  --output artifacts/debs-shared/debian13 \
  --maintainer 'Dotnet Vault <dotnet-vault@fis.bm>'
```

This produces one canonical copy of a cross-line pack such as NETStandard. If a package identity already exists, the build refuses to overwrite it. Rebuild the complete planned set with a higher revision after changing packaging or source selection; do not merge differently built files with the same Debian package identity.

Common versioned runtime/host files must be byte-identical where archives overlap. Different runtime patch directories can coexist inside the common package, and the newest host supplies the main command. Where SDKs supply different bytes at the same targeting-pack path, the higher SDK's unchanged file is selected and both hashes are recorded in component provenance. The .NET 9/10 comparison established why these overlaps must be treated explicitly; a successful console test is not a complete API or workload compatibility certification.

All original payloads remain under `/usr/lib/dotnet/.packages/<package>`. The layout manager exposes the shared tree and creates journaled SDK-relative links: each SDK sees its own templates and direct links to common pack files. A directory alias for packs is insufficient because apphost creation resolves file symlink targets relative to the SDK path. Generated links are not part of the immutable payload manifests and are cleaned through the ownership journal.

Runtime packages have no dependency on SDKs, templates or targeting packs. Removing SDK packages leaves applications runnable while their runtime dependency closure remains installed. Different lines and tracks have no mutual `Breaks` or `Conflicts`. A new patch upgrades the same package name. Distro takeover still needs a reviewed package/conffile transition; this is not permission to overwrite foreign files.

Integration revision 10 reloads the currently unpacked manifests for already
registered packages during refresh and registration. This handles dpkg unpacking
a bundle-to-component replacement before configuring integration or another
component. Newly unpacked package identities still require explicit registration;
missing, redirected or mismatched manifests fail closed, and the ownership
journal continues to protect foreign or modified paths.

The pre-launch bundle experiment used the standard SDK package name for the
latest feature band. Migrating those bundles to baseline/feature packages lowers
the version attached to the standard name while installing the newer feature SDK
under its separate name. This is an explicit development migration, not an
ordinary unattended upgrade. It does not justify adding epochs or changing the
version policy for the first public release. Normal split-package patch upgrades
retain their names and upgrade by version as usual.

## Native AOT and validation limits

These packages preserve the upstream SDK's Native AOT capabilities where upstream provides them. Building a Native AOT application uses the upstream toolchain packs restored by the SDK and external native tools such as clang and development libraries, as described in [Microsoft’s Native AOT prerequisites](https://learn.microsoft.com/en-us/dotnet/core/deploying/native-aot/#prerequisites). This does not require rebuilding the SDK/runtime tarballs. There is no fabricated `dotnet-sdk-aot`, debug-symbol or source-built-artifacts package when those payloads are not supplied by the selected archives. Native AOT publishing and workload installation are not validated by the console tests.

Candidate dependency metadata is target-specific even when Debian and Ubuntu use the same tarball. Native execution evidence is specific to the tested OS and architecture. See [validation](VALIDATION.md) for real SDK-track and synthetic upgrade results. ARM, other distro targets, historical split layouts, ASP.NET server workloads and production promotion require separate evidence.

The reviewed .NET Core 2.1/2.2 SDK layouts also supply
`shared/Microsoft.AspNetCore.All`. Both historical ASP.NET framework trees are
preserved unchanged in the corresponding `aspnetcore-runtime-<line>` package,
with a runtime dependency and no SDK dependency. Other release lines still
reject an unexpected `All` tree. The .NET Core 2.0 SDK's `store/` and
`additionalDeps/` layout remains a separate, unresolved component-packaging case;
it is not silently discarded or treated as an ASP.NET shared framework.

### Reviewed legacy layouts (2026-11-17 follow-up)

`dotnet-runtime-store-2.0` preserves SDK 2.0.3's original `store/` and
`additionalDeps/` trees. It depends on the .NET runtime, not the SDK, and needs
integration revision 11, which recognizes this component and exposes the shared
store to SDKs. It does not claim to provide an ASP.NET shared framework. Other
SDK lines still reject an unexpected runtime-store tree. This resolves the
previously recorded 2.0 layout gap.

The Ubuntu 16.04 SDK 1.1.14 archive is explicitly recognized as a legacy bundle
with hostfxr 1.0.1/1.1.13 and runtime 1.0.16/1.1.13. Its component plan retains
both resolvers under the bundle's hostfxr component and each runtime in its own
runtime component; those runtimes depend on the bundle's hostfxr/native-dependency
closure. Its root host differs from the separately downloaded 1.1.13 runtime
host at the same inferred identity, so the ordinary combined `build-set` remains
rejected. The tested SDK-only plan preserves the bundle without arbitrating that
conflict. This is not a successful combined standalone-runtime build.

The legacy compiler probe now selects the exact expected SDK directory and the
newest installed runtime within the requested line, rather than taking the first
runtime directory. This matters for multi-runtime legacy SDK bundles.

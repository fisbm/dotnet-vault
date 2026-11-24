# Recover an inherited application

**Historical guide:** the examples below describe the original revision-2 isolated packages, retained as recovery evidence. Current packages use standard names and a shared root. Use [MIGRATION.md](MIGRATION.md) and the [README](../README.md) for current installation and `global.json` SDK selection. Old OS/ABI recovery constraints still apply.

Start by finding its expected toolchain: `global.json`, `*.csproj` target frameworks, `project.json`, `*.runtimeconfig.json`, old CI definitions and deployment manifests. Record the version before attempting an upgrade. SDK version and runtime version are different identifiers.

The original EOL-only policy described by this historical guide has been superseded: the current vault selects official upstream releases for supported, EOL, RC and preview lines. Use the current catalog and package documentation for available selections.

For a source build, choose the SDK line from `global.json` or the original build environment. For a deployed application without source, choose its runtime line. The vault selects the newest eligible runtime per major/minor (including previews/RCs), with baseline and distinct feature SDK tracks from SDK 3 onward. An exact SDK pin to an older patch can therefore require a user-chosen pin update or a separately sourced historical SDK. Published APT versions are retained after go-live; pre-launch superseded development payloads are not a complete historical archive. Early preview/project.json projects are not guaranteed to build with stable SDK 1.x.

Use the [Linux compatibility matrix](COMPATIBILITY.md) to identify historical OS bounds and known native-library limits, then choose an available [package target](ARCHITECTURE.md#distro-targets). Check the architecture and exact SDK/runtime versions; the highest OS version listed upstream is not necessarily a hard compatibility maximum. Prefer Debian; use the upstream Ubuntu artifact when a Debian build is unavailable. For ancient native dependencies, create a disposable container or VM using the historical OS. Keep a copy of the original application and its data before maintenance. Do not expose a legacy recovery environment as a new public service simply because the archive is signed.

After installing the selected package in that environment:

```sh
dotnet-vault-sdk-1.1 --info
# In the inherited source directory:
dotnet-vault-sdk-1.1 restore
dotnet-vault-sdk-1.1 build
```

Use the application's existing NuGet feeds and credentials. The vault does not mirror NuGet or guarantee that private feeds, withdrawn dependencies, or old TLS clients still work. Capture restore errors separately from toolchain startup failures. Avoid changing target frameworks merely to make the latest SDK accept the project.

For an existing .NET Core 3.1 application:

```sh
dotnet-vault-runtime-3.1 /path/to/Application.dll
```

Applications that use an executable apphost may need the matching `DOTNET_ROOT` environment variable or explicit `dotnet-vault-runtime-* Application.dll` invocation. The launcher does not emulate Windows APIs, WPF/WinForms, COM, registry dependencies or native Windows DLLs.

Record the working package versions, catalog, archive SHA-512, container image digest, OS dependency versions, and the application's regression test result. Keep that recovery environment with the maintenance handover so the next maintainer does not repeat the search.

# Taking over .NET delivery

These packages intentionally take over `/usr/bin/dotnet`, `/usr/lib/dotnet`
and `/etc/dotnet/install_location`. Package names match the usual SDK/runtime
names. The public Vault provides signed suites for supported target profiles.
Review the transition below before following the [APT setup guide](https://dotnet-vault.fis.bm/#apt-setup).

## Inspect the transition

On the target machine, record installed .NET components and any project SDK pins:

```sh
dpkg-query -W 'dotnet-*' 'aspnetcore-*' 'netstandard-targeting-pack-*'
which -a dotnet
readlink -f /usr/bin/dotnet
apt-cache policy dotnet-sdk-10.0 dotnet-runtime-10.0 dotnet-integration
sudo apt-get -s install dotnet-integration dotnet-sdk-10.0
```

Review APT's removal/upgrade plan, especially applications depending on distro component packages. Current SDK packages depend on separately named runtime, host and pack components. Historical bundle packages did not implement those dependency contracts. Explicitly request any runtime lines you need retained. We do not recommend `--force-overwrite` or unattended wildcard purges.

For Ubuntu 26.04 with `dotnet-host-10.0`, the tested transition first runs `sudo apt-get -s purge dotnet-host-10.0`, reviews the dependent removals, then `sudo apt-get purge dotnet-host-10.0` before installing the new bundles. This removes its conffiles through dpkg. Other releases may use a different host package; inspect ownership rather than copying that name blindly.

`dotnet-integration` conflicts with the unversioned `dotnet-host` and `dotnet-common` packages. Versioned components now use their real names; review their replacement as one coherent set. Previous bundle migration tests do not establish that this split set upgrades every distro layout automatically. If existing conffiles or manually extracted files remain, the manager reports the exact foreign path and stops before replacing it. Identify its owner with `dpkg-query -S PATH`, back up intentional local content, and remove/purge the relevant old package or move the reviewed manual installation aside. Retry `sudo dpkg --configure -a`. Do not delete `/usr/lib/dotnet` wholesale.

The old vault revision-2 packages use distinct names/private roots. Remove those exact packages when no longer needed; their presence is not an automatic migration to the shared layout. Old cached archives/packages are preservation evidence and need not be deleted.

## Shells and runtime discovery

The tarball download page's `PATH` and `DOTNET_ROOT` instructions describe a manual installation in a user's home directory. These packages create `/usr/bin/dotnet`, so normal Debian/Ubuntu environments already find the command through `/usr/bin` in `PATH`. No addition of `/usr/lib/dotnet` to shell profiles is needed.

The first configured SDK/runtime payload registers `/usr/lib/dotnet` in `/etc/dotnet/install_location` and the matching architecture-qualified file. Applications whose apphost supports this registration can discover the shared installation without `DOTNET_ROOT`, independently of the user's shell. Removing the last payload removes these managed registrations and commands. See Microsoft's [runtime discovery documentation](https://learn.microsoft.com/en-us/dotnet/core/runtime-discovery/troubleshoot-app-launch).

Older apphosts and tools that explicitly require `DOTNET_ROOT` may still need an application-specific setting. For example, in a POSIX shell:

```sh
DOTNET_ROOT=/usr/lib/dotnet /path/to/Application
# Alternatively, launch the managed entry point explicitly:
/usr/bin/dotnet /path/to/Application.dll
```

For services or CI jobs, set any required environment variable in the service/job configuration. Shell startup files are not a universal environment mechanism. Packages do not edit users' shell profiles or replace intentional `DOTNET_ROOT` overrides; inspect existing overrides when migrating from a manual installation. A package removal also cannot unset variables already inherited by running processes.

## Prefer the vault through APT

The supplied [preferences file](../config/apt/prefer-dotnet-vault.pref) is **opt-in**. After configuring the authenticated source, install it on the target machine:

```sh
sudo install -m 0644 config/apt/prefer-dotnet-vault.pref \
  /etc/apt/preferences.d/dotnet-vault.pref
sudo apt-get update
apt-cache policy dotnet-sdk-10.0 dotnet-runtime-10.0
sudo apt-get -s install dotnet-sdk-10.0
```

The pin matches signed Release `Origin: Dotnet Vault`, not the URL's hostname. Priority **1001 permits downgrades**, intentionally allowing our upstream version to replace a distro package with a higher Debian version. Ubuntu/Debian .NET priorities become 1; other OS packages keep their normal priorities. This opts into the selected vault versions, including previews when explicitly installing their line. Review other local preference files if the candidate is unexpected. [APT preference rules](https://manpages.debian.org/bookworm/apt/apt_preferences.5.en.html) explain priority and downgrade behavior.

To stop using these preferences, remove only `/etc/apt/preferences.d/dotnet-vault.pref` and inspect `apt-cache policy` again. Returning to distro delivery also requires removing the vault payloads and integration package, then installing the desired distro SDK/runtime component set; removing the pin alone does not convert the installation.

## Version selection and cleanup

`dotnet10` installs the baseline SDK (currently 10.0.114); `dotnet10-feature` installs the newest feature SDK (currently 10.0.403). For example, `dotnet10/dotnet-vault 10.0.114-7+dotnet-vault+ubuntu26.04` identifies both the selected SDK and our target build. Runtime packages use their own version, such as `10.0.14-7+dotnet-vault+ubuntu26.04`. The configured index path remains distro-specific.

Both tracks coexist and share runtime/pack packages. Without a user SDK pin, the higher installed SDK wins. Packages never create or modify `global.json`. Removing the feature SDK restores baseline selection when no higher SDK remains. Templates are separate per-track dependencies; each SDK locates its own templates. See [track ownership and constraints](SDK-TRACKS.md).

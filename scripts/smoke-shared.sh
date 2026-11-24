#!/bin/sh
# Disposable matching Debian 13 or Ubuntu 26.04 container only.
# Mount shared .debs at /packages and pass the profile as the first argument.
set -eu
profile=${1:?target profile required}
export DEBIAN_FRONTEND=noninteractive DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1
apt-get update -qq
if [ "$profile" = ubuntu26.04 ]; then
    apt-get install -y -qq dotnet-sdk-10.0 > /tmp/distro-install.log 2>&1 || { cat /tmp/distro-install.log; exit 1; }
    dpkg-query -W 'dotnet-*' 'aspnetcore-*' > /tmp/distro-packages.txt
    cat /tmp/distro-packages.txt
    # Known host conffiles survive remove: purge this reviewed host explicitly.
    # APT removes its dependent distro components; no manual file deletion.
    apt-get -s purge dotnet-host-10.0
    apt-get purge -y dotnet-host-10.0
fi
apt-get install -y -qq /packages/dotnet-integration_1-6+dotnet-vault+"$profile"_all.deb \
    /packages/dotnet-sdk-8.0_*-4+dotnet-vault+"$profile"_amd64.deb \
    /packages/dotnet-sdk-9.0_*-4+dotnet-vault+"$profile"_amd64.deb \
    /packages/dotnet-sdk-10.0_*-4+dotnet-vault+"$profile"_amd64.deb \
    /packages/dotnet-sdk-11.0_*-4+dotnet-vault+"$profile"_amd64.deb \
    /packages/dotnet-runtime-10.0_*-4+dotnet-vault+"$profile"_amd64.deb \
    /packages/dotnet-runtime-11.0_*-4+dotnet-vault+"$profile"_amd64.deb > /tmp/install.log 2>&1 || { cat /tmp/install.log; exit 1; }
[ "$(cat /etc/dotnet/install_location)" = /usr/lib/dotnet ]
dotnet --info
dotnet --list-sdks
dotnet --list-runtimes
[ "$(dotnet --version)" = 11.0.100-rc.3.26522.148 ]
printf '%s\n' '<configuration><packageSources><clear /></packageSources></configuration>' > /tmp/NuGet.Config
for entry in 8.0:8.0.427 9.0:9.0.320 10.0:10.0.403 11.0:11.0.100-rc.3.26522.148; do
    line=${entry%%:*}
    sdk=${entry#*:}
    mkdir "/tmp/smoke-$line"
    cd "/tmp/smoke-$line"
    printf '{"sdk":{"version":"%s","rollForward":"disable","allowPrerelease":true}}\n' "$sdk" > global.json
    [ "$(dotnet-vault-$line --version)" = "$sdk" ]
    dotnet-vault-$line new console --no-restore -n Smoke
    dotnet-vault-$line restore Smoke/Smoke.csproj --configfile /tmp/NuGet.Config
    dotnet-vault-$line build Smoke/Smoke.csproj --no-restore
    result=$(dotnet-vault-$line "Smoke/bin/Debug/net$line/Smoke.dll")
    [ "$result" = 'Hello, World!' ]
    echo "PASS: SDK $sdk restore/build/run"
done
cd /tmp
# Shared SDK/runtime overlap: SDK removal leaves its standalone runtime intact.
apt-get purge -y dotnet-sdk-11.0
[ -x /usr/bin/dotnet-vault-11.0 ]
dotnet --list-runtimes | grep 'Microsoft.NETCore.App 11.0.0-rc.3.26522.148'
apt-get purge -y dotnet-runtime-11.0
[ ! -e /usr/bin/dotnet-vault-11.0 ]
[ "$(dotnet --version)" = 10.0.403 ]
apt-get purge -y dotnet-sdk-10.0
[ -x /usr/bin/dotnet-vault-10.0 ]
# Use retained SDK 9 after removing another SDK's overlapping packs/manifests.
cd /tmp/smoke-9.0
dotnet-vault-9.0 build Smoke/Smoke.csproj --no-restore
cd /tmp
apt-get purge -y dotnet-runtime-10.0
[ "$(dotnet --version)" = 9.0.320 ]
apt-get purge -y dotnet-sdk-9.0
[ "$(dotnet --version)" = 8.0.427 ]
printf 'retain\n' > /usr/lib/dotnet/operator-content
apt-get purge -y dotnet-sdk-8.0
[ ! -e /usr/bin/dotnet ]
[ ! -L /usr/bin/dotnet ]
[ ! -e /etc/dotnet/install_location ]
[ "$(cat /usr/lib/dotnet/operator-content)" = retain ]
apt-get purge -y dotnet-integration
[ ! -e /var/lib/dotnet-integration ]
dpkg-query -W -f='${Package}\t${Version}\n' libc6 libstdc++6 libgcc-s1 libgssapi-krb5-2 'libicu*' 'libssl*' python3
echo "PASS: shared installation, versioned hosts, overlap, fallback and final purge ($profile)"

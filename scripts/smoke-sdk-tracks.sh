#!/bin/sh
# Run in a disposable target container; mount only the built deb directory.
set -eu
export DEBIAN_FRONTEND=noninteractive DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
export DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=true
line=${1:?release line required}
base=$(find /packages -maxdepth 1 -name "dotnet-sdk-${line}_*.deb")
feature=$(find /packages -maxdepth 1 -name "dotnet-sdk-${line}-feature_*.deb")
baseline_version=$(dpkg-deb -f "$base" Version | sed 's/-[0-9]*+dotnet-vault+.*//;s/~/-/')
feature_version=$(dpkg-deb -f "$feature" Version | sed 's/-[0-9]*+dotnet-vault+.*//;s/~/-/')
apt-get update -qq
integration=$(find /integration -maxdepth 1 -name "dotnet-integration_*.deb" | sort -V | tail -n 1)
apt-get install -y -qq "$integration" \
 /packages/dotnet-runtime-deps-${line}_*.deb /packages/dotnet-host-${line}_*.deb \
 /packages/dotnet-hostfxr-${line}_*.deb /packages/dotnet-runtime-${line}_*.deb
[ -z "$(dotnet --list-sdks)" ]
dotnet --list-runtimes
printf 'PASS runtime-only installation without SDK\n'
base_packages=$(find /packages -maxdepth 1 -name '*.deb' ! -name '*-feature_*')
# Generated package paths have no whitespace.
# shellcheck disable=SC2086
apt-get install -y -qq $base_packages
mkdir /test-app
cd /test-app
[ ! -e /global.json ] && [ ! -e /test-app/global.json ]
[ "$(dotnet --version)" = "$baseline_version" ]
dotnet msbuild -version -nologo
cat > NuGet.Config <<'EOF'
<configuration><packageSources><clear /></packageSources></configuration>
EOF
dotnet new console --no-restore
dotnet restore --configfile NuGet.Config
dotnet build --no-restore
dotnet run --no-build
printf 'PASS baseline default and offline application build\n'
feature_packages=$(find /packages -maxdepth 1 -name '*-feature_*.deb')
# shellcheck disable=SC2086
apt-get install -y -qq $feature_packages
[ ! -e /test-app/global.json ]
[ "$(dotnet --version)" = "$feature_version" ]
dotnet --list-sdks
dotnet msbuild -version -nologo
dotnet build --no-restore
dotnet run --no-build
if [ -x /usr/bin/dnx ]; then dnx --help; fi
printf 'PASS feature default with both SDKs installed\n'
# A user-authored pin must remain effective and unchanged.
printf '{"sdk":{"version":"%s","rollForward":"disable"}}\n' "$baseline_version" > global.json
pin_hash=$(sha256sum global.json)
[ "$(dotnet --version)" = "$baseline_version" ]
dotnet msbuild -version -nologo
dotnet build --no-restore
[ "$(sha256sum global.json)" = "$pin_hash" ]
rm global.json
# Remove the baseline first; the feature track must remain functional.
dpkg --purge "dotnet${line%.0}" "dotnet-sdk-$line" "dotnet-templates-$line"
[ "$(dotnet --version)" = "$feature_version" ]
dotnet new console --no-restore -o /feature-template
# Restore baseline and then exercise feature removal/fallback.
# shellcheck disable=SC2086
apt-get install -y -qq $base_packages
dpkg --purge "dotnet${line%.0}-feature" "dotnet-sdk-$line-feature" "dotnet-templates-$line-feature"
[ "$(dotnet --version)" = "$baseline_version" ]
dotnet new console --no-restore -o /baseline-template
printf 'PASS independent removal and baseline fallback\n'
dotnet publish --no-restore -o /application
# Retain only the runtime dependency closure (and integration).
remove=$(dpkg-query -W -f='${Package}\n' 'dotnet*' 'aspnetcore*' 'netstandard*' 2>/dev/null |
  awk '!/^dotnet-integration$/ && !/^dotnet-host-/ && !/^dotnet-hostfxr-/ && !/^dotnet-runtime-/')
# shellcheck disable=SC2086
dpkg --purge $remove
[ -z "$(dotnet --list-sdks)" ]
dotnet /application/test-app.dll
/application/test-app
printf 'PASS published application and apphost with runtime only\n'
dpkg --purge "dotnet-runtime-$line" "dotnet-hostfxr-$line" "dotnet-host-$line" "dotnet-runtime-deps-$line"
[ ! -e /usr/bin/dotnet ] && [ ! -L /usr/bin/dotnet ]
[ ! -e /usr/bin/dnx ] && [ ! -e /etc/dotnet/install_location ]
dpkg --purge dotnet-integration
[ ! -e /var/lib/dotnet-integration ]
printf 'PASS final purge\n'
dpkg-query -W -f='${Package} ${Version}\n' libc6 libgcc-s1 libstdc++6 libicu76 libssl3t64 python3

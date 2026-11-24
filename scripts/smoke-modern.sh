#!/bin/sh
# Exercise both early-admitted SDK/runtime pairs in a disposable Debian 12 image.
set -eu
export DEBIAN_FRONTEND=noninteractive
export DOTNET_CLI_TELEMETRY_OPTOUT=1
export DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1
apt-get update -qq
apt-get install -y -qq /packages/dotnet-vault-sdk-8.0_*+debian12_amd64.deb /packages/dotnet-vault-sdk-9.0_*+debian12_amd64.deb /packages/dotnet-vault-runtime-8.0_*+debian12_amd64.deb /packages/dotnet-vault-runtime-9.0_*+debian12_amd64.deb > /tmp/install.log 2>&1 || { cat /tmp/install.log; exit 1; }
[ ! -e /usr/bin/dotnet ]
printf '%s\n' '<configuration><packageSources><clear /></packageSources></configuration>' > /tmp/NuGet.Config
for major in 8 9; do
    sdk="dotnet-vault-sdk-$major.0"
    runtime="dotnet-vault-runtime-$major.0"
    "$sdk" --version
    "$sdk" new console --no-restore -o "/tmp/smoke$major" > /tmp/new.log 2>&1 || { cat /tmp/new.log; exit 1; }
    "$sdk" restore "/tmp/smoke$major/smoke$major.csproj" --configfile /tmp/NuGet.Config
    "$sdk" build "/tmp/smoke$major/smoke$major.csproj" --no-restore
    result=$("$runtime" "/tmp/smoke$major/bin/Debug/net$major.0/smoke$major.dll")
    printf '%s\n' "$result"
    [ "$result" = 'Hello, World!' ]
done

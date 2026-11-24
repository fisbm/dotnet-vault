#!/bin/sh
# Isolated Ubuntu 26.04 workload check, not the reporter's original reproducer.
set -eu
export DEBIAN_FRONTEND=noninteractive DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1
apt-get update -qq
apt-get install -y -qq /packages/dotnet-integration_1-6+dotnet-vault+ubuntu26.04_all.deb /packages/dotnet-sdk-10.0_10.0.403-4+dotnet-vault+ubuntu26.04_amd64.deb > /tmp/install.log 2>&1 || { cat /tmp/install.log; exit 1; }
ldd /usr/lib/dotnet/shared/Microsoft.NETCore.App/10.0.14/libcoreclr.so > /tmp/coreclr-ldd.txt
cat /tmp/coreclr-ldd.txt
if grep -q libunwind /tmp/coreclr-ldd.txt; then echo 'Unexpected external libunwind linkage'; exit 1; fi
mkdir /tmp/parallel
cd /tmp/parallel
printf '%s\n' '{"sdk":{"version":"10.0.403","rollForward":"disable"}}' > global.json
printf '%s\n' '<configuration><packageSources><clear /></packageSources></configuration>' > NuGet.Config
python3 - <<'PY'
from pathlib import Path
for n in range(12):
 p=Path('Library'+str(n));p.mkdir()
 (p/(p.name+'.csproj')).write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net10.0</TargetFramework></PropertyGroup></Project>')
 (p/'Class.cs').write_text('public class Library'+str(n)+' { public int Value => '+str(n)+'; }')
PY
dotnet new sln --format sln -n Parallel
dotnet sln Parallel.sln add Library*/*.csproj
dotnet restore Parallel.sln --configfile NuGet.Config
for iteration in $(seq 1 20); do
    dotnet build Parallel.sln --no-restore -t:Rebuild -m:4 -nr:false -v:q > /tmp/build.log 2>&1 || { cat /tmp/build.log; exit 1; }
    echo "PASS: parallel rebuild $iteration/20"
done
dpkg-query -W -f='${Package}\t${Version}\n' libc6 libstdc++6 libgcc-s1 libicu78 libssl3t64
echo 'PASS: 12 projects, 20 parallel rebuilds; CoreCLR has no external libunwind dependency'

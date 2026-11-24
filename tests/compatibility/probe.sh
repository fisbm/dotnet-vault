#!/bin/sh
# Only the manual Docker runner invokes this script. Never run on the host.
set -eu
[ -f /.dockerenv ] || { echo 'Disposable Docker container required'; exit 2; }
export DEBIAN_FRONTEND=noninteractive DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
export DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=true
line=$1
workload=${6:-console}
stage() { printf '\nVAULT_STAGE %s %s\n' "$1" "$2"; }
finish() {
    result=$?
    set +e
    dpkg-query -W -f='${Package} ${Version} ${Architecture}\n'
    cat /etc/os-release
    uname -a
    exit "$result"
}
trap finish EXIT
stage apt start
if [ -n "$2" ]; then
    # Explicit archived OS sources only; keep Release signature verification enabled.
    rm -f /etc/apt/sources.list.d/*.sources /etc/apt/sources.list.d/*.list
    case "$3" in
        debian)
            printf 'deb http://archive.debian.org/debian %s main\n' "$2" > /etc/apt/sources.list
            case "$2" in
                stretch|buster)
                    printf 'deb http://archive.debian.org/debian-security %s/updates main\n' "$2" >> /etc/apt/sources.list ;;
                bullseye)
                    printf 'deb http://archive.debian.org/debian-security %s-security main\n' "$2" >> /etc/apt/sources.list ;;
            esac
            ;;
        ubuntu) printf 'deb http://old-releases.ubuntu.com/ubuntu %s main universe\n' "$2" > /etc/apt/sources.list ;;
        *) exit 2 ;;
    esac
    printf 'Acquire::Check-Valid-Until "false";\n' > /etc/apt/apt.conf.d/99-archive-date
fi
apt-get update
stage apt pass
stage install start
apt-get install -y --no-install-recommends /packages/*.deb
stage install pass
stage host start
dotnet --info
case "$line" in
    1.*) ;;
    *) [ "$(dotnet --version)" = "$5" ] ;;
esac
stage host pass
mkdir /application-test
cd /application-test
case "$line" in
1.*)
    # The historical CLI restore path is outside this compiler-only probe.
    stage template skip
    stage restore skip
    stage build start
    sdk=/usr/lib/dotnet/sdk/$5
    runtime=$(find /usr/lib/dotnet/shared/Microsoft.NETCore.App -mindepth 1 -maxdepth 1 -type d -name "$line.*" | sort -V | tail -n 1)
    [ -d "$sdk" ] && [ -n "$runtime" ]
    printf 'Legacy compiler SDK: %s; runtime: %s\n' "$5" "${runtime##*/}"
    mkdir /published
    printf '%s\n' 'class Program { static void Main() { System.Console.WriteLine("vault-probe-ok"); } }' > Program.cs
    printf '%s\n' "-r:$runtime/System.Private.CoreLib.dll" > references.rsp
    dotnet "$sdk/Roslyn/csc.exe" -nologo -noconfig -nostdlib -target:exe -out:/published/application-test.dll @references.rsp Program.cs
    printf '{"runtimeOptions":{"tfm":"netcoreapp%s","framework":{"name":"Microsoft.NETCore.App","version":"%s"}}}\n' "$line" "${runtime##*/}" > /published/application-test.runtimeconfig.json
    stage build pass
    stage run start
    dotnet /published/application-test.dll | tee /tmp/application-output
    grep -qx vault-probe-ok /tmp/application-output
    stage run pass
    stage publish skip
    ;;
*)
stage template start
dotnet new console --no-restore
cp /probe/Program.cs Program.cs
if [ "$workload" = aspnet ]; then
    dotnet new web --no-restore -o /web-test
    cp /probe/WebProgram.cs /web-test/Program.cs
fi
stage template pass
stage restore start
if [ "$4" = offline ]; then
    printf '<configuration><packageSources><clear /></packageSources></configuration>\n' > NuGet.Config
    if [ "$workload" = aspnet ]; then cp NuGet.Config /web-test/NuGet.Config; fi
fi
dotnet restore
if [ "$workload" = aspnet ]; then dotnet restore /web-test; fi
stage restore pass
stage build start
dotnet build --no-restore
if [ "$workload" = aspnet ]; then dotnet build /web-test --no-restore; fi
stage build pass
stage run start
dotnet run --no-build | tee /tmp/application-output
grep -qx vault-probe-ok /tmp/application-output
if [ "$workload" = aspnet ]; then
    dotnet run --project /web-test --no-build | tee /tmp/web-output
    grep -qx vault-http-tls-ok /tmp/web-output
fi
stage run pass
stage publish start
dotnet publish --no-restore -o /published
if [ "$workload" = aspnet ]; then dotnet publish /web-test --no-restore -o /published-web; fi
stage publish pass
    ;;
esac
stage runtime-only start
has_store=false
if dpkg-query -W -f='${Status}' "dotnet-runtime-store-$line" 2>/dev/null | grep -qx 'install ok installed'; then
    has_store=true
    [ -d /usr/lib/dotnet/store ] && [ -d /usr/lib/dotnet/additionalDeps ]
    find /usr/lib/dotnet/store /usr/lib/dotnet/additionalDeps -type f -o -type l | sort > /tmp/store-files
    [ -s /tmp/store-files ]
fi
remove=$(dpkg-query -W -f='${Package}\n' 'dotnet*' 'aspnetcore*' 'netstandard*' 2>/dev/null |
    awk -v web="$workload" '!/^dotnet-integration$/ && !/^dotnet-host-/ && !/^dotnet-hostfxr-/ && !/^dotnet-runtime-/ && (web != "aspnet" || !/^aspnetcore-runtime-/)')
# Package names are controlled Debian identifiers.
[ -z "$remove" ] || dpkg --purge $remove
[ -z "$(find /usr/lib/dotnet/sdk -mindepth 1 -maxdepth 1 2>/dev/null)" ]
if [ "$has_store" = true ]; then
    dpkg-query -W -f='${Status}\n' "dotnet-runtime-store-$line" | grep -qx 'install ok installed'
    while IFS= read -r path; do [ -f "$path" ]; done < /tmp/store-files
fi
dotnet /published/application-test.dll | tee /tmp/runtime-output
grep -qx vault-probe-ok /tmp/runtime-output
if [ "$workload" = aspnet ]; then
    dotnet /published-web/web-test.dll | tee /tmp/runtime-web-output
    grep -qx vault-http-tls-ok /tmp/runtime-web-output
fi
stage runtime-only pass
stage purge start
remaining=$(dpkg-query -W -f='${Package}\n' | awk '/^(dotnet|aspnetcore|netstandard)/')
[ -z "$remaining" ] || dpkg --purge $remaining
[ ! -e /usr/bin/dotnet ] && [ ! -L /usr/bin/dotnet ]
[ ! -e /usr/bin/dnx ] && [ ! -L /usr/bin/dnx ]
[ ! -e /etc/dotnet/install_location ]
[ ! -e /var/lib/dotnet-integration ]
stage purge pass

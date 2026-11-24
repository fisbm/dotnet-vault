#!/bin/sh
# Run inside the pinned Debian 9 container documented in docs/VALIDATION.md.
set -eu
export DEBIAN_FRONTEND=noninteractive
export DOTNET_CLI_TELEMETRY_OPTOUT=1
export DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1
printf 'deb http://archive.debian.org/debian stretch main\n' > /etc/apt/sources.list
apt-get update -qq
apt-get install -y -qq /packages/dotnet-integration_1-6+dotnet-vault+debian9_all.deb /packages/dotnet-sdk-1.1_1.1.14-4+dotnet-vault+debian9_amd64.deb > /tmp/install.log 2>&1 || { cat /tmp/install.log; exit 1; }
dotnet-vault-1.1 --info
mkdir /tmp/vault-smoke
cd /tmp/vault-smoke
printf '%s\n' 'class Program { static void Main() { System.Console.WriteLine("vault-legacy-ok"); } }' > Program.cs
runtime=/usr/lib/dotnet/shared/Microsoft.NETCore.App/1.1.13
printf '%s\n' "-r:$runtime/System.Private.CoreLib.dll" > references.rsp
dotnet-vault-1.1 /usr/lib/dotnet/sdk/1.1.14/Roslyn/csc.exe -nologo -noconfig -nostdlib -target:exe -out:Program.dll @references.rsp Program.cs
printf '%s\n' '{"runtimeOptions":{"tfm":"netcoreapp1.1","framework":{"name":"Microsoft.NETCore.App","version":"1.1.13"}}}' > Program.runtimeconfig.json
result=$(dotnet-vault-1.1 Program.dll)
printf '%s\n' "$result"
[ "$result" = vault-legacy-ok ]

apt-get purge -y dotnet-sdk-1.1 dotnet-integration
[ ! -e /usr/bin/dotnet ]
[ ! -L /usr/bin/dotnet ]
echo "PASS: shared legacy SDK and final purge"

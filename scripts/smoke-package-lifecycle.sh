#!/bin/sh
# Run only in a disposable container with dpkg and Python 3 installed.
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 > /tmp/python-install.log 2>&1
cd "${CI_PROJECT_DIR:-/work}"
python3 - <<'PY'
import io,tarfile,tempfile
from pathlib import Path
from vault.catalog import digest
from vault.packaging import build_deb,build_integration,build_metapackage
root=Path('/tmp/lifecycle');root.mkdir()
target={'rids':['linux-x64'],'lines':{'runtime':['11.0'],'sdk':['11.0']},'depends':['libc6'],'status':'candidate'}
build_integration('debian12',target,['11.0'],root,'Test <test@example.invalid>')
for v in ['11.0.0-rc.3','11.0.0']:
 archive=root/(v+'.tar.gz')
 with tarfile.open(archive,'w:gz') as t:
  for name,data in {'dotnet': ('#!/bin/sh\nprintf "%s\\n" '+v+'\n').encode(),'LICENSE.txt':b'fixture','host/fxr/'+v+'/libhostfxr.so':b'fixture'}.items():
   info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o755 if name=='dotnet' else 0o644;t.addfile(info,io.BytesIO(data))
 row={'product':'runtime','line':'11.0','version':v,'lifecycle':'go-live' if '-' in v else 'active','admission':'official-upstream'}
 artifact={'architecture':'amd64','rid':'linux-x64','url':'https://example.invalid/fixture.tar.gz','sha512':digest(archive)}
 runtime=build_deb(row,artifact,archive,'debian12',target,root,'Test <test@example.invalid>')
 sdk=build_deb(dict(row,product='sdk'),artifact,archive,'debian12',target,root,'Test <test@example.invalid>')
 build_metapackage(sdk,runtime,root,'Test <test@example.invalid>')
PY
apt-get install -y -qq /tmp/lifecycle/dotnet-integration_*.deb \
 /tmp/lifecycle/dotnet-runtime-11.0_11.0.0~rc.3-4+dotnet-vault+debian12_amd64.deb \
 /tmp/lifecycle/dotnet-sdk-11.0_11.0.0~rc.3-4+dotnet-vault+debian12_amd64.deb \
 /tmp/lifecycle/dotnet11_11.0.0~rc.3-11.0.0~rc.3-1+dotnet-vault+debian12_amd64.deb
[ "$(dotnet)" = 11.0.0-rc.3 ]
apt-get install -y -qq /tmp/lifecycle/dotnet-runtime-11.0_11.0.0-4+dotnet-vault+debian12_amd64.deb \
 /tmp/lifecycle/dotnet-sdk-11.0_11.0.0-4+dotnet-vault+debian12_amd64.deb \
 /tmp/lifecycle/dotnet11_11.0.0-11.0.0-1+dotnet-vault+debian12_amd64.deb
[ "$(dotnet)" = 11.0.0 ]
[ ! -L /usr/lib/dotnet/host/fxr/11.0.0-rc.3/libhostfxr.so ]
dpkg -i /tmp/lifecycle/dotnet-runtime-11.0_11.0.0-4+dotnet-vault+debian12_amd64.deb
dpkg --purge dotnet11
[ "$(dotnet)" = 11.0.0 ]
dpkg --purge dotnet-sdk-11.0
[ "$(dotnet)" = 11.0.0 ]
dpkg --remove dotnet-runtime-11.0
[ ! -L /usr/bin/dotnet ]
# Purge after removal exercises postrm without the payload files.
dpkg --remove dotnet-integration
[ ! -e /var/lib/dotnet-integration ]
# The shell purge path must also work after Python has gone away.
PATH=/nonexistent /bin/sh /var/lib/dpkg/info/dotnet-integration.postrm purge
dpkg --purge dotnet-runtime-11.0 dotnet-integration
[ ! -e /var/lib/dotnet-integration ]
echo 'PASS: metapackage APT RC-to-final upgrade, dependency retention, dpkg remove and purge'

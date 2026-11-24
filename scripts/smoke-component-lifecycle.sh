#!/bin/sh
# Tiny synthetic fixture; disposable container only. No real upstream downloads.
set -eu
cd "${CI_PROJECT_DIR:-/work}"
python3 - <<'PY'
import io, tarfile
from pathlib import Path
from vault.catalog import digest
from vault.components import build_components
from vault.packaging import build_integration, build_metapackage
root=Path('/tmp/component-lifecycle');root.mkdir()
target={'rids':['linux-x64'],'lines':{'runtime':['11.0'],'sdk':['11.0']},'depends':['libc6'],'status':'candidate'}
build_integration('debian12',target,['11.0'],root,'Test <test@example.invalid>')
for suffix in ['-rc.3','']:
 host='11.0.0'+suffix; sdk='11.0.100'+suffix
 archive=root/(sdk+'.tar.gz')
 files={'dotnet':('#!/bin/sh\necho '+host+'\n').encode(), 'LICENSE.txt':b'fixture',
        'host/fxr/'+host+'/libhostfxr.so':b'fxr', 'shared/Microsoft.NETCore.App/'+host+'/runtime':b'runtime',
        'sdk/'+sdk+'/MSBuild.dll':b'sdk','templates/'+host+'/fixture.nupkg':b'template'}
 with tarfile.open(archive,'w:gz') as tar:
  for name,data in files.items():
   info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o755 if name=='dotnet' else 0o644
   tar.addfile(info,io.BytesIO(data))
 row={'product':'sdk','line':'11.0','version':sdk,'track':'baseline','lifecycle':'go-live' if suffix else 'active','admission':'official-upstream'}
 artifact={'architecture':'amd64','rid':'linux-x64','url':'https://example.invalid/'+sdk+'.tar.gz','sha512':digest(archive)}
 debs=build_components([(row,artifact,archive)],'debian12',target,root/('rc' if suffix else 'final'),'Test <test@example.invalid>')
 sdk_deb=next(p for p in debs if p.name.startswith('dotnet-sdk-'))
 build_metapackage(sdk_deb,None,sdk_deb.parent,'Test <test@example.invalid>','6')
PY
apt-get install -y -qq /tmp/component-lifecycle/dotnet-integration_*.deb /tmp/component-lifecycle/rc/*.deb
[ "$(dotnet)" = 11.0.0-rc.3 ]
apt-get install -y -qq /tmp/component-lifecycle/final/*.deb
[ "$(dotnet)" = 11.0.0 ]
[ ! -L /usr/lib/dotnet/host/fxr/11.0.0-rc.3/libhostfxr.so ]
[ ! -L /usr/lib/dotnet/sdk/11.0.100-rc.3/MSBuild.dll ]
dpkg --purge dotnet11 dotnet-sdk-11.0 dotnet-templates-11.0
[ "$(dotnet)" = 11.0.0 ]
dpkg --purge dotnet-runtime-11.0 dotnet-hostfxr-11.0 dotnet-host-11.0 dotnet-runtime-deps-11.0 dotnet-integration
[ ! -e /usr/bin/dotnet ] && [ ! -L /usr/bin/dotnet ]
[ ! -e /var/lib/dotnet-integration ]
echo 'PASS: split component RC-to-final APT upgrade, SDK removal and final purge'

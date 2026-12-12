"""Construct the scoped, Mac-signed channel release from reviewed Windows bytes."""
from pathlib import Path
from hashlib import sha256
import json, sys
from zipfile import ZipFile
from io import BytesIO
from package import pack, write_once
from upgrade import check

CHANNEL='https://raw.githubusercontent.com/hxs496061112/vog-bill-edge-updates/refs/heads/codex/windows-stable/'
BUNDLE='vog-bill-update.zip'
INSTALLER='vog-bill-installer.zip'
VERSION='0.2.40'

def digest(data):
    return sha256(data).hexdigest()

def manifest(original, source, version):
    check(digest(original)=='32ae898d08ee2f78181dfc423d5e2de4176ad901f509f11644d68af53c342bca','Wrong base')
    with ZipFile(BytesIO(original)) as z:
        shell={name:z.read(name) for name in z.namelist()}
    info=json.loads(shell['payload/latest.json'])
    files={n:(source/n).read_bytes() for n in info['files']}
    entry='extension/manifest.json'
    old=json.loads(files[entry])['version']
    files[entry]=files[entry].replace(('"version": "'+old+'"').encode(),('"version": "'+version+'"').encode())
    check(json.loads(files[entry])['version']==version,'Unexpected manifest')
    archive=pack(files)
    check(len(archive)<=8388608 and max(map(len,files.values()))<=2097152,'Too large')
    info.update(version=version,url=CHANNEL+'v'+version+'/'+BUNDLE,sha256=digest(archive),files={n:digest(v) for n,v in files.items()})
    data=(json.dumps(info,indent=2).replace('\n','\r\n')+'\r\n').encode()
    shell['manager/BillUpdater.ps1']=files['manager/BillUpdater.ps1']
    return files,shell,{'latest.json':data,BUNDLE:archive}

def package(shell,payload,sig):
    check(len(sig)==512,'Signature length mismatch')
    signed={**payload,'latest.sig':sig}
    shell.update({'payload/'+n:b for n,b in signed.items()})
    return {**signed,INSTALLER:pack(shell)}

def build():
    work=Path('win-check')
    files,shell,payload=manifest(Path('employee.zip').read_bytes(),work/'candidate',VERSION)
    check(digest(payload['latest.json'])=='2509f502721c3d38bf0d575eaa596ae5d3ed11491cb7828240b839ecfcf380f3','Channel does not match approved build')
    signed=package(shell,payload,Path('checks/channel.b64').read_bytes().strip())
    write_once(work/'channel',signed)
    (work/'stable').mkdir(exist_ok=True)
    write_once(work/'stable'/'extension',{k.split('/',1)[1]:v for k,v in files.items() if k.startswith('extension/')})
    print('Rebuilt Windows channel',VERSION,digest(signed[BUNDLE]))
    if '--live' in sys.argv:
        import subprocess
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            for n,data in signed.items():
                path=Path(tmp)/n
                url=CHANNEL+('' if n=='latest.json' else 'v'+VERSION+'/')+n
                subprocess.run(['curl','-fsSL','--max-time','40','--retry','3','--retry-all-errors',url,'-o',str(path)],check=True)
                check(path.read_bytes()==data,'Unexpected live bytes: '+n)
        print('Verified all four channel files before the bridge release.')

if __name__=='__main__':
    build()

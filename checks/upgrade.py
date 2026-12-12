"""Exercise the unmodified Windows updater without registering anything in the user's profile."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from hashlib import sha256
import json, os, shutil, struct, subprocess, sys

def check(condition, message):
    if not condition:
        raise RuntimeError(message)

def compare_install(root, expected):
    info=json.loads((root/'current.json').read_bytes())
    check(info==expected, 'Unexpected installed release')
    for name, digest in info['files'].items():
        check(sha256((root/name).read_bytes()).hexdigest()==digest, 'Unexpected bytes in '+name)
    check(not (root/'pending-update.json').exists(), 'Update was not committed')

def check_windows(previous=None, signed=None):
    check(sys.platform=='win32', 'Use a Windows test machine')
    work=Path('win-check').resolve()
    with TemporaryDirectory(prefix='vog-update-') as name:
        tmp=Path(name)
        local=tmp/'local'
        local.mkdir()
        env={**os.environ,'LOCALAPPDATA':str(local)}
        root=local/'VogBillHelper'
        def ps(script, *options, payload=None):
            return subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',
                str(script),*options],env=env,capture_output=True,input=payload,timeout=150)
        def install(updater, directory, success=True):
            result=ps(updater,'-Mode','Install','-NoUI','-PayloadDirectory',str(directory))
            if (result.returncode==0)!=success:
                raise RuntimeError('Unexpected install result: '+(result.stderr+result.stdout).decode('utf-8','replace')[-600:])
            if success:
                compare_install(root,json.loads((directory/'latest.json').read_bytes()))
        if previous:
            check(sha256(previous.read_bytes()).hexdigest()=='dbd2587cdf1b4cdbbdcb797c226bc0decb7bb5c28cef85a6ad1a259b4056846f','Unexpected v0.2.37')
            with ZipFile(previous) as z:
                z.extractall(tmp/'old')
            install(tmp/'old/manager/BillUpdater.ps1',tmp/'old/payload')
            for f in ('NativeHost.ps1','NativeHost.cmd'):
                shutil.copyfile(root/'manager'/f,root/f)
            data=b'{"action":"update"}'
            message=struct.pack('<I',len(data))+data
            result=ps(root/'NativeHost.ps1',payload=message)
            check(result.returncode==0 and len(result.stdout)>=4,'Native host failed')
            check(struct.unpack('<I',result.stdout[:4])[0]==len(result.stdout)-4,'Unexpected message length')
            reply=json.loads(result.stdout[4:])
            check(reply.get('ok') and not reply.get('skipped') and reply.get('version')=='0.2.38','Check live feed: '+str(reply))
            compare_install(root,json.loads((work/'latest.json').read_bytes()))
            print('Native host upgraded 0.2.37 to signed 0.2.38 via GitHub Latest. All files verified.')
        else:
            install(work/'base/manager/BillUpdater.ps1',work)
        bad=tmp/'mismatch'
        bad.mkdir()
        for f in ('latest.json','vog-bill-update.zip'):
            shutil.copyfile(work/'pending'/f,bad/f)
        shutil.copyfile(work/'latest.sig',bad/'latest.sig')
        install(root/'manager/BillUpdater.ps1',bad,False)
        compare_install(root,json.loads((work/'latest.json').read_bytes()))
        print('0.2.39 with the old signature was rejected. All 0.2.38 files were preserved.')
        if signed:
            with ZipFile(signed/'vog-bill-installer.zip') as z:
                for f in ('latest.sig','latest.json','vog-bill-update.zip'):
                    check(z.read('payload/'+f)==(signed/f).read_bytes(),'Installer payload mismatch')
            install(work/'base/manager/BillUpdater.ps1',signed)
            check(json.loads((root/'current.json').read_bytes())['version']=='0.2.39','Wrong release')
            print('0.2.38 accepted the signed 0.2.39 update.')
        check(not (root/'native-host.json').exists(),'Unexpected integration')
if __name__=='__main__':
    check_windows(previous=Path(sys.argv[1]) if len(sys.argv)>1 else None)

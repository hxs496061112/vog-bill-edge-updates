"""Use the bridge updater and a local isolated host to check live channel downloads."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json, os, shutil, struct, subprocess, sys
from live_check import verify_files
from upgrade import check

def to_channel(root, local, expected):
    data=b'{"action":"update"}'
    out=subprocess.check_output(['powershell.exe','-NoProfile','-NonInteractive','-File',str(root/'NativeHost.ps1')],
        cwd=local,env={**os.environ,'LOCALAPPDATA':str(local)},input=struct.pack('<I',len(data))+data,timeout=150)
    check(len(out)>=4 and struct.unpack('<I',out[:4])[0]==len(out)-4,'Unexpected frame')
    reply=json.loads(out[4:])
    check(reply.get('ok') and not reply.get('skipped') and reply.get('version')=='0.2.40','Channel update failed: '+str(reply))
    verify_files(root,expected,json.loads((expected/'latest.json').read_bytes()))
    print('Verified the live Windows channel via the original native host, including all 27 files.')

if __name__=='__main__':
    check(sys.platform=='win32','Windows only')
    work=Path('win-check').resolve()
    with TemporaryDirectory() as tmp:
        local=Path(tmp)
        root=local/'VogBillHelper'
        subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',str(work/'base/manager/BillUpdater.ps1'),
                        '-Mode','Install','-NoUI','-PayloadDirectory',str(work)],cwd=local,
                       env={**os.environ,'LOCALAPPDATA':str(local)},check=True,timeout=150)
        # Isolated preview fixture only. A release must also pass the signed two-hop install.
        shutil.copyfile(work/'candidate/manager/BillUpdater.ps1',root/'manager/BillUpdater.ps1')
        for name in ('NativeHost.ps1','NativeHost.cmd'):
            shutil.copyfile(root/'manager'/name,root/name)
        to_channel(root,local,work/'channel')

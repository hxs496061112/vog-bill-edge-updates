"""Rebuild the exact Windows candidate. Never read a private key or upload a release."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_STORED
from tempfile import TemporaryDirectory
from hashlib import sha256
from io import BytesIO
import json, sys, base64
from upgrade import check, check_windows

def pack(files):
    out=BytesIO()
    with ZipFile(out,'w') as archive:
        for name, content in files.items():
            item=ZipInfo(name)
            item.create_system=0
            item.external_attr=32
            archive.writestr(item,content,compress_type=ZIP_STORED)
    return out.getvalue()

def write_once(directory, files):
    if directory.exists():
        check({p.name:p.read_bytes() for p in directory.iterdir() if p.is_file() and p.name!='.DS_Store'}==files,
              'Existing output differs. Use a clean working directory.')
        return
    with TemporaryDirectory(dir=directory.parent) as tmp:
        staging=Path(tmp)/'output'
        staging.mkdir()
        for name,data in files.items():
            (staging/name).write_bytes(data)
        staging.rename(directory)

def build(signature=None):
    original=Path('employee.zip').read_bytes()
    check(sha256(original).hexdigest()=='32ae898d08ee2f78181dfc423d5e2de4176ad901f509f11644d68af53c342bca','Wrong installer')
    work=Path('win-check').resolve()
    with ZipFile(BytesIO(original)) as z:
        shell={n:z.read(n) for n in z.namelist()}
    info=json.loads(shell['payload/latest.json'])
    files={name:(work/'candidate'/name).read_bytes() for name in info['files']}
    archive=pack(files)
    info.update(version='0.2.39',url=info['url'].replace('/v0.2.38/','/v0.2.39/'),
                sha256=sha256(archive).hexdigest(),files={n:sha256(v).hexdigest() for n,v in files.items()})
    data=(json.dumps(info,indent=2).replace('\n','\r\n')+'\r\n').encode('utf-8')
    check(sha256(data).hexdigest()=='e8a9f40de3dc2a634dee3e10cba7d7b838f6aa9323c44de405c49d3fce71db9a','Content differs from the reviewed release')
    check(base64.b64decode(Path('checks/bridge-request.b64').read_bytes().strip(), validate=True)==data,'Bridge signing request mismatch')
    payload={'latest.json':data,'vog-bill-update.zip':archive}
    write_once(work/'pending',payload)
    print('Verified reproducible candidate manifest',sha256(data).hexdigest())
    if signature:
        check(0<signature.stat().st_size<=8192,'Invalid detached signature size')
        payload['latest.sig']=signature.read_bytes().strip()
        check(len(payload['latest.sig'])==512, 'Expected original RSA-3072 signature')
        shell.update({'payload/'+n:b for n,b in payload.items()})
        assets={**payload,'vog-bill-installer.zip':pack(shell)}
        with TemporaryDirectory() as tmp:
            staged=Path(tmp)/'signed'
            write_once(staged,assets)
            check_windows(signed=staged)
        write_once(work/'verified',assets)
        print('Verified four release files in win-check/verified. No upload performed.')

if __name__=='__main__':
    build(Path(sys.argv[1]) if len(sys.argv)>1 else None)

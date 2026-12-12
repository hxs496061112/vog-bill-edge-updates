"""Publish only an explicitly signed and independently verified Windows build."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from package import pack
from upgrade import check

REPO = 'hxs496061112/vog-bill-edge-updates'
BASE, TAG = 'v0.2.38', 'v0.2.39'
BRANCH = 'codex/windows-appeal-0.2.39'
APPROVAL = Path('approvals') / (TAG + '.b64')
EXPECTED = 'e8a9f40de3dc2a634dee3e10cba7d7b838f6aa9323c44de405c49d3fce71db9a'
INSTALLER = 'vog-bill-installer.zip'
BUNDLE = 'vog-bill-update.zip'
NAMES = ('latest.json', 'latest.sig', BUNDLE, INSTALLER)
API = 'repos/' + REPO + '/'

def sha(data):
    return hashlib.sha256(data).hexdigest()

def api(path, method='GET', body=None):
    args = ['gh','api',API+path,'--method',method]
    payload = None
    if body is not None:
        args.extend(['--input','-'])
        payload = json.dumps(body).encode()
    return json.loads(subprocess.check_output(args,input=payload,timeout=60))

def preflight():
    latest = api('releases/latest')
    check(latest['tag_name'] == BASE and not latest['draft'] and not latest['prerelease'], 'Live release changed')
    check(not any(x['ref']=='refs/tags/'+TAG for x in api('git/matching-refs/tags/'+TAG)), 'Tag exists')
    check(not any(x['tag_name']==TAG for x in api('releases?per_page=100')), 'Release or draft exists')
    check(api('git/ref/heads/'+BRANCH)['object']['sha'] == os.environ['GITHUB_SHA'], 'Branch has advanced')
    print('Checked live version, candidate tag and branch head. No writes.')

def verify_assets():
    from tempfile import TemporaryDirectory
    folder = Path('win-check/verified')
    files = {n:(folder/n).read_bytes() for n in NAMES}
    original = Path('employee.zip').read_bytes()
    check(sha(original)=='32ae898d08ee2f78181dfc423d5e2de4176ad901f509f11644d68af53c342bca','Incorrect baseline')
    with ZipFile(io.BytesIO(original)) as z:
        shell={n:z.read(n) for n in z.namelist()}
    with ZipFile(io.BytesIO(shell['payload/'+BUNDLE])) as z:
        key=base64.b64decode(json.loads(z.read('extension/manifest.json'))['key'],validate=True)
    data = files['latest.json']
    sig = files['latest.sig']
    check(sha(data)==EXPECTED and len(sig)==512 and sig==APPROVAL.read_bytes().strip(),'Unexpected approval or build')
    with TemporaryDirectory() as tmp:
        public, signature = Path(tmp)/'public.der', Path(tmp)/'sig.bin'
        public.write_bytes(key)
        signature.write_bytes(base64.b64decode(sig,validate=True))
        subprocess.run(['openssl','dgst','-sha256','-keyform','DER','-verify',str(public),
                        '-signature',str(signature)],input=data,check=True)
    info=json.loads(data)
    check('v'+info['version']==TAG and sha(files[BUNDLE])==info['sha256'],'Incorrect release payload')
    shell.update({'payload/'+n:files[n] for n in NAMES[:-1]})
    check(files[INSTALLER]==pack(shell),'Installer wrapper changed')
    return files

def publish(files):
    preflight()
    draft=api('releases','POST',{'tag_name':TAG,'target_commitish':'main','draft':True,
        'name':'VOG 账单助手 '+TAG[1:],
        'body':'此为 Windows 旧版的长期过渡入口。在线更新版请在 Edge 扩展页点一次“重新加载”，等待 OK 后刷新账单页。过渡完成后将接入 Windows 稳定通道，并支持查看平台提供的已驳回申诉内容。\n\n验证提交 '+os.environ['GITHUB_SHA']})
    check(draft['draft'] and draft['tag_name']==TAG,'Unexpected draft')
    endpoint='releases/'+str(int(draft['id']))
    for name in NAMES:
        subprocess.run(['gh','api','https://uploads.github.com/'+API+endpoint+'/assets?name='+name,
            '--method','POST','--input','-','-H','Content-Type: application/octet-stream','--silent'],
            input=files[name],check=True,timeout=90)
    staged=api(endpoint)
    check(staged['draft'] and staged['tag_name']==TAG and staged['target_commitish']=='main','Draft changed')
    check(len(staged['assets'])==4 and {a['name'] for a in staged['assets']}==set(NAMES),'Incomplete upload')
    for asset in staged['assets']:
        data=subprocess.check_output(['gh','api',API+'releases/assets/'+str(int(asset['id'])),
                                      '-H','Accept: application/octet-stream'],timeout=90)
        check(asset['state']=='uploaded' and data==files[asset['name']],'Draft asset mismatch')
    check(api('releases/latest')['tag_name']==BASE,'Latest changed while staging')
    check(api('git/ref/heads/'+BRANCH)['object']['sha']==os.environ['GITHUB_SHA'],'Branch changed while staging')
    check(not any(x['ref']=='refs/tags/'+TAG for x in api('git/matching-refs/tags/'+TAG)), 'Tag appeared')
    result=api(endpoint,'PATCH',{'draft':False,'prerelease':False,'make_latest':'true'})
    check(result['tag_name']==TAG and not result['draft'] and not result['prerelease'],'Unexpected publication')
    check(api('releases/latest')['id']==draft['id'],'Check live release manually')
    print('Published and confirmed',TAG)

if __name__=='__main__':
    check(os.environ.get('GITHUB_REPOSITORY')==REPO and os.environ.get('GITHUB_REF')=='refs/heads/'+BRANCH,
          'Wrong publishing context')
    if sys.argv[1:]==['--preflight']:
        preflight()
    elif sys.argv[1:]==['--publish'] and os.environ.get('GITHUB_EVENT_NAME')=='push':
        event=json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())
        check(event['head_commit']['message']=='Release Windows '+TAG and event['after']==os.environ['GITHUB_SHA'],
              'Explicit versioned release commit required')
        change=api('commits/'+os.environ['GITHUB_SHA'])
        check(len(change['parents'])==1 and change['parents'][0]['sha']==event['before'],'Release must be one commit')
        check([(f['filename'],f['status']) for f in change['files']]==[(APPROVAL.as_posix(),'added')],'Release must add only the public signature')
        publish(verify_assets())
    else:
        raise SystemExit('Specify --preflight or an authorized --publish')

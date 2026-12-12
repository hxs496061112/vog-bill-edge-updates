"""Publish only an explicitly signed and independently verified Windows build."""
import base64
import hashlib
from http.client import HTTPSConnection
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
REVIEWED = '428d3cf61628ac2b598f0a15dea060d32ad289aa'
SIGNED = 'aeb6d46d8a9320e8d3e1ec0ee558638e41cc2f3f'
STABLE = '8d054fa82b1854490ef8971c79492d59f6f7e7de'
MAIN = '2bd4c591823309a54fd3158eea0b13daeb7d6669'
DRAFT_ID = 479327721
ENDPOINT = 'releases/' + str(DRAFT_ID)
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

def check_draft(draft):
    check(draft['id'] == DRAFT_ID and draft['draft'] and not draft['prerelease']
          and draft['tag_name'] == TAG and draft['target_commitish'] == 'main'
          and draft['author']['login'] == 'github-actions[bot]'
          and draft['name'] == 'VOG 账单助手 ' + TAG[1:]
          and draft['body'].replace('\r\n','\n') ==
          '此为 Windows 旧版的长期过渡入口。在线更新版请在 Edge 扩展页点一次“重新加载”，等待 OK 后刷新账单页。过渡完成后将接入 Windows 稳定通道，并支持查看平台提供的已驳回申诉内容。\n\n验证提交 ' + SIGNED,
          'Unexpected recovery draft')

def preflight():
    latest = api('releases/latest')
    check(latest['id'] == 461536229 and latest['tag_name'] == BASE and not latest['draft'] and not latest['prerelease'], 'Live release changed')
    check(not any(x['ref']=='refs/tags/'+TAG for x in api('git/matching-refs/tags/'+TAG)), 'Tag exists')
    # The read-only test job may not see drafts. The write job must fetch this exact draft by ID.
    for release in api('releases?per_page=100'):
        if release['tag_name'] == TAG:
            check_draft(release)
    check(api('git/ref/heads/'+BRANCH)['object']['sha'] == os.environ['GITHUB_SHA'], 'Branch has advanced')
    check(api('git/ref/heads/codex/windows-stable')['object']['sha'] == STABLE, 'Stable channel changed')
    check(api('git/ref/heads/main')['object']['sha'] == MAIN, 'Tag target changed')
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

def upload(name, data):
    # The upload service requires a length. Piping a binary body through gh can send chunked data.
    check(name in NAMES, 'Unexpected asset')
    conn = HTTPSConnection('uploads.github.com', timeout=90)
    try:
        conn.request('POST', '/'+API+ENDPOINT+'/assets?name='+name, body=data, headers={
            'Authorization': 'Bearer '+os.environ['GH_TOKEN'],
            'User-Agent': 'vog-bill-edge-updates',
            'Content-Type': 'application/octet-stream',
            'Content-Length': str(len(data)),
        })
        response = conn.getresponse()
        check(response.status == 201, f'Upload failed for {name}: HTTP {response.status}')
        asset = json.loads(response.read())
        check(asset['name'] == name and asset['state'] == 'uploaded' and asset['size'] == len(data),
              'Unexpected upload response')
    finally:
        conn.close()

def verify_draft(files):
    draft = api(ENDPOINT)
    check_draft(draft)
    found = {}
    for asset in draft['assets']:
        name = asset['name']
        check(name in NAMES and name not in found and asset['state'] == 'uploaded'
              and asset['size'] == len(files[name]), 'Unexpected draft asset')
        data=subprocess.check_output(['gh','api',API+'releases/assets/'+str(int(asset['id'])),
                                      '-H','Accept: application/octet-stream'],timeout=90)
        check(data == files[name], 'Draft asset mismatch: '+name)
        found[name] = asset['id']
    return found

def publish(files):
    preflight()
    # Resume this one signed draft only. Never delete, overwrite or create a release.
    existing = verify_draft(files)
    for name in NAMES:
        if name not in existing:
            upload(name, files[name])
    staged = verify_draft(files)
    check(set(staged) == set(NAMES), 'Incomplete upload')
    preflight()
    draft = api(ENDPOINT)
    check_draft(draft)
    check(len(draft['assets']) == len(NAMES) and
          {a['name']:a['id'] for a in draft['assets']} == staged, 'Draft assets changed')
    result=api(ENDPOINT,'PATCH',{'draft':False,'prerelease':False,'make_latest':'true'})
    check(result['id']==DRAFT_ID and result['tag_name']==TAG and not result['draft'] and not result['prerelease'],'Unexpected publication')
    check(api('releases/latest')['id']==DRAFT_ID,'Check live release manually')
    print('Published and confirmed',TAG)

def check_commit(commit, parent, filename, status):
    change = api('commits/'+commit)
    check(change['sha'] == commit and [p['sha'] for p in change['parents']] == [parent]
          and change['commit']['message'] == 'Release Windows '+TAG, 'Unexpected release history')
    check([(f['filename'],f['status']) for f in change['files']] == [(filename,status)],
          'Unexpected release diff')

if __name__=='__main__':
    check(os.environ.get('GITHUB_REPOSITORY')==REPO and os.environ.get('GITHUB_REF')=='refs/heads/'+BRANCH,
          'Wrong publishing context')
    if sys.argv[1:]==['--preflight']:
        preflight()
    elif sys.argv[1:]==['--publish'] and os.environ.get('GITHUB_EVENT_NAME')=='push':
        event=json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())
        check(event['head_commit']['message']=='Release Windows '+TAG and event['after']==os.environ['GITHUB_SHA'],
              'Explicit versioned release commit required')
        check(event['before'] == SIGNED and not event['forced'], 'Expected one non-forced repair push')
        check_commit(SIGNED, REVIEWED, APPROVAL.as_posix(), 'added')
        check_commit(event['after'], SIGNED, 'checks/publish.py', 'modified')
        publish(verify_assets())
    else:
        raise SystemExit('Specify --preflight or an authorized --publish')

"""Reproduce the two-file Windows change from a pinned employee release, in scratch space only."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import json
import shutil
import subprocess
import sys

archive = Path(sys.argv[1])
if sha256(archive.read_bytes()).hexdigest() != '32ae898d08ee2f78181dfc423d5e2de4176ad901f509f11644d68af53c342bca':
    raise SystemExit('Unexpected v0.2.38 installer')
patch = Path(__file__).resolve().with_name('windows.patch')
scratch = Path('win-check')
scratch.mkdir()
with ZipFile(archive) as installer:
    for name in ('latest.json', 'latest.sig', 'vog-bill-update.zip'):
        (scratch / name).write_bytes(installer.read('payload/' + name))
info = json.loads((scratch / 'latest.json').read_bytes())
base = scratch / 'base'
candidate = scratch / 'candidate'
bundle = scratch / 'vog-bill-update.zip'
if info['version'] != '0.2.38' or sha256(bundle.read_bytes()).hexdigest() != info['sha256']:
    raise SystemExit('Unexpected payload')
with ZipFile(bundle) as z:
    z.extractall(base)
def hashes(root):
    return {f.relative_to(root).as_posix(): sha256(f.read_bytes()).hexdigest()
            for f in root.rglob('*') if f.is_file()}
if hashes(base) != info['files']:
    raise SystemExit('Base files do not match the release')
shutil.copytree(base, candidate)
updater=candidate/'manager/BillUpdater.ps1'
updater.write_bytes(updater.read_bytes().replace(b'\r\n',b'\n'))
subprocess.run(['git', '-c', 'core.autocrlf=false', 'apply', '--directory=' + candidate.as_posix(), str(patch)],check=True)
updater.write_bytes(updater.read_bytes().replace(b'\n',b'\r\n'))
expected = dict(info['files'])
expected.update({
    'extension/updates.js': 'b297b6061d0624aa862417224dc1369d8801cd1c8d7cc8c71055633949727c9f', 'manager/BillUpdater.ps1': '8f8c406545185911bacd13bda0606b6b3feb28834ad24f0699de48dd9450b4aa',
    'extension/manifest.json':'a4af6503ecee4675ee810e7678d294e28ca85121a405ffcad5c2bc18524db45b',
    'extension/bill.js':'ee5add714be899870d7d539d430f0e3a2ff82094f43d1d448a546f99194aae17',
})
if hashes(candidate) != expected:
    raise SystemExit('Candidate files differ from the reviewed patch')
for js in sorted((candidate/'extension').glob('*.js')):
    subprocess.run(['node','--check',str(js)],check=True)
print('Verified all',len(expected),'files. Bill, version, bridge and channel updater verified.')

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
subprocess.run(['git', '-c', 'core.autocrlf=false', 'apply', '--directory=' + candidate.as_posix(), str(patch)],check=True)
expected = dict(info['files'])
expected.update({
    'extension/manifest.json':'a4af6503ecee4675ee810e7678d294e28ca85121a405ffcad5c2bc18524db45b',
    'extension/bill.js':'f63112e3dd0d0c9ea3c74f4e27a44a0bd15bb2102a413bd2aedf760662addec2',
})
if hashes(candidate) != expected:
    raise SystemExit('Candidate files differ from the reviewed patch')
for js in sorted((candidate/'extension').glob('*.js')):
    subprocess.run(['node','--check',str(js)],check=True)
print('Verified all',len(expected),'files. Only bill.js and the version differ.')

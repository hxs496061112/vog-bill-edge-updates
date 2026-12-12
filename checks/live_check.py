"""Verify a published Windows update from GitHub Latest with an isolated employee install."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import os
import shutil
import struct
import subprocess
import sys
import time

from upgrade import check, compare_install

EMPLOYEE_SHA256 = '32ae898d08ee2f78181dfc423d5e2de4176ad901f509f11644d68af53c342bca'
OLD, NEW = '0.2.38', '0.2.39'
PAYLOAD = {'current.json': 'latest.json', 'current.sig': 'latest.sig', 'current.zip': 'vog-bill-update.zip'}


def verify_files(root, folder, info):
    compare_install(root, info)
    files = {p.relative_to(root).as_posix() for part in ('extension', 'manager')
             for p in (root / part).rglob('*') if p.is_file()}
    check(files == set(info['files']), 'Unexpected installed file list')
    for installed, asset in PAYLOAD.items():
        check((root / installed).read_bytes() == (folder / asset).read_bytes(),
              'Installed bytes differ from ' + asset)
    check(not (root / 'native-host.json').exists(), 'Unexpected browser integration')


def live_check(employee, verified):
    check(sys.platform == 'win32', 'A Windows runner is required')
    installer = employee.read_bytes()
    check(sha256(installer).hexdigest() == EMPLOYEE_SHA256, 'Unexpected employee installer')
    expected = json.loads((verified / 'latest.json').read_bytes())
    check(expected['version'] == NEW and len(expected['files']) == 27, 'Wrong target release')
    with ZipFile(verified / 'vog-bill-installer.zip') as package:
        for asset in PAYLOAD.values():
            check(package.read('payload/' + asset) == (verified / asset).read_bytes(),
                  'Target installer payload mismatch: ' + asset)

    with TemporaryDirectory(prefix='vog-live-check-') as temp:
        sandbox = Path(temp)
        local = sandbox / 'local'
        local.mkdir()
        env = {**os.environ, 'LOCALAPPDATA': str(local)}
        root = local / 'VogBillHelper'
        old = sandbox / 'original'
        with ZipFile(BytesIO(installer)) as package:
            package.extractall(old)
        payload = old / 'payload'
        baseline = json.loads((payload / 'latest.json').read_bytes())
        check(baseline['version'] == OLD, 'Unexpected baseline version')

        def run(script, *args, data=None):
            result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-File',
                                     str(script), *args], cwd=sandbox, env=env, input=data,
                                    capture_output=True, timeout=150, check=True)
            return result.stdout

        # The original installer shell registers an Edge host. Exercise only its no-UI
        # install path and place the two unchanged host entry points in this sandbox.
        run(old / 'manager/BillUpdater.ps1', '-Mode', 'Install', '-NoUI', '-PayloadDirectory', str(payload))
        verify_files(root, payload, baseline)
        for name in ('NativeHost.ps1', 'NativeHost.cmd'):
            shutil.copyfile(root / 'manager' / name, root / name)

        data = b'{"action":"update"}'
        message = struct.pack('<I', len(data)) + data
        started = time.monotonic()
        for attempt, wait in enumerate((0, 5, 10, 20, 30), 1):
            if time.monotonic() - started + wait > 90:
                break
            if wait:
                time.sleep(wait)
            output = run(root / 'NativeHost.ps1', data=message)
            check(len(output) >= 4 and struct.unpack('<I', output[:4])[0] == len(output) - 4,
                  'Invalid native messaging frame')
            reply = json.loads(output[4:])
            check(isinstance(reply, dict) and isinstance(reply.get('ok'), bool), 'Invalid native host response')
            if reply['ok']:
                check(reply.get('skipped') is False, 'Unexpected offline or rollback skip')
                check(reply.get('version') in (OLD, NEW), 'Unexpected version from GitHub Latest')
                if reply['version'] == NEW:
                    verify_files(root, verified, expected)
                    from online import to_channel
                    to_channel(root,local,verified.parent/'channel')
                    print(f'Native host upgraded {OLD} to {NEW} via GitHub Latest. Verified all 27 files and release metadata.')
                    return
            # A stale redirect or transient failure is retryable only with the entire
            # baseline still intact. Never substitute a local update for the live feed.
            verify_files(root, payload, baseline)
            print(f'Attempt {attempt}: GitHub Latest has not delivered {NEW}. Baseline verified.', flush=True)
        raise RuntimeError('The native host did not receive the expected live release within the retry window')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('Usage: python checks/live_check.py employee.zip win-check/verified')
    live_check(Path(sys.argv[1]), Path(sys.argv[2]))

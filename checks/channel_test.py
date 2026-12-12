"""Exercise the signed second channel offline under disposable Windows profiles."""
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from upgrade import check, compare_install


UPDATER = 'manager/BillUpdater.ps1'
PAYLOAD = ('latest.json', 'latest.sig', 'vog-bill-update.zip')


def run_updater(local, script, payload=None, *, reject=False):
    args = ['powershell.exe', '-NoProfile', '-NonInteractive', '-File', str(script), '-NoUI']
    if payload is None:
        args.extend(['-Mode', 'Rollback'])
    else:
        args.extend(['-Mode', 'Install', '-PayloadDirectory', str(payload)])
    result = subprocess.run(
        args, cwd=local, env={**os.environ, 'LOCALAPPDATA': str(local)},
        capture_output=True, timeout=150,
    )
    check(result.returncode == (1 if reject else 0),
          f'Unexpected updater exit {result.returncode}: ' +
          (result.stderr + result.stdout).decode('utf-8', 'replace')[-600:])
    check(not (local / 'VogBillHelper/native-host.json').exists(), 'Unexpected integration')


def verify_install(local, payload):
    root = local / 'VogBillHelper'
    compare_install(root, json.loads((payload / 'latest.json').read_bytes()))
    for installed, original in zip(('current.json', 'current.sig', 'current.zip'), PAYLOAD):
        check((root / installed).read_bytes() == (payload / original).read_bytes(),
              'Unexpected installed ' + installed)


def test_channel():
    check(sys.platform == 'win32', 'Use a Windows test machine')
    work = Path('win-check').resolve()
    base = work / 'base'
    bridge = work / 'candidate'
    channel = work / 'channel'
    for directory, version in ((base, '0.2.38'), (bridge, '0.2.39')):
        manifest = json.loads((directory / 'extension/manifest.json').read_bytes())
        check(manifest['version'] == version, 'Unexpected input version for ' + directory.name)
    check(json.loads((work / 'latest.json').read_bytes())['version'] == '0.2.38', 'Wrong base')
    check(json.loads((channel / 'latest.json').read_bytes())['version'] == '0.2.40', 'Wrong channel')

    with TemporaryDirectory(prefix='vog-channel-') as name:
        tmp = Path(name)
        local, fresh, bad = tmp / 'upgrade', tmp / 'fresh', tmp / 'invalid'
        for directory in (local, fresh, bad):
            directory.mkdir()
        with ZipFile(channel / 'vog-bill-installer.zip') as installer:
            for filename in PAYLOAD:
                check(installer.read('payload/' + filename) == (channel / filename).read_bytes(),
                      'Installer payload mismatch: ' + filename)
            check(installer.read(UPDATER) == (bridge / UPDATER).read_bytes(),
                  'Installer shell does not include the reviewed bridge updater')
            # Extract only known inputs, without running Setup or registering a native host.
            for filename in (UPDATER, 'manager/trusted-key.xml', 'manager/Launch.ps1', 'manager/NativeHost.ps1', 'manager/NativeHost.cmd', 'manager/Setup.ps1'):
                installer.extract(filename, tmp / 'installer')

        run_updater(local, base / UPDATER, work)
        verify_install(local, work)
        run_updater(local, local / 'VogBillHelper' / UPDATER, channel, reject=True)
        verify_install(local, work)
        print('0.2.38 rejected the second channel and preserved the original installation.')

        for filename in PAYLOAD:
            (bad / filename).write_bytes((channel / filename).read_bytes())
        (bad / 'latest.sig').write_bytes((work / 'latest.sig').read_bytes())
        run_updater(local, bridge / UPDATER, bad, reject=True)
        verify_install(local, work)
        (bad / 'latest.sig').write_bytes((channel / 'latest.sig').read_bytes())
        archive = bad / 'vog-bill-update.zip'
        data = bytearray(archive.read_bytes())
        data[-1] ^= 1
        archive.write_bytes(data)
        run_updater(local, bridge / UPDATER, bad, reject=True)
        verify_install(local, work)
        print('Bridge rejected a mismatched signature and tampered archive, preserving 0.2.38.')

        run_updater(local, bridge / UPDATER, channel)
        verify_install(local, channel)
        root = local / 'VogBillHelper'
        run_updater(local, root / UPDATER)
        verify_install(local, work)
        marker = json.loads((root / 'skip-online-once.json').read_bytes())
        check(marker['version'] == '0.2.38', 'Missing rollback protection')
        print('0.2.39 updater installed 0.2.40 over 0.2.38 and rollback restored signed 0.2.38.')

        run_updater(fresh, tmp / 'installer' / UPDATER, channel)
        verify_install(fresh, channel)
        print('Fresh offline installation of signed 0.2.40 passed.')


if __name__ == '__main__':
    test_channel()

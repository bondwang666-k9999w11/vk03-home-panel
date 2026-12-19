"""Offline installation tests. No real shortcuts, registry edits or application launches."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from zipfile import ZipFile, ZIP_DEFLATED

from build_setup import build_setup, runtime_requirement

ROOT = Path(__file__).resolve().parents[1]
ID = 'ef41513d-174c-48d8-9ba6-9d5cc919c87f'


def payload(version='0.5.0', product=ID):
    files = {'studio-package.json': json.dumps(dict(packageId=product, version=version)).encode(),
             'uninstall.exe': b'uninstall', '_internal/data.dll': version.encode()}
    if version == '0.5.0':
        files['new/plugin.bin'] = b'added'
        files['VK03Studio.exe'] = b'new'
    else:
        files['old.txt'] = b'obsolete'
        files['VK03Studio.exe'] = b'old'
    files['files.sha256.json'] = json.dumps({
        name: hashlib.sha256(data).hexdigest() for name, data in files.items()}).encode()
    return files


def archive(dest, files):
    with ZipFile(dest, 'w', ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr('VK03Studio/' + name, data)


def snapshot(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            if p.is_file() else None for p in root.rglob('*')}


class InstallerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = Path(cls.enterClassContext(tempfile.TemporaryDirectory(dir=ROOT/'tests')))
        cls.runner = cls.base/'harness.exe'
        fixture = cls.base/'mock.zip'
        archive(fixture, payload())
        build_setup(fixture, cls.runner, '0.5.0', harness=ROOT/'tests/test_setup.cs')
        build_setup(fixture, cls.base/'wizard-smoke.exe', '0.5.0')

    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.base)))
        self.app = self.temp/'测试 路径'
        self.data = self.temp/'VK03Community/VK03Studio'
        for name in ('options.json', 'layouts/我的布局.json', 'assets/background.mp4'):
            path = self.data/name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(os.urandom(48))
        self.before = snapshot(self.data)

    def tearDown(self):
        self.assertEqual(self.before, snapshot(self.data))

    def invoke(self, mode, path=None, extra=(), fail=False):
        proc = subprocess.run([self.runner, mode, path or self.app, *extra],
                              capture_output=True, timeout=120)
        self.assertEqual(proc.returncode, int(fail), proc.stderr.decode('utf8', 'replace'))
        return proc.stderr

    def old(self, version='0.4.5', product=ID):
        for name, data in payload(version, product).items():
            path = self.app/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (self.app/'notes.txt').write_text('personal notes')

    def test_fresh_repair_remove(self):
        self.invoke('default')
        self.invoke('install')
        files = snapshot(self.app)
        self.assertEqual((self.app/'VK03Studio.exe').read_bytes(), b'new')
        (self.app/'_internal/data.dll').unlink()
        self.invoke('install')
        self.assertEqual(snapshot(self.app), files)
        self.invoke('remove')
        self.assertFalse(self.app.exists())

    def test_upgrade_preserves_unmanaged_and_changed_obsolete(self):
        self.old()
        (self.app/'old.txt').write_bytes(b'modified')
        self.invoke('install')
        self.invoke('remove')
        self.assertEqual((self.app/'old.txt').read_bytes(), b'modified')
        self.assertEqual((self.app/'notes.txt').read_text(), 'personal notes')

    def test_vanilla_upgrade(self):
        self.old()
        self.invoke('install')
        self.assertFalse((self.app/'old.txt').exists())
        self.assertEqual((self.app/'VK03Studio.exe').read_bytes(), b'new')
        self.assertFalse(list(self.app.glob('.vk-*')))

    def test_conflict(self):
        self.old()
        for name in ('new/plugin.bin', '_internal/data.dll'):
            with self.subTest(name=name):
                path = self.app/name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(b'user')
                before = snapshot(self.app)
                self.invoke('install', fail=True)
                self.assertEqual(snapshot(self.app), before)
                path.unlink()

    def test_rollback(self):
        self.old()
        before = snapshot(self.app)
        for mode in ('race', 'lock', 'fail'):
            with self.subTest(mode=mode):
                output = self.invoke(mode, fail=True)
                if mode == 'fail':
                    self.assertIn(b'simulated registry error', output)
                self.assertEqual(snapshot(self.app), before)

    def test_new_install_failure(self):
        output = self.invoke('fail', fail=True)
        self.assertIn('simulated registry error', output.decode('utf8','replace'))
        self.assertFalse(self.app.exists())

    def test_protected_path(self):
        for path in ('C:\\', r'C:\VK03', r'C:\VK03\x', r'C:\Windows\app',
                     r'C:\Program Files (x86)\Myth.Cool', r'..\bad', str(self.temp/'..'/'bad'),
                     str(Path(os.environ['LOCALAPPDATA'])/'VK03Community/VK03Studio')):
            with self.subTest(path=path):
                self.invoke('target', path, fail=True)

    def test_unrelated_directory(self):
        self.invoke('install', self.data, fail=True)

    def test_wrong_identity(self):
        self.old(product='foreign')
        before = snapshot(self.app)
        self.invoke('install', fail=True)
        self.assertEqual(snapshot(self.app), before)

    def test_downgrade(self):
        self.old('0.6.0')
        before = snapshot(self.app)
        self.invoke('install', fail=True)
        self.assertEqual(snapshot(self.app), before)

    def test_bad_package(self):
        self.old()
        before = snapshot(self.app)
        for name in ('../escape', 'D:/outside', 'hidden', 'VK03Studio.exe', 'UNINSTALL.EXE',
                     'NUL.txt', 'files.sha256.json', 'absent'):
            with self.subTest(name=name):
                files = payload()
                if name=='absent':
                    del files['uninstall.exe']
                else:
                    files[name] = b'corrupt'
                archive(self.temp/'bad.zip', files)
                self.invoke('install', extra=(self.temp/'bad.zip',), fail=True)
                self.assertEqual(snapshot(self.app), before)

    def test_missing_runtime_and_higher_requirement(self):
        self.invoke('runtime', self.temp)

    @unittest.skipUnless(os.environ.get('VK03_LEGACY_ARCHIVE'), 'optional runtime fixtures')
    def test_real_runtime_inventory(self):
        files = payload()
        with ZipFile(os.environ['VK03_LEGACY_ARCHIVE']) as z:
            for p in z.namelist():
                if Path(p).name.lower().startswith(('vcruntime140','msvcp140')) and p.endswith('.dll'):
                    files[p.removeprefix('VK03Studio/')] = z.read(p)
        del files['files.sha256.json']
        files['files.sha256.json'] = json.dumps({
            name: hashlib.sha256(data).hexdigest() for name, data in files.items()}).encode()
        fixture = self.temp/'runtime.zip'
        archive(fixture, files)
        self.assertTrue(runtime_requirement(fixture).startswith('14.'))
        self.runner = self.temp/'runtimes.exe'
        build_setup(fixture, self.runner, '0.5.0', harness=ROOT/'tests/test_setup.cs')
        self.invoke('install')
        manifest = json.loads((self.app/'files.sha256.json').read_text(encoding='utf-8-sig'))
        for path, digest in manifest.items():
            self.assertEqual(hashlib.sha256((self.app/path).read_bytes()).hexdigest(), digest)
        self.assertEqual(len(manifest)+1, sum(p.is_file() for p in self.app.rglob('*')))
        self.invoke('remove')
        self.assertFalse(self.app.exists())

    def test_shortcut_ownership(self):
        self.invoke('links', self.temp)

    @unittest.skipUnless(os.environ.get('VK03_LEGACY_ARCHIVE'), 'optional local Studio ZIP')
    def test_legacy_archive(self):
        with ZipFile(os.environ['VK03_LEGACY_ARCHIVE']) as z:
            self.assertTrue(all(p.startswith('VK03Studio/') and '..' not in p for p in z.namelist()))
            z.extractall(self.temp)
        self.app = self.temp/'VK03Studio'
        notes = self.app/'本地素材.txt'
        notes.write_bytes(b'keep')
        before = snapshot(self.app)
        output = self.invoke('fail', fail=True)
        self.assertIn('simulated registry error', output.decode('utf8','replace'))
        self.assertEqual(snapshot(self.app), before)
        self.invoke('install')
        self.assertEqual((self.app/'VK03Studio.exe').read_bytes(), b'new')
        self.invoke('remove')
        self.assertEqual(list(self.app.rglob('*')), [notes])
        self.assertEqual(notes.read_bytes(), b'keep')

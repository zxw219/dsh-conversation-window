"""Private temporary copies only. Never install, schedule or start Desktop in these tests."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import auto_adapter as aa


class Sandbox(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        self.resources = self.home / 'resources'
        self.resources.mkdir()
        self.target = self.resources / 'app.asar'
        self.state = self.home / 'local-state'
        self.state.mkdir()

    def invoke(self, mode):
        with redirect_stdout(io.StringIO()):
            return aa.update(self.resources, self.state, mode)


class TransactionTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.target.write_bytes(b'original')
        self.candidate = self.home / 'new.asar'
        self.candidate.write_bytes(b'candidate')
        self.original = self.home / 'backup.asar'
        self.original.write_bytes(b'original')
        self.old = aa.digest(self.target)
        self.new = aa.digest(self.candidate)

    def swap(self, after=lambda: None):
        aa.replace_checked(self.target, self.old, self.candidate, self.new, self.original, 'test', after)

    @patch.object(aa, 'desktop_info', return_value=(None, False))
    def test_failed_readback_restores_the_previous_bytes(self, info):
        def fail():
            raise ValueError('bad readback')
        with self.assertRaisesRegex(ValueError, 'bad readback'):
            self.swap(fail)
        self.assertEqual(aa.digest(self.target), self.old)

    @patch.object(aa, 'desktop_info', return_value=(None, False))
    def test_never_overwrite_an_update_during_or_after_preparation(self, info):
        def another_update():
            self.target.write_bytes(b'new desktop')
            raise ValueError('simulated update')
        with self.assertRaisesRegex(ValueError, 'simulated update'):
            self.swap(another_update)
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            self.swap()
        self.assertEqual(self.target.read_bytes(), b'new desktop')

    @patch.object(aa, 'desktop_info', return_value=(None, True))
    def test_app_reopened_during_tests(self, info):
        with self.assertRaisesRegex(RuntimeError, 'restarted'):
            self.swap()
        self.assertEqual(aa.digest(self.target), self.old)

    def test_damaged_backup_and_candidate_are_not_accepted(self):
        self.candidate.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            self.swap()
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            aa.keep_backup(self.target, self.candidate, self.old)
        self.assertEqual(self.candidate.read_bytes(), b'changed')
        self.assertEqual(aa.digest(self.target), self.old)

    def test_process_lock_releases_and_invalid_archive_is_blocked(self):
        with aa.exclusive(self.state):
            with self.assertRaises(OSError):
                self.invoke('apply')
        with self.assertRaises((ValueError, struct.error)):
            self.invoke('poll')
        self.assertEqual(self.invoke('poll'), 'BLOCKED')
        self.assertEqual(aa.digest(self.target), self.old)

    def test_unrecognized_desktop_cannot_use_a_stale_record(self):
        aa.write_json(self.state / (self.old + '.json'), {'original': '../../archive', 'patched': self.old})
        with self.assertRaisesRegex(ValueError, 'record'):
            self.invoke('restore')
        self.assertEqual(aa.digest(self.target), self.old)


def simulate_upgrade(source, destination):
    """Only a version metadata change. Keep the payload layout and update its integrity."""
    with source.open('rb') as src:
        base, header = aa.read_header(src)
        entry = header['files']['package.json']
        original = aa.read_entry(src, base, entry)
        data = original.replace(b'0.3.0-rc.4', b'0.3.0-rc.5')
        assert data != original
        entry['integrity'] = aa.integrity(data)
        encoded = json.dumps(header, separators=(',', ':'), ensure_ascii=False).encode('utf8')
        padded = encoded + bytes((-len(encoded)) % 4)
        src.seek(base)
        with destination.open('wb') as dst:
            dst.write(struct.pack('<4I', 4, len(padded)+8, len(padded)+4, len(encoded)))
            dst.write(padded)
            shutil.copyfileobj(src, dst, length=4194304)
            dst.seek(16 + len(padded) + int(entry['offset']))
            dst.write(data)


class EndToEndCopyTests(Sandbox):
    def test_simulated_compatible_update_and_restore(self):
        default = Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs/DeepSeek Harness/resources' / aa.LEGACY_BACKUP
        source = Path(os.environ.get('DSH_RC4_ASAR', default))
        if not source.is_file() or aa.digest(source) != aa.ORIGINAL or not shutil.which('node'):
            self.skipTest('Requires the pinned local rc.4 archive and Node')
        simulate_upgrade(source, self.target)
        before = aa.digest(self.target)
        # Synthetic version cannot have a signed executable. Only mock that OS probe.
        node = Path(shutil.which('node'))
        with patch.object(aa, 'desktop_info', return_value=(node, True)):
            self.assertEqual(self.invoke('poll'), 'WAIT')
            self.assertEqual(aa.digest(self.target), before)
        with patch.object(aa, 'desktop_info', return_value=(node, False)):
            with patch.object(aa, 'run_tests', side_effect=RuntimeError('simulated test failure')):
                with self.assertRaisesRegex(RuntimeError, 'test failure'):
                    self.invoke('apply')
                self.assertEqual(aa.digest(self.target), before)
                self.assertEqual(self.invoke('poll'), 'BLOCKED')
            self.assertEqual(self.invoke('apply'), 'INSTALLED')
            after = aa.digest(self.target)
            self.assertNotEqual(after, before)
            self.assertNotEqual(after, aa.PATCHED)
            self.assertEqual(self.invoke('poll'), 'INSTALLED')
            self.assertEqual(self.invoke('restore'), 'PAUSED')
            self.assertEqual(aa.digest(self.target), before)
            self.assertEqual(self.invoke('poll'), 'PAUSED')
            self.assertEqual(aa.digest(source), aa.ORIGINAL)
            self.assertTrue((self.state / (before + '.asar')).is_file())


if __name__ == '__main__':
    unittest.main()

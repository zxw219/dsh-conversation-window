"""Run with python -m unittest discover -s tests -p test_compatibility.py."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.build_adapter import leaves, read_entry, read_header
from scripts.compatibility import MAIN, PRELOAD, WORKSPACE, derive_spec, version_key

BASELINE = json.loads((ROOT / 'adapter/changes.json').read_text(encoding='utf8'))
META = {
    'name': '@deepseek-ai/dsh-desktop', 'dshDesktopAppId': 'com.deepseek.dsh',
    'type': 'module', 'main': MAIN, 'dshDesktopUpdateChannel': 'stable',
    'dshBuildCommit': 'a' * 40, 'dshBuildDirty': False, 'version': '0.3.0-rc.5',
}


class EligibilityTests(unittest.TestCase):
    def test_accepts_only_ordered_stable_and_rc_versions(self):
        ordered = ['0.3.0-rc.4', '0.3.0-rc.10', '0.3.0', '0.3.1-rc.1', '0.3.1', '0.3.12']
        self.assertEqual(sorted(reversed(ordered), key=version_key), ordered)
        for version in [None, 3, '0.3.01', '0.3.0-rc.05', '0.3.1-beta.3', '0.4.0', '1.3.1', '0.3.0+dirty']:
            with self.subTest(version=version), self.assertRaises(ValueError):
                version_key(version)
        for version in ['0.3.0-rc.3', BASELINE['desktopVersion']]:
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, 'newer'):
                derive_spec(dict(META, version=version), {}, BASELINE)

    def test_rejects_foreign_dirty_and_unidentified_builds_before_reading_js(self):
        for key, value in [('dshBuildCommit', 'not-hex'), ('dshBuildDirty', 0), ('dshBuildDirty', True),
                           ('name', 'other'), ('dshDesktopAppId', None), ('dshDesktopUpdateChannel', 'nightly'),
                           ('main', 'unrelated.js'), ('type', 'commonjs')]:
            with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, 'metadata|clean'):
                derive_spec({**META, key: value}, {}, BASELINE)

    def test_reports_missing_or_ambiguous_anchor(self):
        marker = BASELINE['changes'][0]['edits'][0]['old'].encode()
        for n in (0, 2):
            with self.subTest(n=n), self.assertRaisesRegex(ValueError, f'found {n}'):
                derive_spec(META, {MAIN: marker * n}, BASELINE)
        with self.assertRaisesRegex(ValueError, 'existing conversation'):
            derive_spec(META, {MAIN: b'dsh-desktop:conversation-open'}, BASELINE)


class LocalArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs/DeepSeek Harness/resources'
        source = Path(os.environ.get('DSH_RC4_ASAR', base / 'app.before-conversation-window-plugin.asar'))
        if not source.is_file():
            raise unittest.SkipTest('DSH_RC4_ASAR not available')
        cls.originals = {}
        with source.open('rb') as f:
            offset, header = read_header(f)
            entries = dict(leaves(header))
            for change in BASELINE['changes']:
                data = read_entry(f, offset, entries[change['path']])
                if hashlib.sha256(data).hexdigest() != change['sha256']:
                    if 'DSH_RC4_ASAR' not in os.environ:
                        raise unittest.SkipTest('Local backup is not rc.4')
                    raise AssertionError('Expected reviewed rc.4 source')
                cls.originals[change['path']] = data

    def test_compatible_upgrade_derives_fresh_pins_without_mutating_reviewed_edits(self):
        before = copy.deepcopy(BASELINE)
        files = {**self.originals, MAIN: self.originals[MAIN] + b'\n// unrelated change'}
        spec = derive_spec(META, files, BASELINE)
        self.assertEqual(spec['desktopVersion'], META['version'])
        self.assertEqual(BASELINE, before)
        self.assertNotEqual(BASELINE['changes'][0]['sha256'], spec['changes'][0]['sha256'])
        self.assertEqual(BASELINE['changes'][1:], spec['changes'][1:])
        for old, change in zip(BASELINE['changes'], spec['changes']):
            data = files[change['path']]
            self.assertEqual(change['sha256'], hashlib.sha256(data).hexdigest())
            self.assertEqual(change['edits'], old['edits'])
            for edit in change['edits']:
                data = data.replace(edit['old'].encode(), edit['new'].encode(), 1)
            self.assertEqual(change['resultSha256'], hashlib.sha256(data).hexdigest())

    def test_changed_semantics_stop_even_when_all_anchors_match(self):
        for path, token in [(MAIN, b'webviewTag: primary'), (MAIN, b'headers.origin !== "dsh-app://app"'),
                            (MAIN, b'throw new Error("Rejected Platform command")'),
                            (PRELOAD, b'process.isMainFrame ? createProductApi()'),
                            (WORKSPACE, b'const reference=this.sessions.retain(target,'),
                            (WORKSPACE, b'if(saved.subagentAddress!==void 0)')]:
            with self.subTest(path=path, token=token):
                data = self.originals[path]
                self.assertEqual(data.count(token), 1)
                files = {**self.originals, path: data.replace(token, b' /* changed */ ' + token, 1)}
                with self.assertRaisesRegex(ValueError, 'changed'):
                    derive_spec(META, files, BASELINE)

    def test_ambiguous_probe_outside_guarded_regions_is_rejected(self):
        files = {**self.originals, MAIN: self.originals[MAIN] + b'\nfunction createWindow(){}'}
        with self.assertRaisesRegex(ValueError, 'found 2'):
            derive_spec(META, files, BASELINE)


if __name__ == '__main__':
    unittest.main()

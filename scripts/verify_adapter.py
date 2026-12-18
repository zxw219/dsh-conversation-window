"""Verify a local candidate without starting Electron or importing the application."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

if __package__:
    from .build_adapter import MANAGER, ROOT, WORKSPACE, integrity, leaves, manager_bytes, read_entry, read_header
else:
    from build_adapter import MANAGER, ROOT, WORKSPACE, integrity, leaves, manager_bytes, read_entry, read_header

MAIN = 'lib/main.js'
PRELOAD = 'lib/preload-app.cjs'
CHECKS = (
    (MANAGER, b'createConversationWindows'),
    (MAIN, b'./conversation-windows.mjs'),
    (MAIN, b"ipcMain.handle('dsh-desktop:conversation-open'"),
    (MAIN, b'conversationWindows.owns'),
    (PRELOAD, b'conversations: { openWindow'),
    (PRELOAD, b'dsh-desktop:conversation-open'),
    (WORKSPACE, b'get(`conversation`)'),
)


def _changes(spec):
    changes = {item['path']: item for item in spec['changes']}
    if set(changes) != {MAIN, PRELOAD, WORKSPACE} or len(spec['changes']) != 3:
        raise ValueError('Expected exactly the reviewed three patch targets')
    return changes


def verify(source: Path, candidate: Path, spec: dict):
    """Compare the full ASAR index and payload, allowing precisely the specified edits."""
    changes = _changes(spec)
    with source.open('rb') as src, candidate.open('rb') as dst:
        original_base, expected = read_header(src)
        base, header = read_header(dst)
        lib = expected['files']['lib']['files']
        if 'conversation-windows.mjs' in lib:
            raise ValueError('Original already contains the conversation adapter')
        lib['conversation-windows.mjs'] = {}
        entries = dict(leaves(header))
        if json.loads(read_entry(dst, base, entries['package.json']))['version'] != spec['desktopVersion']:
            raise ValueError('Candidate desktop version mismatch')

        # Derive the expected index from the original tree. Directories, unpacked
        # entries and links keep their metadata. Packed files get new offsets.
        offset = 0
        modified = {}
        for path, entry in leaves(expected):
            if entry.get('unpacked') or 'link' in entry:
                continue
            data = read_entry(dst, base, entries[path])
            if path == MANAGER:
                if data != manager_bytes():
                    raise ValueError('Injected module differs from the local adapter')
            else:
                original = read_entry(src, original_base, entry)
                if entry.get('integrity') != integrity(original):
                    raise ValueError('Invalid source entry integrity: ' + path)
                if path in changes:
                    if entry['integrity']['hash'] != changes[path]['sha256']:
                        raise ValueError('Source hash mismatch: ' + path)
                    if hashlib.sha256(data).hexdigest() != changes[path]['resultSha256']:
                        raise ValueError('Patched hash mismatch: ' + path)
                elif original != data:
                    raise ValueError('Unexpected change: ' + path)
            if path in changes or path == MANAGER:
                modified[path] = data
                entry.update(size=len(data), integrity=integrity(data))
            entry['offset'] = str(offset)
            offset += len(data)
        if header != expected or dst.seek(0, os.SEEK_END) != base + offset:
            raise ValueError('Candidate directory, file metadata or archive length mismatch')
        for path, marker in CHECKS:
            if marker not in modified[path]:
                raise ValueError(f'Missing adapter marker in {path}: {marker!r}')
    print('RESULT PASS (7/7 markers, full ASAR comparison)')


def run_tests(workdir: Path, spec: dict, node: Path):
    """Check syntax and run the four local suites against this exact build."""
    changes = _changes(spec)
    workdir = workdir.resolve(strict=True)
    node = node.resolve(strict=True)
    # Exclude inherited NODE_OPTIONS, NODE_PATH, test selection and Electron settings.
    env = {key: os.environ[key] for key in ('SystemRoot', 'TEMP', 'TMP', 'HOME', 'USERPROFILE')
           if key in os.environ}
    env.update(DSH_ADAPTER_TEST_DIR=str(workdir),
               DSH_ADAPTER_MAIN_SHA256=changes[MAIN]['resultSha256'],
               DSH_ADAPTER_CLIENT_SHA256=changes[WORKSPACE]['resultSha256'])

    def run(args, data=b''):
        result = subprocess.run([str(node), *args], cwd=ROOT, env=env, input=data,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        output = result.stdout.decode('utf8', errors='replace')
        if result.returncode:
            raise RuntimeError(f'Node validation failed ({args[0]}): {output[-2000:]}')
        return output

    with (workdir / 'app.conversation-window.asar').open('rb') as archive:
        base, header = read_header(archive)
        entries = dict(leaves(header))
        for path in (*changes, MANAGER):
            data = read_entry(archive, base, entries[path])
            expected = changes[path]['resultSha256'] if path in changes else hashlib.sha256(manager_bytes()).hexdigest()
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError('Test input changed: ' + path)
            mode = 'commonjs' if path == PRELOAD else 'module'
            run(['--check', '--input-type=' + mode], data)

    suites = ('conversation-windows', 'plugin', 'routing', 'desktop')
    report = run(['--test', '--test-reporter=tap', *(f'tests/{name}.test.mjs' for name in suites)])
    totals = dict(re.findall(r'^# (tests|pass) (\d+)\s*$', report, re.MULTILINE))
    if int(totals.get('tests', 0)) < 20 or totals.get('pass') != totals.get('tests'):
        raise RuntimeError('Incomplete desktop test run: ' + report[-1000:])
    print(f"PASS syntax and {totals['pass']} adapter tests")

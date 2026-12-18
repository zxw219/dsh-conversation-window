"""Offline Windows Desktop repair. Never launches or stops DSH, or changes the reviewed spec."""
import argparse
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

# The scheduled command uses Python -I (ignore PYTHONPATH and user site packages).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_adapter import ROOT, MANAGER, build, integrity, leaves, read_entry, read_header
from compatibility import derive_spec
from verify_adapter import run_tests, verify

BASE = json.loads((ROOT / 'adapter/changes.json').read_text('utf8'))
ORIGINAL = '715c9f5238f0a22f374506f3c529efb6f5085119703e8a7acc47e1982f58f80e'
PATCHED = '4d747397835509bc2bbdcefb640322472cc121411cc593c295405547a90bba83'
PLUGIN = json.loads((ROOT / 'package.json').read_text('utf8'))
LEGACY_BACKUP = 'app.before-conversation-window-plugin.asar'
LEGACY_RECORD = 'conversation-window-plugin.sha256'


class DesktopBusy(RuntimeError):
    """A normal user restart is retryable, unlike a failed validation."""


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(4194304), b''):
            h.update(block)
    return h.hexdigest()


def require_hash(path, expected):
    if digest(path) != expected:
        raise ValueError(f'SHA-256 mismatch: {path.name}')


def write_json(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode='w', encoding='utf8') as f:
        tmp = Path(f.name)
        json.dump(data, f, indent=2, ensure_ascii=False)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path):
    return json.loads(path.read_text('utf8')) if path.exists() else {}


@contextmanager
def exclusive(state):
    """OS releases the lock even after a crash. Never remove another process's lock."""
    state.mkdir(parents=True, exist_ok=True)
    with (state / 'update.lock').open('a+b') as lock:
        if os.name == 'nt':
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def desktop_info(resources, version):
    """Require the actual installed publisher, matching version and local runtime."""
    exe = resources.parent / 'DeepSeek Harness.exe'
    node = resources / 'runtime/primary-runtime/dependencies/node/bin/node.exe'
    runtime = read_json(resources / 'runtime/primary-runtime/runtime.json')
    if runtime.get('desktopVersion') != version or runtime.get('platform') != 'win32':
        raise ValueError('Desktop runtime version does not match app.asar')
    command = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$env:PSModulePath = Join-Path $PSHOME 'Modules'
$exe = Get-Item -LiteralPath $env:DSH_CHECK_EXE
$node = Get-Item -LiteralPath $env:DSH_CHECK_NODE
function Confirm-Publisher($path, $company) {
    $sig = Get-AuthenticodeSignature -LiteralPath $path
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.GetNameInfo('SimpleName', $false) -ne $company) {
        throw "Cannot confirm publisher of $path"
    }
}
Confirm-Publisher $exe.FullName 'Hangzhou DeepSeek Artificial Intelligence Co., Ltd.'
Confirm-Publisher $node.FullName 'OpenJS Foundation'
if ($exe.VersionInfo.FileVersion -ne $env:DSH_CHECK_VERSION) {throw 'Unexpected desktop version'}
if (@(Get-Process -Name 'DeepSeek Harness' -ErrorAction SilentlyContinue).Count -gt 0) { 'RUNNING' } else { 'CLOSED' }
"""
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    result = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-Command', command],
                            env=dict(os.environ, DSH_CHECK_EXE=str(exe), DSH_CHECK_NODE=str(node),
                                     DSH_CHECK_VERSION=version),
                            capture_output=True, encoding='utf8', errors='replace', timeout=45,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    status = result.stdout.strip()
    if result.returncode or status not in ('CLOSED', 'RUNNING'):
        raise ValueError('Desktop signature/version check failed: ' + result.stderr.strip()[:350])
    return node, status == 'RUNNING'


def inspect_archive(source):
    with source.open('rb') as src:
        base, header = read_header(src)
        entries = dict(leaves(header))
        if MANAGER in entries:
            raise ValueError('Unknown or partially installed adapter. Manual review required.')
        def checked(path):
            entry = entries[path]
            if not 0 < entry['size'] <= 32 * 1024 * 1024:
                raise ValueError('Unexpected entry size: ' + path)
            data = read_entry(src, base, entry)
            if entry.get('integrity') != integrity(data):
                raise ValueError('ASAR integrity mismatch: ' + path)
            return data
        meta = json.loads(checked('package.json'))
        sources = {change['path']: checked(change['path']) for change in BASE['changes']}
        return meta, sources


def prepare(source, src_hash, work, node, spec):
    """Build and verify a private, immutable candidate for this exact archive only."""
    candidate = work / 'app.conversation-window.asar'
    build(source, candidate, spec=spec, workdir=work)
    candidate_hash = digest(candidate)
    if src_hash == ORIGINAL and candidate_hash != PATCHED:
        raise ValueError('Rebuilt archive differs from the pinned candidate')
    verify(source, candidate, spec)
    run_tests(work, spec, node)
    require_hash(candidate, candidate_hash)
    require_hash(source, src_hash)
    return candidate, candidate_hash


def keep_backup(source, path, expected):
    """Do not replace previous backups, including the legacy rc.4 original."""
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            copy = Path(tmp) / 'original.asar'
            shutil.copyfile(source, copy)
            require_hash(copy, expected)
            os.link(copy, path)
    require_hash(path, expected)


def replace_checked(target, current, source, expected, previous, version, verify_after):
    """Stage on the target volume, recheck after all slow steps and swap atomically."""
    with tempfile.TemporaryDirectory(prefix='.dsh-window-', dir=target.parent) as tmp:
        staged = Path(tmp) / 'staged.asar'
        shutil.copyfile(source, staged)
        require_hash(staged, expected)
        require_hash(previous, current)
        if desktop_info(target.parent, version)[1]:
            raise DesktopBusy('Desktop restarted during preparation; no replacement made')
        require_hash(target, current)
        staged.replace(target)
        try:
            require_hash(target, expected)
            verify_after()
        except Exception:
            # Never roll back over an unrelated update or a restarted desktop.
            if digest(target) == expected and not desktop_info(target.parent, version)[1]:
                shutil.copyfile(previous, staged)
                require_hash(staged, current)
                require_hash(target, expected)
                staged.replace(target)
                require_hash(target, current)
            raise


def installed_backup(target, state, current):
    if current == PATCHED:
        legacy = target.parent / LEGACY_RECORD
        if legacy.exists() and legacy.read_text('ascii').strip().lower() == PATCHED:
            return target.parent / LEGACY_BACKUP, ORIGINAL
    record = read_json(state / (current + '.json'))
    if not record:
        return None
    original = record.get('original', '')
    if record.get('patched') != current or not re.fullmatch('[0-9a-f]{64}', original):
        raise ValueError('Invalid adapter installation record')
    return state / (original + '.asar'), original


def update(resources, state, mode):
    """All inputs live on disk. Receipts are indexed by hash, never by a user-supplied path."""
    target = resources / 'app.asar'
    status = state / 'status.json'
    version = None
    current = None
    stamp = None

    def finish(phase, message, *, saved_stamp=None):
        report = dict(phase=phase, message=message, version=version, sha256=current,
                      stamp=stamp if saved_stamp is None else saved_stamp,
                      time=datetime.now().astimezone().isoformat(timespec='seconds'))
        write_json(status, report)
        print(phase, message)
        return phase

    def identity():
        st = target.stat()
        return [str(resources), PLUGIN['version'], st.st_ino, st.st_mtime_ns, st.st_size]

    with exclusive(state):
        try:
            stamp = identity()
            if mode == 'poll':
                last = read_json(status)
                if last.get('stamp') == stamp and last.get('phase') in ('INSTALLED', 'PAUSED', 'BLOCKED'):
                    return last['phase']
            current = digest(target)
            installed = installed_backup(target, state, current)
            if mode == 'restore' and not installed:
                raise ValueError('No matching installation record. Nothing to restore.')
            if installed:
                source, src_hash = installed
                require_hash(source, src_hash)
            else:
                source, src_hash = target, current

            meta, originals = inspect_archive(source)
            version = meta['version']
            spec = BASE if src_hash == ORIGINAL else derive_spec(meta, originals, BASE)
            if installed and mode in ('poll', 'apply'):
                return finish('INSTALLED', 'Adapter already installed. Backup verified.')
            paused = state / (src_hash + '.paused')
            if mode == 'poll' and paused.exists():
                return finish('PAUSED', 'Manual rollback respected. Run apply to reinstall.')
            node, running = desktop_info(resources, version)
            if running and mode != 'check':
                return finish('WAIT', 'Exit DSH from the tray. No files were replaced.')
            with tempfile.TemporaryDirectory(dir=state) as tmp:
                candidate, built = prepare(source, src_hash, Path(tmp), node, spec)
                if installed and current != built:
                    raise ValueError('Installed archive does not match a verified rebuild')
                if mode == 'check':
                    if installed:
                        verify(source, target, spec)
                    return finish('VERIFIED', 'Build, comparison and tests passed. No changes to DSH.')
                if mode == 'restore':
                    paused.touch()
                    replace_checked(target, current, source, src_hash, candidate, version,
                                    lambda: require_hash(target, src_hash))
                    current = src_hash
                    return finish('PAUSED', 'Original restored. Automatic repair paused for this build.',
                                  saved_stamp=identity())

                backup = state / (src_hash + '.asar')
                keep_backup(target, backup, src_hash)
                # Write receipt before swapping. It is valid only for the exact new hash.
                write_json(state / (built + '.json'), dict(original=src_hash, patched=built, version=version))
                replace_checked(target, current, candidate, built, backup, version,
                                lambda: verify(backup, target, spec))
                current = built
                paused.unlink(missing_ok=True)
                return finish('INSTALLED', 'Adapter installed and verified. You can start DSH.',
                              saved_stamp=identity())
        except DesktopBusy as exc:
            return finish('WAIT', str(exc))
        except OSError as exc:
            if getattr(exc, 'winerror', None) in (32, 33):
                return finish('WAIT', 'Files are still in use. Wait until DSH has exited.')
            finish('BLOCKED', str(exc))
            raise
        except Exception as exc:
            finish('BLOCKED', f'{type(exc).__name__}: {exc}')
            raise


def main():
    local = Path(os.environ['LOCALAPPDATA'])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['check', 'apply', 'restore', 'status', 'poll'])
    parser.add_argument('--resources', type=Path, default=local / 'Programs/DeepSeek Harness/resources')
    args = parser.parse_args()
    state = local / 'DSH-Conversation-Window'
    if args.mode == 'status':
        print(json.dumps(read_json(state / 'status.json'), ensure_ascii=False, indent=2))
        return 0
    try:
        if args.mode == 'poll':
            # Stop repairing when the user removes the bundle from their desktop profile.
            profile = Path(os.environ.get('DSH_HOME') or Path.home() / '.dsh') / 'profiles/desktop'
            packages = read_json(profile / 'package.json').get('dsh', {}).get('profile', {}).get('bundles', [])
            if PLUGIN['name'] not in packages or not (profile / 'node_modules' / PLUGIN['name'] / 'package.json').is_file():
                return 0
        phase = update(args.resources.resolve(strict=True), state, args.mode)
        return {'WAIT': 3, 'BLOCKED': 2}.get(phase, 0)
    except Exception as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

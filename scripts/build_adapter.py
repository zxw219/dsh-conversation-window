"""Build locally from an owned DSH archive; never downloads or installs anything."""
import argparse
import copy
import hashlib
import json
import pathlib
import struct

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANAGER = 'lib/conversation-windows.mjs'
WORKSPACE = 'dsh/node_modules/@deepseek-ai/dsh-client-ui-workspace/lib/client.js'


def read_header(src):
    src.seek(0)
    size, packed, payload, length = struct.unpack('<4I', src.read(16))
    if size != 4 or packed != 4 + payload or payload != 4 + length + (-length) % 4 or length > 64 * 1024 * 1024:
        raise ValueError('Invalid ASAR header size')
    header = json.loads(src.read(length))
    if src.read((-length) % 4) != bytes((-length) % 4):
        raise ValueError('Invalid ASAR header padding')
    return 8 + packed, header


def read_entry(src, base, entry):
    src.seek(base + int(entry['offset']))
    data = src.read(entry['size'])
    if len(data) != entry['size']:
        raise EOFError('Truncated ASAR entry at offset ' + entry['offset'])
    return data


def manager_bytes():
    # GitHub tarballs use LF, Windows checkouts use CRLF. Pin identical injected bytes.
    text = (ROOT / 'adapter/conversation-windows.mjs').read_text(encoding='utf8')
    return text.replace('\n', '\r\n').encode('utf8')


def integrity(data):
    size = 4194304
    digest = hashlib.sha256(data).hexdigest()
    blocks = [digest] if len(data) <= size else [
        hashlib.sha256(data[i:i+size]).hexdigest() for i in range(0, len(data), size)]
    return {'algorithm': 'SHA256', 'hash': digest, 'blockSize': size, 'blocks': blocks}


def leaves(tree, prefix=''):
    for name, entry in tree['files'].items():
        path = prefix + name
        if 'files' in entry:
            yield from leaves(entry, path + '/')
        else:
            yield path, entry


def build(source, output, *, spec=None, workdir=None):
    workdir = ROOT / 'build' if workdir is None else workdir
    workspace_file = workdir / 'workspace-client.js'
    if source.resolve() in (output.resolve(), workspace_file.resolve()) or (output.exists() and source.samefile(output)):
        raise ValueError('Never overwrite the source archive while building')
    if spec is None:
        spec = json.loads((ROOT / 'adapter/changes.json').read_text(encoding='utf8'))
    with source.open('rb') as src:
        base, header = read_header(src)
        old_entries = dict(leaves(copy.deepcopy(header)))
        if MANAGER in old_entries:
            raise ValueError('Source already contains ' + MANAGER)

        if json.loads(read_entry(src, base, old_entries['package.json']))['version'] != spec['desktopVersion']:
            raise ValueError('Unsupported desktop version; no archive written')
        replacements = {}
        for change in spec['changes']:
            data = read_entry(src, base, old_entries[change['path']])
            if hashlib.sha256(data).hexdigest() != change['sha256']:
                raise ValueError('Unsupported or already patched file: ' + change['path'])
            text = data.decode('utf8')
            for edit in change['edits']:
                if text.count(edit['old']) != 1:
                    raise ValueError('Patch context not unique: ' + change['path'])
                text = text.replace(edit['old'], edit['new'], 1)
            patched = text.encode('utf8')
            if hashlib.sha256(patched).hexdigest() != change['resultSha256']:
                raise ValueError('Result hash mismatch: ' + change['path'])
            replacements[change['path']] = patched
        replacements[MANAGER] = manager_bytes()
        header['files']['lib']['files']['conversation-windows.mjs'] = {}
        offset = 0
        for path, entry in leaves(header):
            if entry.get('unpacked') or 'link' in entry:
                continue
            if path in replacements:
                data = replacements[path]
                entry['size'] = len(data)
                entry['integrity'] = integrity(data)
            entry['offset'] = str(offset)
            offset += entry['size']
        encoded = json.dumps(header, separators=(',', ':'), ensure_ascii=False).encode('utf8')
        packed = struct.pack('<II', 4 + len(encoded) + (-len(encoded)) % 4, len(encoded)) + encoded + b'\0' * ((-len(encoded)) % 4)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open('wb') as dst:
            dst.write(struct.pack('<II', 4, len(packed)))
            dst.write(packed)
            for path, entry in leaves(header):
                if entry.get('unpacked') or 'link' in entry:
                    continue
                if path in replacements:
                    dst.write(replacements[path])
                else:
                    old = old_entries[path]
                    src.seek(base + int(old['offset']))
                    remaining = old['size']
                    while remaining:
                        chunk = src.read(min(remaining, 4194304))
                        if not chunk:
                            raise EOFError(path)
                        dst.write(chunk)
                        remaining -= len(chunk)
    # Ignored local test artifact, never distributed in the repository.
    workdir.mkdir(exist_ok=True, parents=True)
    workspace_file.write_bytes(replacements[WORKSPACE])
    print('Built locally: ' + str(output))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=pathlib.Path)
    parser.add_argument('--output', type=pathlib.Path, default=ROOT / 'build/app.conversation-window.asar')
    args = parser.parse_args()
    build(args.source, args.output)

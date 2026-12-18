"""Derive exact in-memory pins for compatible Desktop upgrades, without running upstream JS."""
import copy
import hashlib
import re

MAIN = 'lib/main.js'
PRELOAD = 'lib/preload-app.cjs'
WORKSPACE = 'dsh/node_modules/@deepseek-ai/dsh-client-ui-workspace/lib/client.js'
PROBES = {
    MAIN: ('function createWindow(', 'createWindow(appPreload',
           'session.defaultSession.webRequest.onBeforeSendHeaders(', 'const assertMainApplication ='),
    PRELOAD: ('function createProductApi(', 'exposeInMainWorld("dshDesktop"'),
    WORKSPACE: ('async restoreSelection(workspaces,sessions)', 'replaceMain(target,signal,panel,beforeOpen)',
                '}async initializeDefaultWorkspace'),
}

# Reviewed rc.4 source regions. Changes to app metadata elsewhere are routine.
# Re-review changed regions before updating these constants, never learn them from an update.
REGIONS = {
    MAIN: {
        'ipc': '75b9726018f175c3de7de19ccc4ff62b687feeb38d9f23b9d1fa2dec02eaa146',
        'file-actions': '4bebb3da26f198f17103b47de792f5f285f6aa66e563b7686818b7080b70b326',
        'directory-picker': '6e4a2773619bca2e622666419c88b3e723a213acf90a2b49f14e5de7b75f9286',
        'browser-guests': 'cc03ec412296dfbc03b4e3d541506406f46feb157dd3a978f4b4f351e07085ba',
        'keyboard': '0e6276ba85d63c18e2c22e584d8110dd488087dc63ff66b0c32236cf5053207f',
        'main': '2da50ccbee66d66cbe38324ec39114c17bf1e024301a9debd8cf827ff8ee44fe',
    },
    PRELOAD: {
        'ipc': '422101ddcf525644e9976e2ee214dc08aeaa3eee3d1d81e280fdd7cb3ed87fe2',
        'preload-app': '72f533f2b16abf9f86ff825275a078fcb2d129c87baa79418c9d0bd2aa6c2c20',
    },
}
WORKSPACE_SERVICE = '08a2b1daa021b79982c4722c220754e3f576eb06d2d3323179ddcc63651f96ca'


def version_key(version: str) -> tuple[int, bool, int]:
    """Order stable and release-candidate versions on the reviewed 0.3 line."""
    match = re.fullmatch(r'0\.3\.(0|[1-9][0-9]*)(?:-rc\.(0|[1-9][0-9]*))?', version if isinstance(version, str) else '')
    if not match:
        raise ValueError(f'Unsupported Desktop version: {version!r}')
    patch, rc = match.groups()
    return int(patch), rc is None, int(rc or 0)


def _unique(path, text, marker):
    count = text.count(marker)
    if count != 1:
        raise ValueError(f'{path}: expected one match, found {count} for {marker[:100]!r}')
    return text.index(marker)


def _check_regions(path, text):
    for probe in PROBES[path]:
        _unique(path, text, probe)
    if path == WORKSPACE:
        start = _unique(path, text, 'var UiWorkspaceService=class ')
        end = _unique(path, text, '};function sessionCreateErrorOf(')
        if hashlib.sha256(text[start:end].encode()).hexdigest() != WORKSPACE_SERVICE:
            raise ValueError(f'{path}: UiWorkspaceService changed')
    for name, fingerprint in REGIONS.get(path, {}).items():
        start = _unique(path, text, f'//#region lib/types/{name}.js\n')
        end = text.find('\n//#endregion', start)
        if end < 0 or hashlib.sha256(text[start:end].encode()).hexdigest() != fingerprint:
            raise ValueError(f'{path}: lib/types/{name}.js changed')


def derive_spec(meta: dict, originals: dict[str, bytes], baseline: dict) -> dict:
    """Caller validates archive integrity and handles the pinned rc.4 archive separately."""
    expected = {
        'name': '@deepseek-ai/dsh-desktop', 'dshDesktopAppId': 'com.deepseek.dsh',
        'type': 'module', 'main': MAIN, 'dshDesktopUpdateChannel': 'stable',
    }
    for key, value in expected.items():
        if meta.get(key) != value:
            raise ValueError(f'Unexpected Desktop metadata: {key}')
    commit = meta.get('dshBuildCommit')
    if meta.get('dshBuildDirty') is not False or not isinstance(commit, str) or not re.fullmatch('[0-9a-f]{40}', commit):
        raise ValueError('Expected a clean Desktop build with a commit ID')
    version = meta.get('version')
    if version_key(version) <= version_key(baseline['desktopVersion']):
        raise ValueError(f'Automatic adaptation requires a newer Desktop release: {version}')
    spec = copy.deepcopy(baseline)
    spec['desktopVersion'] = version
    if [c['path'] for c in spec['changes']] != list(PROBES):
        raise ValueError('Unexpected adapter target list')
    for change in spec['changes']:
        path = change['path']
        if path not in originals:
            raise ValueError(f'Missing Desktop file: {path}')
        data = originals[path]
        text = data.decode('utf8')
        if 'dsh-desktop:conversation-open' in text or './conversation-windows.mjs' in text:
            raise ValueError(f'{path}: existing conversation adapter')
        for edit in change['edits']:
            _unique(path, text, edit['old'])
            if edit['new'] in text:
                raise ValueError(f'{path}: already contains adapter edit')
        _check_regions(path, text)
        for edit in change['edits']:
            text = text.replace(edit['old'], edit['new'], 1)
        source_hash = hashlib.sha256(data).hexdigest()
        result_hash = hashlib.sha256(text.encode()).hexdigest()
        if source_hash == change['sha256'] and result_hash != change['resultSha256']:
            raise ValueError(f'{path}: reviewed patch result mismatch')
        change.update(sha256=source_hash, resultSha256=result_hash)
    return spec

// Local only. Exercise the code that actually went into the reviewed Desktop archive.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { openSync, readSync, closeSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { runInNewContext } from 'node:vm';

const root = new URL('../', import.meta.url);
const spec = JSON.parse(readFileSync(new URL('adapter/changes.json', root), 'utf8'));
const directory = process.env.DSH_ADAPTER_TEST_DIR ?? fileURLToPath(new URL('build/', root));
const sha256 = value => createHash('sha256').update(value).digest('hex');
function readMain() {
  const fd = openSync(join(directory, 'app.conversation-window.asar'), 'r');
  function read(position, length) {
    const buffer = Buffer.alloc(length);
    assert.equal(readSync(fd, buffer, 0, length, position), length);
    return buffer;
  }
  try {
    const prefix = read(0, 16);
    const header = JSON.parse(read(16, prefix.readUInt32LE(12)));
    const entry = header.files.lib.files['main.js'];
    const bytes = read(8 + prefix.readUInt32LE(4) + Number(entry.offset), entry.size);
    const expected = process.env.DSH_ADAPTER_MAIN_SHA256 ??
      spec.changes.find(change => change.path === 'lib/main.js').resultSha256;
    assert.equal(sha256(bytes), expected);
    return bytes.toString('utf8');
  } finally {
    closeSync(fd);
  }
}
const main = readMain();

test('only managed windows connecting to the exact Host receive its cookie', () => {
  const start = main.indexOf('session.defaultSession.webRequest.onBeforeSendHeaders({ urls: ["ws://127.0.0.1/*"');
  const end = main.indexOf('const assertMainApplication =', start);
  assert.ok(start >= 0 && end > start);
  let filter;
  const handler = main.slice(start, end);
  // Never evaluate an unreviewed fragment, even when the full app bundle changes.
  assert.equal(sha256(handler), '2ad4988f2e44365cb2c78470cb4bf440b7602ac2a760816d7b7cb52a1e3e96ea');
  runInNewContext(handler, {
    URL,
    session: { defaultSession: { webRequest: { onBeforeSendHeaders(_, handler) { filter = handler; } } } },
    hostUrl: 'http://127.0.0.1:4321', hostCookie: 'test-only',
    mainWindow: { webContents: { id: 1 } }, conversationWindows: { ownsId: id => id === 2 },
  });
  function request(webContentsId, url = 'ws://127.0.0.1:4321/ws', origin = 'dsh-app://app') {
    let result;
    filter({ webContentsId, url, requestHeaders: { Origin: origin } }, response => { result = response; });
    return result;
  }
  for (const id of [1, 2]) {
    assert.equal(request(id).requestHeaders.cookie, 'test-only');
    assert.equal(request(id, undefined, 'https://example.org').cancel, true);
    assert.equal(request(id, 'ws://127.0.0.1:4322/ws').requestHeaders, undefined);
    assert.equal(request(id, 'wss://127.0.0.1:4321/ws').requestHeaders, undefined);
  }
  assert.equal(request(3).requestHeaders, undefined);
  assert.equal(request(undefined).requestHeaders, undefined);
});

test('file actions use the invoking window, platform UI and update writes stay primary-only', () => {
  const start = main.indexOf('const assertMainApplication =');
  const end = main.indexOf('installFileActions(', start);
  assert.ok(start >= 0 && end > start);
  const makeWindow = () => ({ webContents: { mainFrame: { url: 'dsh-app://app/' } } });
  const event = w => ({ sender: w.webContents, senderFrame: w.webContents.mainFrame });
  const mainWindow = makeWindow();
  const guard = main.slice(start, end);
  assert.equal(sha256(guard), 'c21e5ff20c5e32c58f78bc4d2f847f722cf0d0ca4f2460d5aae32d342edcb721');
  const check = runInNewContext(guard + '\nassertMainApplication', { mainWindow });
  assert.equal(check(event(mainWindow)), mainWindow);
  assert.throws(() => check(event(makeWindow())), /Rejected Platform command/);
  assert.ok(main.includes('installFileActions(assertProductSender, () => hostUrl);'));
  for (const name of ['PLATFORM_IPC.open', 'PLATFORM_IPC.bounds', 'PLATFORM_IPC.close',
                      'DESKTOP_IPC.updatesChannelSet', 'DESKTOP_IPC.updatesChannelUnlock', 'DESKTOP_IPC.updatesOpen']) {
    const index = main.indexOf('ipcMain.handle(' + name + ',');
    assert.ok(index >= 0);
    assert.match(main.slice(index, main.indexOf('\n\t});', index)), /assertMainApplication\(event\)/, name);
  }
});

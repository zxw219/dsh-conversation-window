import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const directory = process.env.DSH_ADAPTER_TEST_DIR ?? fileURLToPath(new URL('../build/', import.meta.url));
const source = readFileSync(join(directory, 'workspace-client.js'), 'utf8');
const spec = JSON.parse(readFileSync(new URL('../adapter/changes.json', import.meta.url), 'utf8'));
const expected = process.env.DSH_ADAPTER_CLIENT_SHA256 ??
  spec.changes.find(change => change.path.endsWith('/dsh-client-ui-workspace/lib/client.js')).resultSha256;
assert.equal(createHash('sha256').update(source).digest('hex'), expected);
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const routeMatch = source.match(/async restoreSelection\(workspaces,sessions\)\{([\s\S]*?)\}async initializeDefaultWorkspace/);
assert.ok(routeMatch, 'built workspace client must expose the restoreSelection route');
// This function is executed below. Only accept the reviewed implementation.
assert.equal(createHash('sha256').update(routeMatch[1]).digest('hex'),
             '1b8e7b21fb51ede2b9fd6cb11601e5a38f1dc0308e76f95ecc87dcb80d1b65db');
const restore = new AsyncFunction('workspaces', 'sessions', 'location', 'creationFailureMessage', routeMatch[1]);

test('explicit B takes precedence over saved A; no blank session creation', async () => {
  const calls = [];
  const service = {
    lifetime: new AbortController(),
    replaceMain(...args) { calls.push(args); },
    selection: {getSnapshot() { throw Error('must not read saved A'); }},
    connectWorkspace() { throw Error('must not create a blank session'); }
  };
  await restore.call(service, {}, {}, {search:'?conversation=B'}, String);
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], 'B');
  assert.equal(calls[0][2], 'reveal');
});

test('unknown/unauthorized explicit target uses existing notice and does not fall back', async () => {
  const notices = [];
  const service = {
    lifetime: new AbortController(),
    replaceMain() { throw Error('sessions.retain: unknown session inaccessible'); },
    notify(notice) { notices.push(notice); },
    selection: {getSnapshot() { throw Error('must not fall back'); }}
  };
  await restore.call(service, {}, {}, {search:'?conversation=inaccessible'}, String);
  assert.equal(notices.length, 1);
  assert.equal(notices[0].kind, 'createFailed');
  assert.match(notices[0].message, /unknown session inaccessible/);
});

test('deep-link startup selection is not persisted into primary window selection', () => {
  assert.match(source, /has\(`conversation`\)\?\{\}:\{persist:\{name:`dsh\.sessions\.current`\}\}/);
});

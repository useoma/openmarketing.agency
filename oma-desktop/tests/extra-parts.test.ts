import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { afterEach, beforeEach, test } from 'node:test';
import { browserPart, limitsPart, sandboxState } from '../helper/extra-parts';
import type { StartRequest } from '../src/shared/protocol';
import { homeEnv } from '../src/shared/system-env';

let root: string, request: StartRequest, desktop: Record<string, string>;
const put = (path: string, text = '') => { mkdirSync(dirname(join(root, path)), { recursive: true }); writeFileSync(join(root, path), text); };
beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), 'oma-parts-'));
  request = { dir: join(root, 'OMA'), agentDir: join(root, 'agent'), browserDir: join(root, 'browser'), node: '/payload/bin/node', ports: { camofox: 40_001 } } as StartRequest;
  desktop = { OMA_DESKTOP: '1', OMA_DESKTOP_DIR: request.dir, OMA_DESKTOP_RUN: 'a-mark', OMA_DESKTOP_CAMOFOX: join(root, 'server'), CAMOUFOX_EXECUTABLE_PATH: join(root, 'camoufox') };
  put('agent/manifest.json', JSON.stringify({ runtime: { repoDir: 'oma-agent', commands: { hermes: 'bin/hermes' } } }));
});
afterEach(() => rmSync(root, { recursive: true, force: true }));

test('an app that was built without the browser or the limits says so, and starts neither', () => {
  assert.match(JSON.stringify(limitsPart(request, desktop, false)), /no limits: this app was built without/);
  rmSync(join(root, 'agent'), { recursive: true });
  assert.match(JSON.stringify(limitsPart(request, desktop, false)), /no limits/);
  assert.match(JSON.stringify(limitsPart(request, desktop, true)), /not built for Windows yet/);
  const without = (change: Partial<StartRequest>, settings = desktop) => assert.match(JSON.stringify(browserPart({ ...request, ...change }, settings, '/run')), /no browser: this app was built without/);
  without({});
  put('browser/bin/start.mjs'); put('server/package.json');
  without({}); // the browser itself is not there
  put('camoufox');
  without({ browserDir: undefined });
  without({}, { OMA_DESKTOP: '1' });
});

test('the browser gets the address that the agents get, the way to the broker, the mark, and a home in OMA\'s folder', () => {
  for (const path of ['browser/bin/start.mjs', 'server/package.json', 'camoufox']) put(path);
  const part = browserPart(request, desktop, '/short/run');
  assert.ok('argv' in part);
  assert.deepEqual(part.argv, ['/payload/bin/node', join(root, 'browser', 'bin', 'start.mjs')]);
  assert.deepEqual(part.env, { ...desktop, LANG: 'C', ...homeEnv(join(request.dir, '.oma', 'camofox')), OMA_BROKER_DIR: '/short/run', CAMOFOX_URL: 'http://127.0.0.1:40001' });
});

test('the limits run in the agent, with its folder', () => {
  put('agent/oma-agent/hermes_cli/oma_desktop/__main__.py');
  const part = limitsPart(request, desktop, false), home = join(request.dir, '.oma', 'agent');
  assert.ok('argv' in part);
  assert.deepEqual(part.argv, [join(root, 'agent', 'bin', 'hermes'), '--run-module', 'hermes_cli.oma_desktop']);
  assert.deepEqual(part.env, { ...desktop, LANG: 'C', ...homeEnv(home), HERMES_HOME: home });
});

test('without the sandbox runtime the Console hears that agents can\'t run commands', () => {
  assert.deepEqual(sandboxState({ OMA_DESKTOP: '1', OMA_DESKTOP_SRT: '/payload/sandbox' }), { enabled: true });
  assert.deepEqual(sandboxState({ OMA_DESKTOP: '1', OMA_DESKTOP_SHELL: 'C:\\payload\\powershell\\pwsh.exe' }), { enabled: true });
  const { available, reason } = sandboxState({ OMA_DESKTOP: '1' }) as { available?: boolean; reason?: string };
  assert.equal(available, false);
  assert.match(reason!, /no sandbox/);
});

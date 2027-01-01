import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, delimiter, dirname, join } from 'node:path';
import { afterEach, beforeEach, test } from 'node:test';
import { inAgentCopy, installCopies, openPayload, payloadSettings } from '../src/main/payload';
import { layout } from '../src/shared/layout';
import { forgetOldCopies } from '../src/shared/old-copies';
import { systemPath } from '../src/shared/system-env';

let dir: string, root: string;
const put = (path: string, text: string) => { mkdirSync(dirname(join(root, path)), { recursive: true }); writeFileSync(join(root, path), text); };
beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), 'oma-payload-'));
  root = join(dir, 'payload');
  put('payload.json', JSON.stringify({ agent: 'agent', console: 'console', node: 'bin/node', path: 'bin', ca: 'ca/all.pem', sandboxRuntime: 'sandbox', shell: 'powershell/pwsh.exe',
    sessionFiles: 'session', tools: ['git', 'ffprobe'], browser: 'browser', camofox: 'browser/server' }));
  put('agent/manifest.json', '{}');
  put('agent/oma-source-revision', 'one');
  put('console/.next/BUILD_ID', 'one');
});
afterEach(() => rmSync(dir, { recursive: true, force: true }));

test('each version gets a copy of its own, and an old one goes once the new one runs and nothing uses it', async () => {
  const at = layout(join(dir, 'OMA')), first = await installCopies(openPayload(root), at, new AbortController().signal);
  writeFileSync(join(first.agentDir, 'made-while-running'), '');
  assert.deepEqual(await installCopies(openPayload(root), at, new AbortController().signal), first);
  assert.ok(existsSync(join(first.agentDir, 'made-while-running')) && !existsSync(join(root, 'agent', 'made-while-running')));
  put('agent/oma-source-revision', 'two');
  mkdirSync(join(at.agentReleases, 'not-a-version'));
  mkdirSync(`${first.agentDir}.new`);
  const second = await installCopies(openPayload(root), at, new AbortController().signal);
  assert.equal(readFileSync(join(second.agentDir, 'oma-source-revision'), 'utf8'), 'two');
  assert.ok(existsSync(first.agentDir));
  const old = basename(first.agentDir), other = '0123456789abcdef', asked: string[][] = [], notes: string[] = [];
  mkdirSync(join(at.agentReleases, other));
  const forget = (used: () => Record<string, string>) => forgetOldCopies(second, async versions => { asked.push(versions.sort()); return used(); }, text => notes.push(text));
  // Without an answer nothing of the agent goes. The Console's copies and half copies need no question.
  await assert.rejects(forget(() => { throw new Error('no answer'); }), /no answer/);
  assert.deepEqual(readdirSync(at.agentReleases).sort(), [basename(second.agentDir), old, other, 'not-a-version'].sort());
  assert.deepEqual(readdirSync(at.consoleReleases), [basename(second.consoleDir)]);
  await forget(() => ({ [old]: 'skills/x/pyvenv.cfg' }));
  assert.deepEqual(readdirSync(at.agentReleases).sort(), [basename(second.agentDir), old, 'not-a-version'].sort());
  assert.ok(existsSync(join(first.agentDir, 'made-while-running')));
  assert.deepEqual(notes, [`Kept the agent's version ${old}, which is still used by skills/x/pyvenv.cfg.`]);
  await forget(() => ({}));
  assert.deepEqual(readdirSync(at.agentReleases).sort(), [basename(second.agentDir), 'not-a-version'].sort());
  await forget(() => ({}));
  assert.deepEqual(asked, [[old, other].sort(), [old, other].sort(), [old]], 'with nothing old there is no question');
});

test('the settings come from the payload and from its first-start step', async () => {
  const seen: number[] = [], read = () => payloadSettings(openPayload(root), dir, new AbortController().signal, done => seen.push(done));
  const settings = { OMA_DESKTOP_CA_FILE: join(root, 'ca/all.pem'), OMA_DESKTOP_SESSION_FILES: join(root, 'session'), OMA_DESKTOP_TOOLS: [join(root, 'git'), join(root, 'ffprobe')].join(delimiter),
    OMA_DESKTOP_CAMOFOX: join(root, 'browser/server') };
  assert.deepEqual(await read(), { ...settings, PATH: [join(root, 'bin'), ...systemPath()].join(delimiter) });
  put('start/first-start.mjs', 'export const prepare = async ({ payload, data, onProgress }) => { onProgress({ step: "browser", done: 0.5 }); return { env: { PATH: payload, OMA_DESKTOP_TOOLS: data } }; };');
  assert.deepEqual(await read(), { ...settings, PATH: root, OMA_DESKTOP_TOOLS: dir });
  assert.deepEqual(seen, [0.5]);
  assert.equal(openPayload(root).shell, join(root, 'powershell/pwsh.exe'));
  assert.throws(() => openPayload(dir), /no payload/);
});

test('on Windows the agent finds what its sessions need in its own copy', async () => {
  put('payload.json', JSON.stringify({ agent: 'agent', console: 'console', node: 'agent/tools/node/node.exe', path: ['agent/tools/node', 'agent/tools/git/cmd', 'bin'],
    ca: 'agent/desktop/ca/cacert.pem', shell: 'agent/desktop/powershell/pwsh.exe', sessionFiles: 'agent/desktop/session' }));
  for (const file of ['tools/node/node.exe', 'desktop/ca/cacert.pem', 'desktop/powershell/pwsh.exe', 'desktop/session/lib/oma_client.py']) put(`agent/${file}`, file);
  const at = layout(join(dir, 'OMA')), payload = openPayload(root), copied = inAgentCopy(payload, at);
  const { agentDir } = await installCopies(payload, at, new AbortController().signal);
  assert.equal(readFileSync(copied.shell!, 'utf8'), 'desktop/powershell/pwsh.exe');
  assert.equal(readFileSync(copied.ca!, 'utf8'), 'desktop/ca/cacert.pem');
  assert.equal(readFileSync(copied.node, 'utf8'), 'tools/node/node.exe');
  assert.deepEqual(readdirSync(copied.sessionFiles!), ['lib']);
  assert.equal(copied.path, [join(agentDir, 'tools/node'), join(agentDir, 'tools/git/cmd'), join(root, 'bin')].join(delimiter));
  assert.deepEqual([copied.agent, copied.console, copied.tools], [payload.agent, payload.console, undefined]);
});

test('a payload for development without Node is refused at once', () => {
  const out = join(dir, 'staged'), stage = () => spawnSync(process.execPath, [join(import.meta.dirname, '..', 'scripts', 'stage.mjs'), '--out', out, '--agent', join(dir, 'bundle')], { encoding: 'utf8' });
  mkdirSync(join(dir, 'bundle', 'tools', 'python-3'), { recursive: true });
  const { status, stderr } = stage();
  assert.notEqual(status, 0);
  assert.match(stderr, /no Node/);
  assert.equal(existsSync(join(out, 'payload.json')), false);
  mkdirSync(join(dir, 'bundle', 'tools', 'node-26.1.0', 'bin'), { recursive: true });
  assert.equal(stage().status, 0);
  assert.equal(JSON.parse(readFileSync(join(out, 'payload.json'), 'utf8')).node, `agent/tools/node-26.1.0/${process.platform === 'win32' ? 'node.exe' : 'bin/node'}`);
});

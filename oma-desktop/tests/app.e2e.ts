/**
 * The real app on this Mac, with the real agent and Console. Needs `npm run build`, `npm run helper` and a payload
 * (`npm run stage`). It uses its own folder, made-up keys and a PATH without developer tools, and starts nothing at login.
 *
 *   npm run test:app            OMA_TEST_SHOTS=<folder> keeps a picture of each step
 *                               OMA_TEST_BROWSERS=<data folder of another start> saves the download of the browsers
 */
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { once } from 'node:events';
import { constants, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, relative } from 'node:path';
import { after, test } from 'node:test';
import { setTimeout as wait } from 'node:timers/promises';
import { pathToFileURL } from 'node:url';
import { _electron, type ElectronApplication, type Page } from 'playwright-core';
import { openPayload, versionOf } from '../src/main/payload';
import { ownProcesses, thisComputer, type Running } from '../src/platform/processes';
import { readJson } from '../src/shared/files';
import { layout } from '../src/shared/layout';

const root = join(import.meta.dirname, '..'), program = join(root, 'node_modules', 'electron', 'dist', 'Electron.app', 'Contents', 'MacOS', 'Electron');
// A short path: a socket's path has to fit in 103 characters.
const dir = realpathSync(mkdtempSync('/private/tmp/oma-app-')), at = layout(dir);
const modelKey = 'sk-ant-api03-made-up-for-a-test', composioKey = 'ak_made_up_for_a_test', shots = process.env.OMA_TEST_SHOTS;
const payload = openPayload(process.env.OMA_DESKTOP_PAYLOAD ?? join(root, 'resources')), browsers = process.env.OMA_TEST_BROWSERS;
/** The same payload, but its first-start step also names folders that only the agent and the sandbox may choose. */
function withOtherFolders() {
  const to = join(dir, 'payload'), { root: _, helper, ...listed } = payload, step = join(payload.root, 'start', 'first-start.mjs'), elsewhere = join(dir, 'elsewhere');
  mkdirSync(join(to, 'start'), { recursive: true });
  symlinkSync(dirname(helper), join(to, 'helper'));
  writeFileSync(join(to, 'payload.json'), JSON.stringify(listed, (_, value) => typeof value === 'string' ? relative(to, value) : value));
  writeFileSync(join(to, 'start', 'first-start.mjs'), `${existsSync(step) ? `import { prepare as real } from ${JSON.stringify(pathToFileURL(step).href)};` : 'const real = () => ({});'}
    export const prepare = async options => ({ env: { ...(await real({ ...options, payload: ${JSON.stringify(payload.root)} })).env,
      ...${JSON.stringify({ HOME: elsewhere, HERMES_HOME: elsewhere, XDG_CACHE_HOME: elsewhere, HERMES_MANAGED_DIR: elsewhere })} } });`);
  return to;
}
const env = { HOME: process.env.HOME!, USER: process.env.USER!, TMPDIR: tmpdir(), PATH: '/usr/bin:/bin:/usr/sbin:/sbin', LANG: 'en_US.UTF-8',
  OMA_DESKTOP_PAYLOAD: withOtherFolders() };
const hasBrowser = Boolean(payload.browser), hasLimits = existsSync(join(payload.agent, 'oma-agent', 'hermes_cli', 'oma_desktop', '__main__.py'));
for (const folder of browsers ? ['chromium', join('camofox', 'browser')] : []) {
  cpSync(join(browsers!, '.oma', folder), join(at.oma, folder), { recursive: true, verbatimSymlinks: true, mode: constants.COPYFILE_FICLONE });
}
// No question from this Mac's Keychain during a test.
const args = [root, `--oma-data-dir=${dir}`, '--use-mock-keychain', '--password-store=basic'];

let app: ElectronApplication | undefined, page: Page;
const running = async () => ownProcesses(await thisComputer.list(), { dir });
/** The helper and what it started itself: one process for each part. */
async function parts() {
  const all = await thisComputer.list(), own = all.find(({ pid }) => pid === app!.process().pid)!;
  const [helper, ...more] = all.filter(({ parent, command }) => parent === own.pid && /\/oma-helper( |$)/.test(command));
  assert.ok(helper && !more.length, 'the helper is one process');
  return { own, helper, parts: all.filter(({ parent }) => parent === helper.pid) };
}
const same = (a: Running) => (b: Running) => a.pid === b.pid && a.started === b.started;
const logs = () => existsSync(join(at.logs, 'oma-app.log')) ? readFileSync(join(at.logs, 'oma-app.log'), 'utf8') : '';
const shot = async (name: string) => { if (shots) await page.screenshot({ path: join(shots, `shell-${name}.png`) }); };
const text = () => page.locator('body').innerText();
async function until(what: string, done: () => boolean | Promise<boolean>, ms = 60_000) {
  for (const end = Date.now() + ms; !await done();) {
    if (Date.now() > end) assert.fail(`${what} did not happen.\n${logs()}`);
    await wait(250);
  }
}
async function open(more = {}) {
  app = await _electron.launch({ executablePath: program, args, env: { ...env, ...more }, timeout: 60_000 });
  page = await app.firstWindow();
}
const inConsole = () => page.waitForURL(/^http:\/\/127\.0\.0\.1:\d+\//, { timeout: 280_000 });
async function website() {
  await inConsole();
  await until('The first question', async () => /website/i.test(await text()));
}
/** What the app sent to the person's browser, from the links test on. */
const opened = () => app!.evaluate(() => (globalThis as { opened?: string[] }).opened ?? []);
/** Quit as a person does it. The app ends by itself, and with it every part. */
async function quit() {
  const ended = once(app!.process(), 'exit');
  await app!.evaluate(({ app }) => { setTimeout(() => app.quit(), 50); });
  const [code] = await ended;
  app = undefined;
  assert.equal(code, 0);
  assert.deepEqual((await running()).map(({ command }) => command.slice(0, 80)), []);
}

after(async () => {
  await app?.close().catch(() => {});
  rmSync(dir, { recursive: true, force: true });
});

test('a broken app says that it could not start, also when its log can\'t be moved away', { timeout: 60_000 }, async () => {
  const log = join(at.logs, 'oma-app.log');
  mkdirSync(join(`${log}.1`, 'in the way'), { recursive: true, mode: 0o700 });
  writeFileSync(log, ' '.repeat(5_000_001));
  try {
    await open({ OMA_DESKTOP_PAYLOAD: join(dir, 'nothing') });
    await until('The error page', async () => /OMA couldn’t start/.test(await text()), 20_000);
    assert.match(logs(), /oma-app\.log\.1/);
    assert.match(logs(), /There is no payload/);
    await quit();
  } finally { for (const path of [log, `${log}.1`]) rmSync(path, { recursive: true, force: true }); }
});

test('a build that can\'t read the keys it brings says in plain words that it could not start', { timeout: 60_000 }, async () => {
  await open({ OMA_DESKTOP_DEV_SETTINGS: join(dir, 'no-keys-here.json') });
  await until('The error page', async () => /OMA couldn’t start/.test(await text()), 20_000);
  await shot('1-error');
  assert.doesNotMatch(await text(), /hermes|docker|terminal|key/i);
  assert.equal((await running()).length, 0);
  await quit();
  rmSync(at.file('owner')); // Only a build that brings keys has an installation of its own, so the next ones must not make it.
});

test('it tries again when asked', { timeout: 60_000 }, async () => {
  const later = join(dir, 'later');
  await open({ OMA_DESKTOP_PAYLOAD: later });
  await until('The error page', async () => /OMA couldn’t start/.test(await text()), 20_000);
  symlinkSync(env.OMA_DESKTOP_PAYLOAD, later);
  await page.getByRole('button', { name: 'Try again' }).click();
  await until('The starting page', async () => /OMA is starting/.test(await text()), 10_000);
  assert.match(await text(), /first start takes/);
  await shot('2-starting');
});

test('it asks the person for their own model and keys first', { timeout: 300_000 }, async () => {
  await inConsole();
  await page.waitForURL(/\/agent-setup$/, { timeout: 30_000 });
  const provider = page.getByLabel('Provider', { exact: true });
  await until('The list of providers', async () => await provider.locator('option').count() > 2);
  await shot('3-keys');
  assert.doesNotMatch(await text(), /hermes|docker|terminal|sign out|camofox|MCP|agent host/i);
  assert.equal(existsSync(at.file('owner')), false, 'without keys of its own, the app asks nothing of this Mac\'s Keychain');
  await provider.selectOption('anthropic');
  const model = page.getByLabel('Model ID', { exact: true });
  if (await model.evaluate(field => field.tagName) === 'SELECT') await model.selectOption('claude-opus-5-6');
  else await model.fill('claude-opus-5-6');
  await page.getByLabel('API key or Claude token').fill(modelKey);
  await page.getByLabel('Composio API key').fill(composioKey);
  await shot('4-keys-filled');
  await page.getByRole('button', { name: 'Sync and continue' }).click();
  await until('The next step', async () => {
    assert.deepEqual(await page.locator('.ds-problem').allInnerTexts(), []);
    return /\/onboarding$/.test(page.url());
  });
});

test('the window is signed in and asks for the website', { timeout: 300_000 }, async () => {
  await website();
  await page.waitForLoadState('networkidle').catch(() => {});
  await shot('5-website');
  assert.doesNotMatch(page.url(), /login|register|agent-setup/);
  assert.doesNotMatch(await text(), /hermes|docker|terminal/i);
  assert.deepEqual(Object.keys(readJson(at.file('power'), {})), ['onBattery', 'batteryPercent', 'asleep', 'resumedAt', 'online']);
  assert.equal(await app!.evaluate(({ app }) => app.getLoginItemSettings().openAtLogin), false);
  // Settings -> Privacy has an answer, and it is no. Only "no" is saved here: with "yes" this test would send usage data.
  const privacy = (more: { method?: string; body?: string } = {}) => page.evaluate(async init => {
    const answer = await fetch('/api/settings/analytics', { ...init, headers: { 'Content-Type': 'application/json' } });
    return [answer.status, await answer.json()] as [number, { enabled?: boolean; installId?: string; environment?: string }];
  }, more);
  const [asked, choice] = await privacy();
  assert.deepEqual([asked, choice.enabled, choice.environment], [200, false, 'development'], 'and it would count as a start from the source');
  assert.deepEqual(await privacy({ method: 'POST', body: '{"enabled":false}' }), [200, choice]);
  assert.deepEqual(readJson(join(at.oma, 'analytics.json'), {}), choice);
  for (const file of ['oma-app.log', 'oma-console.log', 'oma-gateway.log', 'oma-workspace.log', 'oma-broker.log', 'oma-kanban.log']) {
    const written = readFileSync(join(at.logs, file), 'utf8');
    assert.ok(!written.includes(modelKey) && !written.includes(composioKey), `a key is in ${file}`);
  }
});

/** What a process has in its environment. Only names and harmless values get into a message. */
const settingsOf = ({ command }: Running) => Object.fromEntries([...command.matchAll(/ ((?:OMA|CAMO|HERMES|HOME|XDG)[A-Z_]*)=(\S*)/g)].map(([, name, value]) => [name, value]));

test('the agents get what the sandbox needs, and the browser and the limits run when the app has them', { timeout: 60_000 }, async () => {
  const all = await running(), unknown = (await parts()).parts.filter(part => !all.some(same(part)));
  assert.deepEqual(unknown.map(({ command }) => command.slice(0, 60)), [], 'after a crash, these would run on');
  const gateway = all.find(({ command }) => / gateway run /.test(command));
  assert.ok(gateway, 'the gateway runs');
  const settings = settingsOf(gateway), names = ['OMA_INSTALL_ID', 'OMA_BROKER_DIR', 'OMA_BROKER_GATE_PORT', 'OMA_BROKER_PROXY_PORT', 'OMA_DESKTOP_DIR', 'OMA_DESKTOP_STATE_DIR', 'OMA_DESKTOP_NODE', 'OMA_DESKTOP_RUN',
    ...(payload.sandboxRuntime ? ['OMA_DESKTOP_SRT', 'OMA_DESKTOP_CA_FILE', 'OMA_DESKTOP_SESSION_FILES', 'OMA_DESKTOP_TOOLS'] : [])];
  assert.deepEqual(names.filter(name => !settings[name]), []);
  assert.deepEqual([settings.OMA_DESKTOP, settings.OMA_SANDBOX_BACKEND], ['1', 'desktop']);
  assert.match(readFileSync(join(settings.HERMES_MANAGED_DIR, 'config.yaml'), 'utf8'), /backend: oma_session/);
  // The payload of this test names other folders, but the agent's and the sandbox's own ones count.
  for (const [name, words] of Object.entries({ broker: /hermes_cli\.oma_broker/, gateway: / gateway run /, kanban: / serve --host /, workspace: /oma_workspace/ })) {
    const part = all.find(({ command }) => words.test(command.split(' OMA_')[0]));
    assert.ok(part, `${name} runs`);
    const { HOME, HERMES_HOME, XDG_CACHE_HOME, HERMES_MANAGED_DIR } = settingsOf(part);
    assert.deepEqual([HOME, HERMES_HOME, XDG_CACHE_HOME, HERMES_MANAGED_DIR], [at.agentHome, at.agentHome, join(at.agentHome, '.cache'), join(at.sandbox, 'managed')], name);
  }

  const camofox = `http://127.0.0.1:${readJson<{ camofox?: number }>(at.file('ports'), {}).camofox}`;
  const agents = existsSync(join(at.agentHome, '.env')) ? readFileSync(join(at.agentHome, '.env'), 'utf8') : '';
  assert.equal(await fetch(`${camofox}/health`).then(answer => answer.ok, () => false), hasBrowser);
  assert.deepEqual([agents.includes(`CAMOFOX_URL='${camofox}'`), /CAMOFOX_API_KEY='[0-9a-f]{64}'/.test(agents)], [hasBrowser, hasBrowser], logs());
  assert.equal(/The agents have no browser: this app was built without one/.test(logs()), !hasBrowser);
  const [limits, ...more] = all.filter(({ command }) => /hermes_cli\.oma_desktop'/.test(command.split(' OMA_')[0]));
  assert.equal(Boolean(limits), hasLimits);
  assert.equal(more.length, 0);
  assert.equal(/no limits: this app was built without them/.test(logs()), !hasLimits);
});

test('the agents\' browser opens a page, with its home in OMA\'s folder', { timeout: 90_000, skip: !hasBrowser }, async () => {
  const { camofox } = readJson<{ camofox?: number }>(at.file('ports'), {}), key = readFileSync(join(at.oma, 'camofox.key'), 'utf8').trim(), userId = 'oma-e2e__publisher';
  const ask = async (path: string, body: object) => {
    const answer = await fetch(`http://127.0.0.1:${camofox}${path}`, { method: 'POST', headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ userId, ...body }) });
    assert.equal(answer.status, 200, path);
    return await answer.json() as { tabId?: string; result?: unknown };
  };
  const { tabId } = await ask('/tabs', { sessionKey: 'work' });
  assert.equal((await ask(`/tabs/${tabId}/evaluate`, { expression: '6 * 7' })).result, 42);
  const all = await running(), homes = (program: string) => [...new Set(all.filter(({ command }) => command.startsWith(program)).map(part => settingsOf(part).HOME))];
  assert.deepEqual(homes(`${payload.node} ${join(payload.browser!, 'bin', 'start.mjs')}`), [at.camofox]);
  const [home, ...more] = homes(join(at.camofox, 'browser') + '/');
  assert.ok(home?.startsWith(`${at.camofox}/`) && !more.length, `${home} ${more}`);
});

test('the page has no way into the app, and other sites open in the browser', { timeout: 60_000 }, async () => {
  assert.deepEqual(await page.evaluate(() => [typeof (globalThis as { oma?: unknown }).oma, typeof (globalThis as { require?: unknown }).require]), ['undefined', 'undefined']);
  await app!.evaluate(({ shell }) => { shell.openExternal = async url => { (globalThis as { opened?: string[] }).opened = [...(globalThis as { opened?: string[] }).opened ?? [], url]; }; });
  const here = page.url();
  await page.evaluate(() => { window.open('https://example.com/new'); });
  await page.evaluate(() => { location.href = 'https://example.com/here'; });
  // As the Console opens a sign-in page: an empty tab in the click, and its address a moment later.
  await page.evaluate(() => { const tab = window.open('about:blank', '_blank')!; setTimeout(() => { tab.location.href = 'https://example.com/later'; }, 100); });
  await until('Three links in the browser', async () => (await opened()).length === 3, 10_000);
  assert.deepEqual((await opened()).sort(), ['https://example.com/here', 'https://example.com/later', 'https://example.com/new']);
  assert.equal(page.url(), here);
  // An empty tab that is sent to an empty page is still nothing to look at.
  await page.evaluate(() => { const tab = window.open('about:blank', '_blank')!; tab.location.href = 'about:blank'; setTimeout(() => tab.close(), 1_500); });
  await wait(700);
  assert.deepEqual(await app!.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().map(window => window.isVisible()).sort()), [false, true]);
  await until('The empty window went away', async () => await app!.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length) === 1, 5_000);
});

test('a closed window leaves OMA running, and opens again signed in', { timeout: 60_000 }, async () => {
  const before = (await parts()).parts, inDock = () => app!.evaluate(({ app }) => app.dock!.isVisible());
  assert.ok(before.length >= 5);
  // A window of the Console's own closes with the main one, so nothing stays on the screen without the Dock icon.
  const [child] = await Promise.all([app!.waitForEvent('window'), page.evaluate(() => { window.open('/'); })]);
  await child.waitForURL(/^http:/);
  assert.equal(await inDock(), true);
  await app!.evaluate(({ BrowserWindow }) => { BrowserWindow.getAllWindows().sort((a, b) => a.id - b.id)[0].close(); });
  await until('Both windows closed', async () => await app!.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length) === 0, 5_000);
  assert.equal(await inDock(), false);
  const now = (await parts()).parts;
  assert.ok(before.every(part => now.some(same(part))), 'every part runs on');
  const next = app!.waitForEvent('window');
  await app!.evaluate(({ app }) => { app.emit('activate'); });
  page = await next;
  await website();
  await shot('6-again');
});

test('a second copy ends at once', { timeout: 60_000 }, async () => {
  const second = spawn(program, args, { env, stdio: 'ignore' }), [code] = await once(second, 'exit');
  assert.equal(code, 0);
  assert.match(await text(), /website/i);
});

/** Ends processes of the app under test as a crash does, after a second look that each is still the same one. */
async function crash(...victims: Running[]) {
  const now = await thisComputer.list(victims.map(({ pid }) => pid));
  for (const { pid, started, command } of victims) assert.ok(now.some(one => one.pid === pid && one.started === started && one.command === command), command.slice(0, 60));
  for (const { pid } of victims) process.kill(pid, 'SIGKILL');
}

test('a part that crashes comes back by itself', { timeout: 120_000 }, async () => {
  const [workspace, ...more] = (await running()).filter(({ command }) => /oma_workspace/.test(command.split(' OMA_')[0]));
  assert.ok(workspace && !more.length, 'the workspace is one process');
  await crash(workspace);
  await until('The restart', () => /workspace runs again/.test(logs()), 60_000);
  await page.reload();
  await website();
  assert.ok((await running()).every(({ pid }) => pid !== workspace.pid));
});

test('after a crash of the helper the app stops what is left and starts all parts again', { timeout: 120_000 }, async () => {
  const { helper, parts: old } = await parts();
  assert.ok(old.length >= 5);
  const next = app!.waitForEvent('window'), before = await opened();
  await page.evaluate(() => { window.open('/'); });
  const second = await next;
  await second.waitForURL(/^http:/);
  await crash(helper);
  await until('The starting page', async () => /OMA is starting/.test(await text()), 20_000);
  await second.evaluate(() => { location.href = '/home'; });
  await wait(700);
  assert.deepEqual(await opened(), before, 'the Console never opens in the person\'s browser, where nobody is signed in');
  await app!.evaluate(({ BrowserWindow }) => { for (const window of BrowserWindow.getAllWindows()) if (!window.webContents.getURL().startsWith('file:')) window.destroy(); });
  await until('The new start', () => logs().split('OMA is ready.').length === 3, 90_000);
  const now = await thisComputer.list();
  assert.deepEqual(old.filter(part => now.some(same(part))).map(({ command }) => command.slice(0, 60)), []);
  await website();
});

test('after a crash of the app and its helper, the next start stops what is left and keeps every address', { timeout: 120_000 }, async () => {
  const { own, helper, parts: old } = await parts(), ports = readJson(at.file('ports'), {}), origin = new URL(page.url()).origin, ended = once(app!.process(), 'exit');
  await crash(own, helper);
  await ended;
  app = undefined;
  const left = async () => (await thisComputer.list()).filter(process => old.some(part => same(part)(process)));
  assert.equal((await left()).length, old.length, 'every part runs on and holds its port');
  await open();
  await website();
  assert.deepEqual([readJson(at.file('ports'), {}), new URL(page.url()).origin], [ports, origin]);
  assert.deepEqual((await left()).map(({ command }) => command.slice(0, 60)), []);
});

/** The Console's API, with a session. */
const profile = (token: string, change?: object) => fetch(`${new URL(page.url()).origin}/api/v1/users/me`, { method: change ? 'PATCH' : 'GET',
  headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, ...(change && { body: JSON.stringify(change) }) });
const session = () => app!.evaluate(async ({ session }) => (await session.defaultSession.cookies.get({ name: 'oma_access' }))[0].value);
/** The Console's own command for its host, for a connection such as the one from Claude. */
const connections = (action: string, input = {}) => execFileSync(payload.node, [join('.owner-bootstrap', 'scripts', 'owner-bootstrap.js'), action],
  { cwd: join(at.consoleReleases, versionOf(payload)), env: { OMA_DATA_DIR: at.console }, input: JSON.stringify(input), encoding: 'utf8' });

test('the owner changes the email and the password, and OMA starts again with everything kept', { timeout: 120_000 }, async () => {
  const mine = { email: 'someone@example.com', password: 'My-own-made-up-pass-1' };
  assert.equal((await profile(await session(), { email: mine.email })).status, 200);
  assert.equal((await profile(await session(), { password: mine.password })).status, 200);
  await page.reload(); // The new password ended the window's session, so the app makes another one.
  await website();
  assert.match(connections('mcp-key-create', { name: 'Claude' }), /:mcp-key /);
  const before = [await session(), connections('mcp-key-list')];
  await quit();
  await open();
  await website();
  assert.equal(connections('mcp-key-list'), before[1], 'no connection ended');
  const answer = await profile(before[0]);
  assert.deepEqual([answer.status, (await answer.json() as { email?: string }).email], [200, mine.email], 'no session ended');
  const login = await fetch(`${new URL(page.url()).origin}/api/v1/auth/jwt/login`, { method: 'POST', body: new URLSearchParams({ username: mine.email, password: mine.password }) });
  assert.equal(login.status, 200, 'the password is still the owner\'s own');
});

test('quit leaves no process, and the next start is signed in too, and removes the old versions that nothing uses', { timeout: 200_000 }, async () => {
  const windows = await app!.evaluate(({ app, BrowserWindow }) => {
    app.quit();
    app.emit('activate'); // The person opens OMA again while its parts are still being stopped.
    return BrowserWindow.getAllWindows().length;
  });
  assert.equal(windows, 0);
  await quit();
  const [used, unused] = ['aaaaaaaaaaaaaaaa', 'bbbbbbbbbbbbbbbb'], has = (folder: string, name: string) => existsSync(join(folder, name));
  for (const name of [used, unused]) for (const folder of [at.agentReleases, at.consoleReleases]) mkdirSync(join(folder, name, 'tools'), { recursive: true });
  mkdirSync(join(at.agentHome, 'e2e-env'));
  writeFileSync(join(at.agentHome, 'e2e-env', 'pyvenv.cfg'), `home = ${join(at.agentReleases, used, 'tools')}\n`);
  await open();
  await website();
  await until('The end of the old versions', () => !has(at.agentReleases, unused) && !has(at.consoleReleases, unused) && !has(at.consoleReleases, used));
  assert.ok(has(at.agentReleases, used));
  assert.match(logs(), new RegExp(`Kept the agent's version ${used}, which is still used by e2e-env/pyvenv.cfg`));
});

test('when the app itself is ended, every part stops', { timeout: 90_000 }, async () => {
  const ended = once(app!.process(), 'exit');
  app!.process().kill('SIGKILL');
  await ended;
  app = undefined;
  await until('The end of every part', async () => !(await running()).length, 60_000);
});

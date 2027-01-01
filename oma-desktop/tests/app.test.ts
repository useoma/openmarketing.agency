/** One copy, power, menu bar, links, ports, a full disk and the file helpers. */
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { afterEach, beforeEach, test } from 'node:test';
import { dataDirOf } from '../src/main/data-dir';
import { targetOf } from '../src/main/links';
import { watchPower } from '../src/main/power';
import { Quit } from '../src/main/quit';
import { percentOf } from '../src/platform/battery';
import { onlyCopy } from '../src/main/single';
import { readTasks, setPaused, startNow } from '../src/main/tasks';
import { menuLines } from '../src/platform/menu';
import type { MenuActions, PowerChange } from '../src/platform/types';
import { wholeNumber, windows } from '../src/platform/windows';
import { diskIsFull, fullDiskCode } from '../src/shared/disk';
import { changeJson, readJson, writeJson } from '../src/shared/files';
import { layout } from '../src/shared/layout';
import { choosePorts } from '../src/shared/ports';
import { lineReader, portNames } from '../src/shared/protocol';
import { homeEnv, systemEnv, systemPath } from '../src/shared/system-env';

let dir: string;
beforeEach(() => { dir = mkdtempSync(join(tmpdir(), 'oma-app-test-')); });
afterEach(() => rmSync(dir, { recursive: true, force: true }));

test('a second copy ends, and the first one shows its window, also when it was still starting', () => {
  const copy = (first: boolean) => Object.assign(new EventEmitter(), { requestSingleInstanceLock: () => first });
  assert.equal(onlyCopy(copy(false)), undefined);
  for (const early of [0, 1, 2]) {
    let shown = 0;
    const first = copy(true), onSecondStart = onlyCopy(first)!;
    for (let i = 0; i < early; i++) first.emit('second-instance');
    onSecondStart(() => shown++);
    assert.equal(shown, Math.min(early, 1), `${early} starts before the window could open`);
    first.emit('second-instance');
    assert.equal(shown, Math.min(early, 1) + 1);
  }
});

test('the battery level comes from what macOS prints', () => {
  const line = (rest: string) => `Now drawing from 'Battery Power'\n -InternalBattery-0 (id=22937699)\t${rest}`;
  assert.equal(percentOf(line('89%; discharging; 3:35 remaining present: true')), 89);
  assert.equal(percentOf(line('9%; discharging; (no estimate) present: true')), 9);
  assert.equal(percentOf(line('100%; charged; 0:00 remaining present: true')), 100);
  for (const text of ['', "Now drawing from 'AC Power'\n", " -SomeUPS-1 (id=1)\t40%; charging"]) assert.equal(percentOf(text), null);
});

test('power.json follows the battery, sleep, wake and the internet', async () => {
  const file = join(dir, 'power.json'), read = () => JSON.parse(readFileSync(file, 'utf8'));
  let battery = false, percent: number | null = 80, online = true, tell: (change: PowerChange) => void = () => {}, removed = false;
  const power = watchPower({ file, everyMs: 5, online: () => online, now: () => new Date('2026-12-30T10:00:00Z'),
    source: { onBattery: () => battery, batteryPercent: async () => percent, onChange: use => { tell = use; return () => { removed = true; }; } } });
  const soon = () => new Promise(resolve => setTimeout(resolve, 40));
  assert.deepEqual(read(), { onBattery: false, batteryPercent: null, asleep: false, resumedAt: null, online: true });
  if (process.platform !== 'win32') assert.equal(statSync(file).mode & 0o777, 0o600);
  battery = true; tell('battery');
  await soon();
  assert.deepEqual([read().onBattery, read().batteryPercent], [true, 80]);
  percent = 9;
  await soon();
  assert.equal(read().batteryPercent, 9);
  percent = null;
  await soon();
  assert.deepEqual([read().onBattery, read().batteryPercent], [true, null]);
  tell('sleep');
  assert.equal(read().asleep, true);
  battery = false; tell('wake');
  await soon();
  assert.deepEqual(read(), { onBattery: false, batteryPercent: null, asleep: false, resumedAt: '2026-12-30T10:00:00.000Z', online: true });
  online = false;
  await soon();
  assert.equal(read().online, false);
  power.stop();
  assert.equal(removed, true);
});

test('when the internet comes back, power.json says since when, in the same write', async t => {
  const file = join(dir, 'power.json'), read = () => { const { online, resumedAt } = JSON.parse(readFileSync(file, 'utf8')); return [online, resumedAt]; };
  let online = false, clock = 0, tell: (change: PowerChange) => void = () => {};
  const at = (seconds: number) => new Date(Date.UTC(2026, 11, 30, 10, 0, seconds)).toISOString(), soon = () => new Promise(resolve => setTimeout(resolve, 40));
  const start = () => watchPower({ file, everyMs: 5, online: () => online, now: () => new Date(at(clock)),
    source: { onBattery: () => false, batteryPercent: async () => null, onChange: use => { tell = use; return () => {}; } } });
  let power = start();
  t.after(() => power.stop()); // also when a check fails: its timer would keep the test run open
  await soon();
  assert.deepEqual(read(), [false, null], 'no break has ended yet');
  for (const [seconds, back, since] of [[10, true, 10], [20, true, 10], [30, false, 10], [40, true, 40], [50, false, 40]] as const) {
    clock = seconds; online = back;
    await soon();
    assert.deepEqual(read(), [back, at(since)], `after ${seconds} seconds`);
  }
  power.stop();
  online = true; clock = 60;
  power = start(); // A start with internet is no break that ended.
  await soon();
  assert.deepEqual(read(), [true, null]);
  clock = 70;
  tell('wake');
  assert.deepEqual(read(), [true, at(70)]);
});

test('on battery from the start, nobody reads that without its level', async () => {
  const file = join(dir, 'power.json'), seen: unknown[] = [];
  let level: (percent: number) => void = () => {};
  const read = () => { const { onBattery, batteryPercent } = JSON.parse(readFileSync(file, 'utf8')); seen.push([onBattery, batteryPercent]); };
  const power = watchPower({ file, online: () => true, source: { onBattery: () => true, batteryPercent: () => new Promise(resolve => { level = resolve; }), onChange: () => () => {} } });
  read();
  level(64);
  await new Promise(resolve => setImmediate(resolve));
  read();
  power.stop();
  assert.deepEqual(seen, [[false, null], [true, 64]]);
});

test('a full disk is known by its code, however deep, or by the space that is left', () => {
  const because = (code: string, depth: number): Error => depth ? new Error('it failed', { cause: because(code, depth - 1) }) : Object.assign(new Error('write'), { code });
  const space = (megabytes: number) => () => ({ bavail: megabytes * 256, bsize: 4096 });
  for (const code of ['ENOSPC', 'EDQUOT', 'OMA_DISK_FULL']) for (const depth of [0, 1, 3]) {
    assert.equal(fullDiskCode(because(code, depth)), code);
    assert.equal(diskIsFull(because(code, depth), dir, space(50_000)), true);
  }
  for (const other of [undefined, null, 'ENOSPC', new Error('ENOSPC'), because('EACCES', 1)]) {
    assert.equal(fullDiskCode(other), undefined);
    assert.equal(diskIsFull(other, dir, space(50_000)), false);
    assert.equal(diskIsFull(other, dir, space(20)), true);
    assert.equal(diskIsFull(other, dir, () => { throw new Error('no answer'); }), false);
  }
  const loop = new Error('it causes itself');
  loop.cause = loop;
  assert.equal(fullDiskCode(loop), undefined);
});

test('no environment value moves the data of the installed app', () => {
  const env = { OMA_DESKTOP_DIR: '/elsewhere' }, usual = () => '/usual';
  assert.equal(dataDirOf({ packaged: true, asked: '', env, usual }), '/usual');
  assert.equal(dataDirOf({ packaged: false, asked: '', env, usual }), '/elsewhere');
  assert.equal(dataDirOf({ packaged: false, asked: '', env: {}, usual }), '/usual');
  for (const packaged of [true, false]) assert.equal(dataDirOf({ packaged, asked: '/a test', env, usual }), resolve('/a test'));
});

test('a disk that was full for a while stops nothing, and power.json is right again after it', async () => {
  const folder = join(dir, 'state'), file = join(folder, 'power.json');
  writeFileSync(folder, 'in the way'); // so no file can be written there
  let tell: (change: PowerChange) => void = () => {};
  const power = watchPower({ file, everyMs: 5, online: () => true, source: { onBattery: () => false, batteryPercent: async () => null, onChange: use => { tell = use; return () => {}; } } });
  tell('sleep'); tell('wake');
  rmSync(folder);
  await new Promise(resolve => setTimeout(resolve, 40));
  power.stop();
  assert.equal(readJson<{ asleep?: boolean }>(file, {}).asleep, false);
});

test('a quit stops every part first, but never holds up a computer that shuts down', async () => {
  const quit = () => {
    const did: string[] = [], how = { stopped: () => {} };
    const it = new Quit({ begin: () => did.push('begin'), stop: () => new Promise(resolve => { how.stopped = resolve; }), exit: () => did.push('exit') });
    /** True when the system may go on. */
    const ask = () => { let free = true; it.asked({ preventDefault: () => { free = false; } }); return free; };
    return { did, ask, it, stopped: () => how.stopped() };
  };
  const person = quit();
  assert.deepEqual([person.ask(), person.ask(), person.did], [false, false, ['begin']]);
  person.it.systemStops();
  assert.equal(person.ask(), true, 'the shutdown came while the parts were being stopped');
  person.stopped();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(person.did, ['begin', 'exit']);
  const system = quit();
  system.it.systemStops();
  assert.deepEqual([system.ask(), system.ask(), system.did], [true, true, ['begin']]);
});

test('a message is read right wherever its text is cut', () => {
  const line = Buffer.from('{"reason":"/Users/Zoë/Ünïcode 🐋"}\n');
  for (let cut = 1; cut < line.length; cut++) {
    const got: { reason: string }[] = [], read = lineReader<{ reason: string }>(message => got.push(message));
    read(line.subarray(0, cut)); read(line.subarray(cut));
    assert.deepEqual(got, [{ reason: '/Users/Zoë/Ünïcode 🐋' }]);
  }
});

test('the menu shows the heavy work and holds it', () => {
  const at = layout(dir), did: string[] = [];
  assert.deepEqual(readTasks(at), { tasks: [], paused: false });
  writeJson(at.file('activity'), { items: [
    { id: 'a', title: 'Video for Monday', state: 'running', reason: null, progress: 41.6 }, { id: 'b', title: 'Clip', state: 'waiting', reason: 'battery', progress: null },
    { id: 'c', title: 'x', state: 'unknown' }, null, { title: 'no id', state: 'running' }] });
  const { tasks, paused } = readTasks(at);
  const actions: MenuActions = { open: () => did.push('open'), pause: on => did.push(`pause ${on}`), startNow: id => did.push(`now ${id}`), startAtLogin: on => did.push(`login ${on}`), quit: () => did.push('quit') };
  const lines = menuLines({ status: 'OMA is running', tasks, paused, startAtLogin: true }, actions);
  assert.deepEqual(lines.map(({ label, type }) => label ?? type), ['OMA is running', 'Video for Monday: 42%', 'Clip: battery is low, waits for power', 'Pause', 'Start now on battery',
    'separator', 'Open OMA', 'Start OMA when I log in', 'separator', 'Quit OMA']);
  for (const { click } of lines) click?.();
  assert.deepEqual(did, ['pause true', 'now b', 'open', 'login false', 'quit']);
  assert.equal(menuLines({ status: 's', tasks: [], paused: false, startAtLogin: false }, actions).some(({ label }) => label === 'Pause'), false);

  writeJson(at.file('control'), { paused: false, startNow: ['from-the-console'] });
  startNow(at, 'b'); startNow(at, 'b'); setPaused(at, true);
  assert.deepEqual(readJson(at.file('control'), {}), { paused: true, startNow: ['from-the-console', 'b'] });
  writeJson(at.file('control'), { paused: true, startNow: [], share: 0.25, by: { console: 1 } });
  setPaused(at, false); startNow(at, 'c');
  assert.deepEqual(readJson(at.file('control'), {}), { paused: false, startNow: ['c'], share: 0.25, by: { console: 1 } });
});

test('a choice made in the Console at the same moment as one in the menu bar is not lost', () => {
  const file = join(dir, 'control.json');
  writeJson(file, { paused: false, cpuPercent: 50 });
  let looks = 0;
  changeJson<Record<string, unknown>>(file, {}, now => {
    if (++looks === 1) writeJson(file, { paused: false, cpuPercent: 75 }); // the Console, after this has read the file
    return { ...now, paused: true };
  });
  assert.deepEqual([looks, readJson(file, {})], [2, { paused: true, cpuPercent: 75 }]);
  let more = 0;
  changeJson<Record<string, unknown>>(file, {}, now => { writeJson(file, { n: more++ }); return { ...now, paused: false }; });
  assert.equal(readJson<{ paused?: boolean }>(file, {}).paused, false, 'the owner\'s click counts, also when the file never rests');
});

test('only the local Console opens inside', () => {
  const inside = 'http://127.0.0.1:4000';
  for (const [url, target] of [[`${inside}/home`, 'inside'], ['about:blank', 'blank'], ['https://example.com/', 'browser'], ['mailto:a@example.com', 'browser'], ['http://127.0.0.1:4001/', 'browser'],
    ['http://127.0.0.1:4000@example.com/', 'browser'], ['file:///etc/passwd', 'nowhere'], ['javascript:alert(1)', 'nowhere'], ['vscode://x', 'nowhere'], ['not a link', 'nowhere']] as const) {
    assert.equal(targetOf(url, inside), target, url);
  }
  assert.equal(targetOf('null', undefined), 'nowhere');
});

test('ports stay the same while they are free', async () => {
  const file = join(dir, 'ports.json'), first = await choosePorts(file);
  assert.equal(new Set(portNames.map(name => first[name])).size, portNames.length);
  assert.deepEqual(await choosePorts(file), first);
  const next = await choosePorts(file, async port => port !== first.console);
  assert.notEqual(next.console, first.console);
  assert.equal(next.gateway, first.gateway);
  await assert.rejects(choosePorts(file, async () => false), /No free local port/);
});

test('a broken file is a missing one, and a write leaves nothing else', () => {
  const file = join(dir, 'a.json');
  writeFileSync(file, '{"half":');
  assert.deepEqual(readJson(file, { known: true }), { known: true });
  writeJson(file, { whole: true });
  assert.deepEqual(readJson(file, {}), { whole: true });
  assert.equal(existsSync(`${file}.new`), false);
});

test('on Windows an agent\'s commands need a shell for their isolation, and OMA keeps its files in a short folder of the person', () => {
  const here = windows('assets', () => join(dir, 'no-helper.exe'));
  // The agent's own files need 190 of the 260 letters that a path may have, and a person's name up to 20.
  assert.equal(here.files.dataDir(), join(homedir(), '.oma-desktop'));
  const shell = join(dir, 'pwsh.exe');
  for (const without of [{}, { shell }]) assert.ok('missing' in here.sandbox.find(without));
  writeFileSync(shell, '');
  assert.deepEqual(here.sandbox.find({ shell }), { settings: { OMA_DESKTOP_SHELL: shell } });
});

test('on Windows a helper that is gone or says something else is no answer', async () => {
  const notes: string[] = [], here = windows('assets', () => join(dir, 'no-helper.exe'));
  assert.equal(await here.processes.stopLeftovers(dir, text => notes.push(text)), 0);
  assert.equal(notes.length, 1);
  assert.equal(await here.power.batteryPercent(), null);
  for (const [text, number] of [['7\n', 7], ['100\r\n', 100], ['', undefined], ['7 8', undefined], ['-1', undefined], ['error 5', undefined]] as const) assert.equal(wholeNumber(text), number, text);
});

test('a part gets what Windows needs, and nothing else of the person\'s settings', () => {
  const env = { SystemRoot: 'C:\\Windows', TEMP: 'C:\\T', PATH: 'C:\\mine', ANTHROPIC_API_KEY: 'secret', NODE_OPTIONS: '--inspect' };
  assert.deepEqual(systemEnv(env, true), { SystemRoot: 'C:\\Windows', TEMP: 'C:\\T' });
  assert.deepEqual(systemEnv(env, false), {});
  assert.equal(systemPath(env, true).includes('C:\\mine'), false);
  assert.deepEqual(systemPath(env, false), ['/usr/bin', '/bin', '/usr/sbin', '/sbin']);
  assert.deepEqual(homeEnv('/h', false), { HOME: '/h' });
  assert.equal(homeEnv('C:\\h', true).LOCALAPPDATA, 'C:\\h\\AppData\\Local');
});

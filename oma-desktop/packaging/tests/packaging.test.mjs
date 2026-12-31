import assert from 'node:assert/strict';
import { execFileSync, spawn, spawnSync } from 'node:child_process';
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, symlinkSync, utimesSync, writeFileSync } from 'node:fs';
import { once } from 'node:events';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { delimiter, dirname, join } from 'node:path';
import { after, test } from 'node:test';
import { setTimeout as wait } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { createHash, randomBytes } from 'node:crypto';

import { audit, minimumOf } from '../src/audit.mjs';
import { builtDmg, forgetBuilt, madeDmg, noteBuilt } from '../src/built.mjs';
import { refusals } from '../src/clean-mac.mjs';
import { freePorts, renderInSession, startEach, videoIn } from '../src/oma.mjs';
import { download, run, unpack } from '../src/files.mjs';
import { prepare } from '../src/first-start.mjs';
import { machO, newer } from '../src/macho.mjs';
import { checkBrowsers, forgetBuildFolders, nameRevision, ownFolders } from '../src/payload.mjs';
import { endChild, faults, servicesOf, untilGone, withoutDownloads } from '../src/services.mjs';
import { differences, findTools, missingFrom, otherFiles } from '../src/shipped.mjs';
import { versionIn, whenChanged } from '../src/steps.mjs';
import { testKeysFile } from '../src/test-keys.mjs';

const here = dirname(dirname(fileURLToPath(import.meta.url)));
const work = mkdtempSync(join(tmpdir(), 'oma packaging '));
after(() => rmSync(work, { recursive: true, force: true }));
const json = name => JSON.parse(readFileSync(join(here, name), 'utf8'));
const sha = data => createHash('sha256').update(data).digest('hex');
const mac = { skip: process.platform !== 'darwin' };

/** Serves `body`, with parts, and counts the bytes it sent. */
async function served(body, use) {
  let sent = 0;
  const server = createServer((request, reply) => {
    const from = Number(/bytes=(\d+)-/.exec(request.headers.range ?? '')?.[1] ?? 0), part = body.subarray(from);
    sent += part.length;
    reply.writeHead(from ? 206 : 200, { 'content-length': part.length }).end(part);
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  try { await use(`http://127.0.0.1:${server.address().port}/file`, () => sent); } finally { server.close(); }
}

test('every download has an https address, a checksum and a size', () => {
  for (const [name, pin] of [...Object.entries(json('pins.json')), ...Object.entries(json('first-start.json'))]) {
    if (name === '//') continue;
    assert.match(pin.url, /^https:\/\//, name);
    assert.match(pin.sha256, /^[0-9a-f]{64}$/, name);
    assert.ok(pin.size > 0, name);
  }
});

test('a lost download goes on where it stopped', async () => {
  const body = Buffer.from('x'.repeat(5000)), file = join(work, 'a', 'file');
  await served(body, async (url, sent) => {
    mkdirSync(dirname(file));
    writeFileSync(`${file}.${sha(body).slice(0, 12)}.part`, body.subarray(0, 4000));
    await download({ url, sha256: sha(body), size: body.length }, file);
    assert.equal(sent(), 1000);
    assert.deepEqual(readFileSync(file), body);
    await download({ url, sha256: sha(body), size: body.length }, file); // it is there: nothing is fetched
    assert.equal(sent(), 1000);
  });
});

test('a part that has all its bytes is used, when they are the right ones', async () => {
  const body = Buffer.from('y'.repeat(5000)), file = join(work, 'whole', 'file'), part = `${file}.${sha(body).slice(0, 12)}.part`;
  mkdirSync(dirname(file));
  await served(body, async (url, sent) => {
    const get = async start => { rmSync(file, { force: true }); writeFileSync(part, start); const before = sent(); await download({ url, sha256: sha(body), size: body.length }, file); assert.deepEqual(readFileSync(file), body); return sent() - before; };
    assert.equal(await get(body), 0); // cut off between the last byte and the new name
    assert.equal(await get(Buffer.alloc(5000, 'n')), 5000);
    assert.equal(await get(Buffer.alloc(5001, 'y')), 5000);
    assert.deepEqual(readdirSync(dirname(file)), ['file']);
  });
});

test('the start of another version of a file is not continued', async () => {
  const old = Buffer.from('o'.repeat(5000)), body = Buffer.from('n'.repeat(5000)), file = join(work, 'c');
  await served(old, async url => {
    const cut = async address => { // the connection is lost after 1000 bytes
      const whole = Buffer.from(await (await fetch(address)).arrayBuffer());
      let sent = false;
      return new Response(new ReadableStream({ async pull(control) {
        if (sent) { await new Promise(done => setTimeout(done, 200)); throw new Error('lost'); }
        sent = true;
        control.enqueue(whole.subarray(0, 1000));
      } }));
    };
    await assert.rejects(download({ url, sha256: sha(old), size: old.length }, file, { fetcher: cut }), /lost/);
    assert.ok(readdirSync(work).some(name => name.startsWith('c.') && name.endsWith('.part')), 'the first 1000 bytes are kept');
  });
  await served(body, async url => {
    await download({ url, sha256: sha(body), size: body.length }, file);
    assert.deepEqual(readFileSync(file), body);
  });
});

test('a program\'s output is its output, without its warnings', async () => {
  const script = code => ['-e', `console.error('warning: careful'); console.log('{"a":1}'); process.exit(${code})`];
  assert.equal(await run(process.execPath, script(0)), '{"a":1}\n');
  await assert.rejects(run(process.execPath, script(3)), error => error.code === 3 && /careful/.test(error.message) && /"a"/.test(error.message));
});

test('a file with another checksum is removed', async () => {
  const body = Buffer.from('changed'), file = join(work, 'b');
  await served(body, async url => {
    await assert.rejects(download({ url, sha256: sha('expected'), size: body.length }, file), /not the expected file/);
    assert.deepEqual(readdirSync(work).filter(name => name === 'b' || name.startsWith('b.')), []);
  });
});

test('reads what a Mac program needs', mac, () => {
  const parts = machO(process.execPath);
  assert.ok(parts.some(part => part.arch === (process.arch === 'arm64' ? 'arm64' : 'x86_64') && /^\d+\.\d+$/.test(part.minimum)));
  assert.equal(machO(join(here, 'package.json')), null);
  assert.equal(newer('14.0', '13.5'), true);
  assert.equal(newer('13.5', '13.5'), false);
  assert.equal(newer('9.0', '13.5'), false);
  assert.equal(newer('13.5.1', '13.5'), true);
  assert.equal(newer('13.5', '13.5.1'), false);
  assert.equal(newer('14', '13.5.1'), true);
});

/** A payload with one small browser in place of the two real ones. */
function tryPayload(name, url, body) {
  const payload = join(work, name, 'My App', 'payload'), data = join(work, name, 'data');
  mkdirSync(payload, { recursive: true });
  const pin = (folder, more) => ({ version: '1.0-beta.2', url, sha256: sha(body), size: body.length, folder, program: 'Browser.app/browser', ...more });
  writeFileSync(join(payload, 'payload.json'), JSON.stringify({ path: 'bin', node: 'bin/node', sandboxRuntime: 'srt', ca: 'ca.pem', sessionFiles: 'session', tools: ['git'], camofox: 'camofox',
    firstStart: { chromium: pin('.oma/chromium'), camoufox: pin('.oma/camofox/browser', { files: { 'version.json': '{"version":"1.0"}' } }) } }));
  return { payload, data };
}
function browserZip(more = '') {
  const folder = mkdtempSync(join(work, 'zip-'));
  mkdirSync(join(folder, 'in', 'Browser.app'), { recursive: true });
  writeFileSync(join(folder, 'in', 'Browser.app', 'browser'), 'browser');
  writeFileSync(join(folder, 'in', 'Browser.app', 'more'), more);
  execFileSync('tar', ['-czf', join(folder, 'browser.tgz'), '-C', join(folder, 'in'), '.']);
  return readFileSync(join(folder, 'browser.tgz'));
}

test('the first start gets both browsers, and the next one downloads nothing', async () => {
  const body = browserZip();
  await served(body, async (url, sent) => {
    const { payload, data } = tryPayload('first', url, body), steps = [];
    const { env, camoufox, chromium } = await prepare({ payload, data, onProgress: step => steps.push(step) });
    assert.equal(readFileSync(camoufox, 'utf8'), 'browser');
    assert.equal(readFileSync(join(data, '.oma', 'camofox', 'browser', '1.0-beta.2', 'version.json'), 'utf8'), '{"version":"1.0"}');
    assert.equal(env.CAMOUFOX_EXECUTABLE_PATH, camoufox);
    assert.deepEqual(env.OMA_DESKTOP_TOOLS.split(delimiter), [join(payload, 'git'), dirname(chromium)]);
    assert.equal(env.PATH.split(delimiter)[0], join(payload, 'bin'));
    assert.equal(steps.at(-1).done, 1);
    assert.ok(steps.every(({ done }, i) => done >= (steps[i - 1]?.done ?? 0)));
    assert.equal(sent(), 2 * body.length);

    mkdirSync(join(data, '.oma', 'chromium', '0.9')); // an old version, and a start that was cut off
    rmSync(join(data, '.oma', 'chromium', '1.0-beta.2'), { recursive: true });
    await prepare({ payload, data });
    assert.equal(sent(), 3 * body.length);
    assert.deepEqual(readdirSync(join(data, '.oma', 'chromium')), ['1.0-beta.2']);
    await prepare({ payload, data });
    assert.equal(sent(), 3 * body.length);
    assert.deepEqual(readdirSync(payload), ['payload.json']); // nothing is written into the app
  });
});

test('the progress ends at 100 percent when a download was already there', async () => {
  const body = browserZip();
  await served(body, async (url, sent) => {
    const { payload, data } = tryPayload('progress', url, body), steps = [];
    mkdirSync(join(data, '.oma', 'chromium'), { recursive: true }); // cut off between the download and the unpacking
    writeFileSync(join(data, '.oma', 'chromium', '1.0-beta.2.zip'), body);
    await prepare({ payload, data, onProgress: step => steps.push(step) });
    assert.equal(sent(), body.length);
    assert.equal(steps.at(-1).done, 1);
    assert.ok(steps.every(({ done }, i) => done >= (steps[i - 1]?.done ?? 0) && done <= 1));
    steps.length = 0;
    await prepare({ payload, data, onProgress: step => steps.push(step) });
    assert.deepEqual(steps, [], 'nothing to download, so nothing to show');
  });
});

test('when one download fails, the other stops too, and the next try goes on with its part', { timeout: 20_000 }, async () => {
  const body = browserZip(randomBytes(400_000)), asked = [];
  let broken = true, sent = 0;
  const server = createServer(async (request, reply) => {
    const from = Number(/bytes=(\d+)-/.exec(request.headers.range ?? '')?.[1] ?? 0);
    asked.push([request.url, from]);
    if (request.url === '/one' && broken) { while (sent < 60_000) await wait(5); reply.writeHead(500).end(); return; }
    reply.writeHead(from ? 206 : 200);
    for (let at = from; at < body.length && !reply.destroyed; at += 20_000) { reply.write(body.subarray(at, at + 20_000)); sent += 20_000; if (broken) await wait(25); }
    reply.end();
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  try {
    const base = `http://127.0.0.1:${server.address().port}`, { payload, data } = tryPayload('one fails', `${base}/two`, body), file = join(payload, 'payload.json');
    writeFileSync(file, readFileSync(file, 'utf8').replace(`${base}/two`, `${base}/one`)); // the first of the two is Chromium
    const folder = join(data, '.oma', 'camofox', 'browser'), had = () => readdirSync(folder).map(name => statSync(join(folder, name)).size);
    await assert.rejects(prepare({ payload, data }), /the server answered 500/);
    const part = had();
    assert.ok(part.length === 1 && part[0] > 0 && part[0] < body.length, `${part}`);
    await wait(200);
    assert.deepEqual(had(), part, 'nothing writes into it any more');
    broken = false;
    const { chromium, camoufox } = await prepare({ payload, data });
    for (const program of [chromium, camoufox]) assert.equal(readFileSync(program, 'utf8'), 'browser');
    assert.deepEqual(asked.filter(([url]) => url === '/two').at(-1), ['/two', part[0]]);
  } finally { server.closeAllConnections(); server.close(); }
});

test('a first start that is stopped ends with the reason, and both downloads end', { timeout: 20_000 }, async () => {
  const server = createServer((request, reply) => { reply.writeHead(200); reply.write('x'); }); // it never ends
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  try {
    const { payload, data } = tryPayload('stopped', `http://127.0.0.1:${server.address().port}/`, Buffer.from('xyz')), stop = new AbortController(), steps = new Set();
    const both = prepare({ payload, data, signal: stop.signal, onProgress: ({ step }) => { steps.add(step); if (steps.size === 2) stop.abort(new Error('the person quit')); } });
    await assert.rejects(both, /the person quit/);
  } finally { server.closeAllConnections(); server.close(); }
});

test('an app without the browser part gets no Camoufox', async () => {
  const lock = join(work, 'a source', 'oma-agent', 'pm', 'lock.json'), { chromium } = json('first-start.json');
  mkdirSync(dirname(lock), { recursive: true });
  writeFileSync(lock, JSON.stringify({ packages: { chromium: { version: `1+${chromium.version}` } } }));
  assert.deepEqual(Object.keys(checkBrowsers(join(work, 'a source'), false)), ['chromium']);

  const body = browserZip();
  await served(body, async (url, sent) => {
    const { payload, data } = tryPayload('no browser', url, body), file = join(payload, 'payload.json');
    const { camofox, firstStart, ...rest } = JSON.parse(readFileSync(file, 'utf8'));
    writeFileSync(file, JSON.stringify({ ...rest, firstStart: { chromium: firstStart.chromium } }));
    const { env } = await prepare({ payload, data });
    assert.equal(sent(), body.length);
    assert.deepEqual(Object.keys(env).filter(name => /CAMOFOX|CAMOUFOX/.test(name)), []);
  });
});

test('a browser that is not the expected file is never used', async () => {
  const body = browserZip();
  await served(Buffer.from(body).fill(0, 40, 60), async url => {
    const { payload, data } = tryPayload('wrong', url, body);
    await assert.rejects(prepare({ payload, data }), /not the expected file/);
    assert.equal(existsSync(join(data, '.oma', 'chromium', '1.0-beta.2')), false);
  });
});

test('a zip is unpacked with the system\'s own tar', mac, async () => {
  writeFileSync(join(work, 'one.txt'), 'one');
  execFileSync('/usr/bin/zip', ['-qj', join(work, 'one.zip'), join(work, 'one.txt')]);
  await unpack(join(work, 'one.zip'), join(work, 'unzipped'));
  assert.equal(readFileSync(join(work, 'unzipped', 'one.txt'), 'utf8'), 'one');
});

test('the build folder is taken out byte by byte, and never out of a binary file', mac, async () => {
  const home = '/Users/somebody', out = join(work, 'shipped'), latin = join(out, 'latin1.txt'), binary = join(out, 'data.bin');
  mkdirSync(out);
  writeFileSync(latin, Buffer.from(`caf\xe9 ${home}/a\nna\xefve ${home}/b\n`, 'latin1')); // not valid UTF-8
  writeFileSync(join(out, 'utf8.txt'), `caf\u00e9 ${home}/c`);
  await forgetBuildFolders(out, [home]);
  assert.deepEqual(readFileSync(latin), Buffer.from('caf\xe9 /build/a\nna\xefve /build/b\n', 'latin1'));
  assert.equal(readFileSync(join(out, 'utf8.txt'), 'utf8'), 'caf\u00e9 /build/c');

  const bytes = Buffer.from(`\0\x01${home}\0`, 'latin1');
  writeFileSync(binary, bytes);
  await assert.rejects(forgetBuildFolders(out, [home]), /data\.bin/);
  assert.deepEqual(readFileSync(binary), bytes);
});

test('a folder whose name only starts like the home folder keeps its name', mac, async () => {
  const home = '/Users/ann', out = join(work, 'names'), text = join(out, 'names.txt'), other = join(out, 'other.txt'), binary = join(out, 'data.bin');
  mkdirSync(out);
  const others = '/Users/anna/x /Users/ann-b/x /Users/ann_c /Users/ann.old/x';
  writeFileSync(other, others);
  writeFileSync(text, `${others}\n/Users/ann/x "/Users/ann" /Users/ann:/bin \u201c/Users/ann\u201d It is in /Users/ann.\n/Users/ann`);
  await forgetBuildFolders(out, [home]);
  assert.equal(readFileSync(other, 'utf8'), others);
  assert.equal(readFileSync(text, 'utf8'), `${others}\n/build/x "/build" /build:/bin \u201c/build\u201d It is in /build.\n/build`);
  writeFileSync(binary, '\0/Users/annz\0'); // a program's text has its length before it, and any byte after it
  await assert.rejects(forgetBuildFolders(out, [home]), /data\.bin/);
});

test('the agent in the app names the app\'s revision, also when its archive is older', () => {
  const agent = join(work, 'an agent');
  mkdirSync(agent);
  writeFileSync(join(agent, 'manifest.json'), JSON.stringify({ schema: 1, target: 'darwin-arm64', runtime: { repoDir: 'oma-agent' }, ref: 'older' }));
  writeFileSync(join(agent, 'oma-source-revision'), 'older\n');
  nameRevision(agent, 'newer');
  assert.equal(readFileSync(join(agent, 'oma-source-revision'), 'utf8'), 'newer\n');
  assert.deepEqual(JSON.parse(readFileSync(join(agent, 'manifest.json'), 'utf8')), { schema: 1, target: 'darwin-arm64', runtime: { repoDir: 'oma-agent' }, ref: 'newer' });
});

test('a step runs again for another source, without what the last one left', async () => {
  const folder = join(work, 'a step'), makes = [join(folder, 'dist')], said = [], runs = [];
  const go = (state, ...files) => whenChanged({ name: 'app', mark: join(folder, 'done', 'app'), state, makes, say: text => said.push(text) }, () => {
    runs.push(state);
    mkdirSync(makes[0], { recursive: true });
    for (const file of files) { if (file === 'broken') throw new Error(file); writeFileSync(join(makes[0], file), ''); }
  });
  await go('one', 'main.js', 'removed.js');
  await go('one', 'main.js');
  assert.deepEqual([runs, readdirSync(makes[0])], [['one'], ['main.js', 'removed.js']]);
  assert.equal(said.at(-1), 'app: nothing changed');
  await go('two', 'main.js');
  assert.deepEqual(readdirSync(makes[0]), ['main.js']);
  await assert.rejects(go('three', 'broken'), /broken/);
  await go('two', 'main.js'); // it was cut off in between, so its files are not those of `two` any more
  assert.deepEqual(runs, ['one', 'two', 'three', 'two']);
});

test('a DMG with another name, or from before, is an error that names the expected one', () => {
  const dist = join(work, 'made'), since = Date.now() - 1000, old = join(dist, 'OMA-1.0.0-arm64.dmg');
  assert.throws(() => madeDmg(dist, '-1.0.0-arm64.dmg', since), /ends with -1\.0\.0-arm64\.dmg\. In .*: nothing/);
  mkdirSync(dist);
  writeFileSync(old, '');
  utimesSync(old, new Date(since - 60_000), new Date(since - 60_000));
  writeFileSync(join(dist, 'OMA_1.0.0.dmg'), '');
  assert.throws(() => madeDmg(dist, '-1.0.0-arm64.dmg', since), /ends with -1\.0\.0-arm64\.dmg\. In .*OMA_1\.0\.0\.dmg/);
  writeFileSync(old, 'new');
  assert.equal(madeDmg(dist, '-1.0.0-arm64.dmg', since), old);
});

test('a patch release of macOS and the part for Apple silicon count', mac, () => {
  const folder = join(work, 'a patch release');
  mkdirSync(folder);
  writeFileSync(join(folder, 'a.c'), 'int main(void) { return 0; }');
  const lowest = version => { execFileSync('/usr/bin/cc', [`-mmacosx-version-min=${version}`, join(folder, 'a.c'), '-o', join(folder, 'a')]); return machO(join(folder, 'a'))[0].minimum; };
  assert.deepEqual([lowest('13.5.1'), lowest('13.5')], ['13.5.1', '13.5']);
  const intel = { arch: 'x86_64', minimum: '10.15' };
  assert.equal(minimumOf([intel, { arch: 'arm64', minimum: '14.0' }]), '14.0');
  assert.equal(minimumOf([intel, { arch: 'arm64', minimum: null }]), null); // the audit stops at an unknown one
  assert.equal(minimumOf([intel]), '10.15');
});

test('the lowest macOS is not the one of Mac Catalyst', () => {
  const file = join(work, 'for two platforms.dylib'), LC_BUILD_VERSION = 0x32, MACOS = [1, 14 << 16], CATALYST = [6, 13 << 16 | 1 << 8];
  const minimum = (...platforms) => {
    const words = [0xfeedfacf, 0x0100000c, 0, 6, platforms.length, platforms.length * 24, 0, 0, ...platforms.flatMap(([platform, lowest]) => [LC_BUILD_VERSION, 24, platform, lowest, lowest, 0])];
    writeFileSync(file, Buffer.from(Uint32Array.from(words).buffer));
    return machO(file)[0].minimum;
  };
  assert.deepEqual([minimum(MACOS, CATALYST), minimum(CATALYST, MACOS), minimum(CATALYST)], ['14.0', '14.0', null]);
});

test('a program that a signal ended is named with it', async () => {
  await assert.rejects(run(process.execPath, ['-e', 'process.kill(process.pid, "SIGTERM")']), error => error.code === 'SIGTERM' && /ended with SIGTERM/.test(error.message));
});

test('on a Mac where the makers build too, only our own checkout is looked for', mac, async () => {
  const home = '/Users/runner', checkout = `${home}/work/oma/oma`, out = join(work, 'on a runner'), theirs = '\0/Users/runner/.cargo/registry/src/x.rs\0', tool = join(out, 'uv'), plain = join(out, 'rg');
  mkdirSync(out);
  writeFileSync(tool, theirs);
  writeFileSync(plain, '\0/Users/runners/x\0');
  assert.deepEqual(ownFolders(checkout, home, [plain, tool]), [checkout]);
  assert.deepEqual(ownFolders(checkout, home, [plain]), [checkout, home]);
  const own = ownFolders(checkout, home, [tool]);
  writeFileSync(join(out, 'manual.txt'), `${home}/x ${checkout}/oma-desktop ${checkout}-b/x`);
  assert.deepEqual(await forgetBuildFolders(out, own), []);
  assert.equal(readFileSync(tool, 'utf8'), theirs);
  assert.equal(readFileSync(join(out, 'manual.txt'), 'utf8'), `${home}/x /build/oma-desktop ${checkout}-b/x`);
  writeFileSync(join(out, 'leak.bin'), `\0${checkout}/oma-desktop/packaging/build\0`);
  await assert.rejects(forgetBuildFolders(out, own), error => /name \/Users\/runner\/work\/oma\/oma:/.test(error.message) && /leak\.bin/.test(error.message) && !/on a runner\/uv/.test(error.message));
});

test('a checkout outside the home folder is found as well', mac, async () => {
  const out = join(work, 'outside'), folders = ['/Users/ann', '/Volumes/dev/oma'], file = join(out, 'a.txt');
  mkdirSync(out);
  writeFileSync(file, '/Volumes/dev/oma/build/source /Users/ann/x /Volumes/dev/other');
  await forgetBuildFolders(out, folders);
  assert.equal(readFileSync(file, 'utf8'), '/build/build/source /build/x /Volumes/dev/other');
  writeFileSync(join(out, 'leak.bin'), '\0/Volumes/dev/oma/x\0');
  await assert.rejects(forgetBuildFolders(out, folders), /leak\.bin/);
});

test('a program that names the build folder is signed again, and the build says which', mac, async () => {
  const home = join(work, 'a home'), out = join(work, 'compiled');
  for (const folder of [home, out]) mkdirSync(folder);
  writeFileSync(join(home, 'a.c'), 'int main(void) { return 0; }');
  execFileSync('/usr/bin/cc', ['-g', '-c', join(home, 'a.c'), '-o', join(home, 'a.o')]);
  execFileSync('/usr/bin/cc', ['-g', join(home, 'a.o'), '-o', join(out, 'program')]); // its notes for a debugger name a.o
  copyFileSync('/bin/ls', join(out, 'ls'));
  writeFileSync(join(out, 'text'), `${home}/a`);
  assert.ok(readFileSync(join(out, 'program')).includes(home));
  assert.deepEqual(await forgetBuildFolders(out, [home]), ['program']);
  assert.ok(!readFileSync(join(out, 'program')).includes(home));
  assert.deepEqual((await audit(out)).found.map(({ file, signature }) => [file, signature]).sort(), [['ls', 'verifies'], ['program', 'verifies']]);
});

test('a version line in another form is an error that names the file and the revision', () => {
  assert.equal(versionIn('name: oma\nversion: "1.20.3"\n', 'abc'), '1.20.3');
  for (const line of ["version: '1.2.3'", 'version: 1.2.3', 'version: "1.2.3-rc.1"', 'other: "1.2.3"', '']) assert.throws(() => versionIn(line, 'abc'), /oma\/versions\.yaml of abc has no line like: version: "1\.2\.3"/, line);
});

test('a render that made no real video says so', () => {
  const picture = { codec_name: 'h264', width: 960, height: 540, nb_frames: '90' };
  assert.deepEqual(videoIn(JSON.stringify({ streams: [{ codec_name: 'aac' }, picture], format: { duration: '3.000000' } })), { ...picture, seconds: 3 });
  for (const facts of [{}, { streams: [] }, { streams: [picture] }, { streams: [picture], format: {} }, { streams: [], format: { duration: '3.0' } }, { streams: [picture], format: { duration: '0.1' } }]) assert.throws(() => videoIn(JSON.stringify(facts)), /This is not a video: \{/);
});

test('a film or a range that the shell would read as more is refused', async () => {
  for (const film of ['a b', 'a;id', '$(id)', "a'b", '']) await assert.rejects(renderInSession({ film }), /--film is the name/, film);
  for (const range of ['0-89 --out x', '0', '0-8;id']) await assert.rejects(renderInSession({ range }), /--range/, range);
});

test('a check that can\'t go on says how many passed and where its files are', mac, () => {
  const payload = join(work, 'broken payload');
  for (const name of ['agent', 'start']) mkdirSync(join(payload, name), { recursive: true });
  writeFileSync(join(payload, 'payload.json'), JSON.stringify({ firstStart: {} }));
  writeFileSync(join(payload, 'agent', 'manifest.json'), JSON.stringify({ runtime: {} }));
  writeFileSync(join(payload, 'start', 'first-start.mjs'), 'export async function prepare() { throw new Error("no network"); }');
  writeFileSync(join(work, 'no.dmg'), 'no DMG');
  for (const [check, args, says] of [['check.mjs', [payload], /^0 of 2 passed$/m], ['check-render.mjs', [payload, '--data', join(work, 'no browsers')], /^/], ['check-dmg.mjs', [join(work, 'no.dmg')], /^/]]) {
    const { status, stdout } = spawnSync(process.execPath, [join(here, 'src', check), ...args], { encoding: 'utf8' }), left = /^Left for a look: (\/private\/tmp\/oma-[a-z]+-\w+)$/m.exec(stdout)?.[1];
    assert.equal(status, 1, check);
    assert.match(stdout, says, check);
    assert.ok(left && existsSync(left), `${check} doesn't say where its files are:\n${stdout}`);
    rmSync(left, { recursive: true });
  }
});

test('the check takes the DMG that was just built, or none', async () => {
  const build = join(work, 'build'), dist = join(build, 'dist'), names = ['OMA-0.10.0-arm64.dmg', 'OMA-0.9.0-arm64.dmg'];
  mkdirSync(dist, { recursive: true });
  await assert.rejects(builtDmg(build), /no finished DMG.*npm run build/s);
  for (const name of names) writeFileSync(join(dist, name), name);
  await assert.rejects(builtDmg(build), /no finished DMG/, 'an older one, after a build that failed');
  for (const name of names) {
    await noteBuilt(build, join(dist, name), 'a revision');
    assert.equal(await builtDmg(build), join(dist, name));
  }
  writeFileSync(join(dist, names[1]), 'changed');
  await assert.rejects(builtDmg(build), /isn't the one/);
  forgetBuilt(build); // what a new build does first
  await assert.rejects(builtDmg(build), /no finished DMG/);
});

test('a test build names its keys from the home folder, and no other build does', () => {
  const home = join(work, 'ann'), keys = join(home, '.config', 'oma', 'keys.json');
  mkdirSync(dirname(keys), { recursive: true });
  writeFileSync(keys, '{}', { mode: 0o600 });
  for (const path of [keys, '~/.config/oma/keys.json', '.config/oma/keys.json']) assert.equal(testKeysFile(path, home), '.config/oma/keys.json');
  for (const path of ['~/.config/oma/key.json', './keys.json', '~/.config/oma']) assert.throws(() => testKeysFile(path, home), /there is no file .*ann\//, path);
  chmodSync(keys, 0o644);
  assert.throws(() => testKeysFile(keys, home), /others can read .*chmod 600/);
  for (const path of ['/etc/keys.json', '../bob/keys.json', '/home/ann', '/home/anna/keys.json', '~', '~/', '~bob/keys.json', '~bob']) assert.throws(() => testKeysFile(path, '/home/ann'), /home folder/);
  const code = `const c = require('./electron-builder.config.cjs'); console.log(JSON.stringify([c.extraMetadata, c.artifactName]))`;
  const app = mkdtempSync(join(work, 'app-'));
  writeFileSync(join(app, 'package.json'), JSON.stringify({ devDependencies: { electron: '1.0.0' } }));
  const settings = keys => JSON.parse(execFileSync(process.execPath, ['-e', code], { cwd: here, encoding: 'utf8',
    env: { ...process.env, OMA_DESKTOP_APP: app, OMA_DESKTOP_VERSION: '1.2.3', OMA_DESKTOP_TEST_KEYS: keys } }));
  assert.deepEqual(settings(''), [{ version: '1.2.3' }, 'Open-Marketing-Agency-${version}-${arch}.${ext}']);
  assert.deepEqual(settings('.config/oma/keys.json'), [{ version: '1.2.3', testKeysFile: '.config/oma/keys.json' }, 'Open-Marketing-Agency-${version}-${arch}-test.${ext}']);
});

test('a child that a signal ended counts as finished', { timeout: 20_000 }, async () => {
  const start = code => spawn(process.execPath, ['-e', code], { stdio: ['pipe', 'pipe', 'inherit'] });
  const within = (promise, ms) => { let timer; return Promise.race([promise.then(() => 'ended'), new Promise(done => { timer = setTimeout(done, ms, 'waits for ever'); })]).finally(() => clearTimeout(timer)); };
  const crashed = start('process.abort()'); // it ends itself with a signal
  crashed.stdout.resume();
  await once(crashed, 'close');
  assert.equal(crashed.exitCode, null);
  assert.equal(await within(endChild(crashed), 2000), 'ended');

  const good = start('process.stdin.resume(); console.log("up")');
  await once(good.stdout, 'data');
  assert.equal(await within(endChild(good), 5000), 'ended');
  assert.equal(good.exitCode, 0);

  const deaf = start('console.log("up"); setInterval(() => {}, 1000)');
  await once(deaf.stdout, 'data');
  assert.equal(await within(endChild(deaf, 200), 5000), 'ended');
  assert.equal(deaf.signalCode, 'SIGKILL');
});

test('a file of the revision that is missing or different in the app is found', () => {
  const folder = join(work, 'part'), listing = ['part/a.mjs', 'part/preload/b.cjs', 'partner/c.py'].map(path => `100644 blob ce013625030ba8dba906f756967f9e9ca394464a\t${path}\0`).join('');
  mkdirSync(join(folder, 'preload'), { recursive: true });
  writeFileSync(join(folder, 'a.mjs'), 'hello\n'); // git's own number for these bytes is above
  assert.deepEqual(differences(listing, 'part', folder), ['part/preload/b.cjs is missing']);
  writeFileSync(join(folder, 'preload', 'b.cjs'), 'hello');
  assert.deepEqual(differences(listing, 'part', folder), ['part/preload/b.cjs is another one']);
  writeFileSync(join(folder, 'preload', 'b.cjs'), 'hello\n');
  assert.deepEqual(differences(listing, 'part', folder), []);
});

/** A small repository with one commit. `git` runs in it. */
function repository(name, write) {
  const folder = join(work, name), git = (...args) => execFileSync('git', ['-c', 'user.name=Test', '-c', 'user.email=test@example.com', '-c', 'commit.gpgsign=false', ...args], { cwd: folder, encoding: 'utf8' });
  mkdirSync(folder);
  git('init', '-q');
  write(folder);
  git('add', '-A');
  git('commit', '-qm', 'one');
  return { folder, git };
}

test('a script that lost its executable bit is found', () => {
  const { folder, git } = repository('scripts that run', folder => {
    mkdirSync(join(folder, 'bin'));
    writeFileSync(join(folder, 'bin', 'tool'), '#!/bin/sh\n');
    chmodSync(join(folder, 'bin', 'tool'), 0o755);
    writeFileSync(join(folder, 'bin', 'text'), 'text');
  });
  const listing = git('ls-tree', '-r', '-z', '--full-tree', 'HEAD', 'bin'), bin = join(folder, 'bin');
  assert.deepEqual(differences(listing, 'bin', bin), []);
  chmodSync(join(bin, 'tool'), 0o644);
  assert.deepEqual(differences(listing, 'bin', bin), ["bin/tool can't run: it isn't executable"]);
});

test('links and names with other letters are compared too, as git has them', () => {
  const { folder, git } = repository('links', folder => {
    mkdirSync(join(folder, 'part'));
    writeFileSync(join(folder, 'part', 'caf\u00e9.txt'), 'coffee');
    symlinkSync('caf\u00e9.txt', join(folder, 'part', 'link'));
    symlinkSync('nowhere', join(folder, 'part', 'open'));
  });
  const listing = git('ls-tree', '-r', '-z', '--full-tree', 'HEAD', 'part'), part = join(folder, 'part');
  assert.deepEqual(differences(listing, 'part', part), []);
  writeFileSync(join(part, 'caf\u00e9.txt'), 'tea');
  rmSync(join(part, 'link'));
  symlinkSync('elsewhere', join(part, 'link'));
  rmSync(join(part, 'open'));
  writeFileSync(join(part, 'open'), 'nowhere'); // the same bytes, but no link
  assert.deepEqual(differences(listing, 'part', part), ['part/caf\u00e9.txt is another one', 'part/link is another one', 'part/open is another one']);
  rmSync(join(part, 'link'));
  assert.ok(differences(listing, 'part', part).includes('part/link is missing'));
});

test('the build sees each file of its own folder that is not the one of the revision', async () => {
  const { folder, git } = repository('scripts', folder => {
    mkdirSync(join(folder, 'packaging', 'src'), { recursive: true });
    for (const name of ['pins.json', 'src/first-start.mjs', '../app.ts']) writeFileSync(join(folder, 'packaging', name), 'one');
    writeFileSync(join(folder, 'packaging', '.gitignore'), 'build/\n');
  }), here = join(folder, 'packaging'), first = git('rev-parse', 'HEAD').trim();
  mkdirSync(join(here, 'build'));
  writeFileSync(join(here, 'build', 'OMA.dmg'), '');
  writeFileSync(join(folder, 'app.ts'), 'two'); // not in this folder: the build has its own copy of it
  assert.deepEqual(await otherFiles(here, first), []);
  writeFileSync(join(here, 'src', 'first-start.mjs'), 'two');
  writeFileSync(join(here, 'src', 'new.mjs'), '');
  assert.deepEqual(await otherFiles(here, first), ['src/first-start.mjs', 'src/new.mjs']);
  git('add', '-A');
  assert.deepEqual(await otherFiles(here, first), ['src/first-start.mjs', 'src/new.mjs']);
  git('commit', '-qm', 'two');
  assert.deepEqual(await otherFiles(here, 'HEAD'), []);
  assert.deepEqual(await otherFiles(here, first), ['src/first-start.mjs', 'src/new.mjs']); // an older --source
  git('commit', '-q', '--allow-empty', '-m', 'a join with the same folder');
  assert.deepEqual(await otherFiles(here, 'HEAD'), []);
});

test('a revision without all parts of the app is named with what it lacks', async () => {
  const { folder } = repository('parts', folder => {
    mkdirSync(join(folder, 'oma-desktop', 'packaging'), { recursive: true });
    for (const name of ['package.json', 'packaging/pins.json']) writeFileSync(join(folder, 'oma-desktop', name), '');
  }), here = join(folder, 'oma-desktop', 'packaging');
  assert.deepEqual(await missingFrom(here, 'HEAD', ['oma-desktop/package.json', 'oma-desktop/packaging']), []);
  assert.deepEqual(await missingFrom(here, 'HEAD', ['oma-desktop/package.json', 'oma/images/session', 'oma-cli']), ['oma/images/session', 'oma-cli']);
});

test('a download that a start wanted is seen, also when it goes on without', async () => {
  const real = globalThis.fetch;
  await withoutDownloads(async () => {});
  await assert.rejects(withoutDownloads(() => fetch('https://example.com/blocker').catch(() => {})), /It wanted to download https:\/\/example\.com\/blocker/);
  await assert.rejects(withoutDownloads(async () => { throw new Error('another'); }), /another/);
  assert.equal(globalThis.fetch, real);
});

test('the ports for a check are free and all different', async () => {
  const ports = await freePorts(50);
  assert.equal(new Set(ports).size, 50);
  const server = createServer().listen(ports[0], '127.0.0.1');
  await once(server, 'listening');
  server.close();
});

test('a program that agents\' commands need and don\'t get is an error', () => {
  const folders = ['one', join('two', 'bin'), 'three'].map(name => join(work, 'tools', name));
  for (const folder of folders) mkdirSync(folder, { recursive: true });
  const [chromium, git, ffprobe] = [join(folders[0], 'chrome-headless-shell'), join(folders[1], 'git'), join(folders[2], 'ffprobe')];
  writeFileSync(chromium, '', { mode: 0o755 });
  writeFileSync(git, '', { mode: 0o755 });
  const list = [folders[0], join(work, 'tools', 'two'), folders[2]].join(':');
  assert.throws(() => findTools(list), /has no ffprobe/);
  writeFileSync(ffprobe, '', { mode: 0o644 });
  assert.throws(() => findTools(list), /EACCES/);
  chmodSync(ffprobe, 0o755);
  assert.deepEqual(findTools(list), { 'chrome-headless-shell': chromium, git, ffprobe });
});

test('what wanted a developer tool of Apple is read from the log of macOS', () => {
  const log = `Timestamp               Ty Process[PID:TID]
2026-01-01 10:00:00.000 E  kernel[0:1] (Sandbox) Sandbox: python3.14(101) deny(1) process-exec* /usr/bin/git
oma-clean-mac-1
2026-01-01 10:00:01.000 E  kernel[0:1] (Sandbox) Sandbox: python3.14(102) deny(1) process-exec* /usr/bin/git
oma-clean-mac-1
2026-01-01 10:00:02.000 E  kernel[0:1] (Sandbox) Sandbox: sh(103) deny(1) process-exec* /usr/bin/make
oma-clean-mac-2
2026-01-01 10:00:03.000 Df log[104:1] [com.apple.log:] log run noninteractively, args: 'eventMessage CONTAINS "oma-clean-mac-1"'
`;
  assert.deepEqual(refusals(log, 'oma-clean-mac-1'), ['python3.14 wanted /usr/bin/git']);
  assert.deepEqual(refusals(log, 'oma-clean-mac-3'), []);
});

test('a program that is held back is named after a time limit, and the others are still tried', { timeout: 20_000 }, async () => {
  const programs = { good: ['/usr/bin/true', '--version'], stuck: ['/bin/sleep', '30'], bad: ['/usr/bin/false', '--version'], none: [join(work, 'nothing'), '--version'] };
  await assert.rejects(startEach(programs, { home: work, ms: 400 }), error => /stuck was held back/.test(error.message) && /bad ended with 1/.test(error.message) && /none .*ENOENT/.test(error.message) && !/good/.test(error.message));
  assert.deepEqual(await startEach({ good: programs.good }, { home: work }), ['good']);
});

test('a program with a changed byte can\'t be in the app', mac, async () => {
  const folder = join(work, 'programs'), program = join(folder, 'program');
  mkdirSync(folder);
  copyFileSync('/bin/ls', program);
  writeFileSync(join(folder, 'text'), 'no program');
  assert.deepEqual((await audit(folder)).problems, []);
  const bytes = readFileSync(program), text = bytes.lastIndexOf('usage:');
  bytes[text] ^= 1;
  writeFileSync(program, bytes);
  const { found, problems } = await audit(folder);
  assert.deepEqual(found.map(({ file }) => file), ['program']);
  assert.deepEqual(problems, ['program: its signature is broken']);
});

test('a service without the desktop settings is found', () => {
  const dir = '/a folder/.oma/desktop', all = `OMA_DESKTOP=1 OMA_DESKTOP_STATE_DIR=${dir} PATH=/usr/bin`;
  const gateway = { command: 'python hermes gateway run', environment: all }, broker = { command: 'python hermes --run-module hermes_cli.oma_broker serve', environment: all };
  assert.deepEqual(faults([gateway, broker], dir), []);
  assert.deepEqual(faults([gateway], dir), ["the broker doesn't run"]);
  assert.deepEqual(faults([gateway, { ...broker, environment: 'OMA_DESKTOP=1' }], dir), [`the broker has no OMA_DESKTOP_STATE_DIR=${dir}`]);
  assert.deepEqual(faults([{ ...gateway, environment: `OMA_DESKTOP=10 OMA_DESKTOP_STATE_DIR=${dir}` }, broker], dir), ['the gateway has no OMA_DESKTOP=1']);

});

// `ps` can't start inside a sandbox, so a sandboxed test run leaves this one out.
const canLook = process.platform === 'darwin' && spawnSync('/bin/ps', ['-o', 'pid=', '-p', String(process.pid)]).status === 0;
test('the settings of a program that runs are read', { skip: !canLook, timeout: 20_000 }, async () => {
  const dir = '/a folder/.oma/desktop';
  const child = spawn(process.execPath, ['-e', 'process.stdin.resume(); console.log("up")', 'gateway', 'run'], { env: { OMA_DESKTOP: '1', OMA_DESKTOP_STATE_DIR: dir }, stdio: ['pipe', 'pipe', 'inherit'] });
  const ended = once(child, 'close');
  try {
    await once(child.stdout, 'data');
    assert.deepEqual(faults(servicesOf(process.pid), dir), ["the broker doesn't run"]);
  } finally {
    child.stdin.end(); // it ends when its input does
    await ended;
  }
  assert.deepEqual(servicesOf(999_999_999), []);
});

test('a program that runs on after OMA stopped is found, and only looked at', { skip: !canLook, timeout: 20_000 }, async () => {
  const folder = join(work, 'OMA Data');
  const child = spawn(process.execPath, ['-e', 'process.stdin.resume(); console.log("up")'], { env: { HOME: join(folder, 'home') }, stdio: ['pipe', 'pipe', 'inherit'] });
  const ended = once(child, 'close');
  try {
    await once(child.stdout, 'data');
    await assert.rejects(untilGone(folder, 0.5), /Still running/);
    assert.equal(child.exitCode ?? child.signalCode, null);
    setTimeout(() => child.stdin.end(), 300);
    assert.match(await untilGone(folder, 10), /^1 of its programs ran on for/);
  } finally {
    child.stdin.end();
    await ended;
  }
  assert.equal(await untilGone(folder), 'nothing of it ran on');
});

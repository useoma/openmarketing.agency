/**
 * The payload of the Windows app (payload.mjs has the Mac's): everything OMA needs beside the app's own code. There are no links in it, because
 * a package for the Store can't have any. WINDOWS.md says what the Mac's payload has more.
 */
import { closeSync, copyFileSync, existsSync, linkSync, mkdirSync, openSync, readFileSync, readSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

import { download, unpack } from './files.mjs';
import { compiled, nameRevision, putConsole } from './payload.mjs';

const here = dirname(dirname(fileURLToPath(import.meta.url)));
const json = file => JSON.parse(readFileSync(file, 'utf8'));
const slashes = path => path.replaceAll('\\', '/');

/** Tools of the agent that the app doesn't use: computer use, local models, and a full Chromium, which is Google's to give. */
const LEFT_OUT = /^(cua-driver|llamacpp-|chromium$)/;
/** What Windows takes for a path without the setting for longer ones, less the longest folder that OMA's copies of the agent and the Console are
 * in: C:\Users\<20 letters>\.oma-desktop\.oma\agent-runtime\releases\<16 letters>\ */
export const LONGEST = 259 - 85;

/** The same files under a second name: takes no space and a few seconds. So a file in `to` is replaced, never written into. */
export function linkTree(from, to) {
  mkdirSync(to, { recursive: true });
  for (const entry of readdirSync(from, { withFileTypes: true })) {
    if (entry.isDirectory()) linkTree(join(from, entry.name), join(to, entry.name));
    else if (entry.isFile()) linkSync(join(from, entry.name), join(to, entry.name));
    else throw new Error(`${join(from, entry.name)} is a link. A package for the Store can't have one.`);
  }
}
const remove = (...paths) => paths.forEach(path => rmSync(path, { recursive: true, force: true }));
function replaceFile(file, text) { remove(file); writeFileSync(file, text); }

/** Where there is a link, the copy has the files themselves. cpSync has an option for that, but follows only some links. */
export function copyWithoutLinks(from, to) {
  if (!statSync(from).isDirectory()) { copyFileSync(from, to); return; }
  mkdirSync(to, { recursive: true });
  for (const name of readdirSync(from)) copyWithoutLinks(join(from, name), join(to, name));
}

/** The folders with a tool's programs, in the folder of the tools. The agent's list names none for a tool whose programs are in its own folder. */
export const programFolders = ({ entry, env }) => (env.PATH ?? [`{{store}}/${entry}`]).map(path => slashes(path).replace('{{store}}/', ''));

function putAgent(out, built, revision) {
  const agent = join(out, 'agent');
  linkTree(built, agent);
  const { runtime } = json(join(agent, 'manifest.json')), tools = join(agent, runtime.toolsDir), factsFile = join(tools, 'facts.json'), facts = json(factsFile);
  for (const file of ['manifest.json', 'oma-source-revision']) { const text = readFileSync(join(agent, file)); replaceFile(join(agent, file), text); }
  nameRevision(agent, revision);
  for (const [name, { entry }] of Object.entries(facts.packages)) if (LEFT_OUT.test(name)) { remove(join(tools, entry)); delete facts.packages[name]; }
  replaceFile(factsFile, JSON.stringify(facts, null, 2));
  // 900 MB that only save a download, when a plugin of the agent wants Python packages of its own. The copy in the data folder would need it again.
  remove(join(agent, 'uv-cache.hpkg'));
  // Nothing reads these either: the agent's launcher keeps its compiled files in the data folder. They also name the folders of whoever built the app.
  remove(...compiled(agent));
  const folder = name => join(tools, facts.packages[name].entry);
  remove(join(folder('ffmpeg'), 'doc'), join(folder('ffmpeg'), 'bin', 'ffplay.exe'));
  const programs = name => programFolders(facts.packages[name]).map(path => slashes(relative(out, join(tools, path))));
  return { runtime, folder, programs };
}

/** Whether `file` has one of the `names` in it, as Windows or a program writes them. Read in parts: some files have hundreds of megabytes. */
function hasAny(file, names) {
  const fd = openSync(file, 'r'), part = Buffer.alloc(4 * 1024 * 1024), keep = Math.max(...names.map(name => name.length));
  try {
    for (let have = 0, got; (got = readSync(fd, part, have, part.length - have, null)) > 0;) {
      const seen = part.subarray(0, have + got);
      if (names.some(name => seen.includes(name))) return true;
      have = Math.min(keep, seen.length);
      seen.copy(part, 0, seen.length - have);
    }
    return false;
  } finally { closeSync(fd); }
}

/** The ways in which a file may name a folder of the computer that builds. */
export const spellings = folder => [...new Set([folder, slashes(folder), folder.replaceAll('\\', '\\\\')])];

/** The app goes to other people, so its texts name no folder of whoever built it. Returns the programs that still do: their makers' tools wrote that. */
export function forgetWindowsFolders(out, folders) {
  const names = folders.toSorted((a, b) => b.length - a.length).flatMap(spellings), bytes = names.flatMap(name => [Buffer.from(name), Buffer.from(name, 'utf16le')]), left = [];
  const other = name => /[\\/]$/.test(name) ? 'C:/build/' : 'C:/build';
  for (const entry of readdirSync(out, { recursive: true, withFileTypes: true })) {
    const file = join(entry.parentPath, entry.name);
    if (!entry.isFile() || !hasAny(file, bytes)) continue;
    const text = readFileSync(file);
    if (text.includes(0)) { left.push(slashes(relative(out, file))); continue; }
    replaceFile(file, Buffer.from(names.reduce((all, name) => all.replaceAll(Buffer.from(name).toString('latin1'), other(name)), text.toString('latin1')), 'latin1'));
  }
  return left;
}

/** Of the parts that OMA copies into its data folder, the files whose path is too long there. */
export const tooLong = (out, parts) => parts.flatMap(part => readdirSync(join(out, part), { recursive: true })
  .filter(path => path.length > LONGEST && statSync(join(out, part, path)).isFile()).map(path => `${part}/${slashes(path)}`));

const SESSION_PARTS = 'desktop';

/** `source` is the source tree after its parts were built (build.mjs), `agent` what windows-agent.mjs made. */
export async function buildWindowsPayload({ source, revision, agent, out, cache, own, say }) {
  remove(out);
  mkdirSync(cache, { recursive: true });
  say('The agent and its tools');
  const { runtime, folder, programs } = putAgent(out, agent, revision);
  say('The Console and the helper');
  putConsole(out, join(source, 'oma-console'), copyWithoutLinks);
  linkTree(join(source, 'oma-desktop', 'resources', 'helper'), join(out, 'helper'));

  const pins = json(join(here, 'pins.json'));
  say('PowerShell, for the commands of agents');
  // All that a session needs goes with the agent, which OMA copies into its data folder. Windows lets only the package's own programs
  // run what is in the package, and the agent's programs, which run from the copy, are none of them.
  const parts = join(out, 'agent', SESSION_PARTS);
  await unpack(await download(pins.powershell, join(cache, 'powershell.zip')), join(parts, 'powershell'));
  // What a session finds beside its tools: the clients of OMA's broker.
  for (const name of ['bin', 'lib']) copyWithoutLinks(join(source, 'oma', 'images', 'session', name), join(parts, 'session', name));
  remove(...compiled(join(parts, 'session')));

  mkdirSync(join(parts, 'ca'));
  copyFileSync(join(out, 'agent', runtime.sitePackages, 'certifi', 'cacert.pem'), join(parts, 'ca', 'cacert.pem'));
  mkdirSync(join(out, 'licenses'));
  copyFileSync(join(here, 'NOTICES.md'), join(out, 'licenses', 'NOTICES.md'));
  for (const name of Object.keys(pins).filter(name => name.startsWith('license-'))) copyFileSync(await download(pins[name], join(cache, `${name}.txt`)), join(out, 'licenses', `${name.slice('license-'.length)}.txt`));
  for (const [name, file] of Object.entries({ oma: join(source, 'LICENSE'), 'hermes-agent': join(out, 'agent', 'notices', 'HERMES-LICENSE'), node: join(folder('node'), 'LICENSE'),
    powershell: join(parts, 'powershell', 'LICENSE.txt') })) {
    copyFileSync(file, join(out, 'licenses', `${name}.txt`));
  }

  const path = ['node', 'npm', 'git', 'ffmpeg', 'uv', 'ripgrep', 'gh'].flatMap(programs), node = path.map(folder => `${folder}/node.exe`).find(file => existsSync(join(out, file)));
  if (!node) throw new Error('The agent has no Node.');
  writeFileSync(join(out, 'payload.json'), `${JSON.stringify({ schema: 1, revision, agent: 'agent', console: 'console', node, path, ca: `agent/${SESSION_PARTS}/ca/cacert.pem`,
    shell: `agent/${SESSION_PARTS}/powershell/pwsh.exe`, sessionFiles: `agent/${SESSION_PARTS}/session` }, null, 2)}\n`);
  const named = forgetWindowsFolders(out, own), long = tooLong(out, ['agent', 'console']);
  if (named.length) throw new Error(`These files name ${own.join(' or ')}:\n${named.join('\n')}`);
  if (long.length) throw new Error(`These paths are too long for Windows once OMA has copied them (${LONGEST} letters at most):\n${long.join('\n')}`);
}

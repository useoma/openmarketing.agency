/**
 * What the build put beside the app (`payload.json` lists it), and OMA's own copy of the two parts that write beside their
 * programs while they run: the agent and the Console. Nothing may write inside a signed app. On a Mac's disk a copy shares the
 * original's space, so it takes seconds. On Windows it takes minutes at the first start of a version.
 */
import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { constants, existsSync, readFileSync } from 'node:fs';
import { cp, mkdir, rename, rm } from 'node:fs/promises';
import { delimiter, join, sep } from 'node:path';
import { setTimeout as wait } from 'node:timers/promises';
import { pathToFileURL } from 'node:url';
import { readJson } from '../shared/files';
import type { Layout } from '../shared/layout';
import { systemPath } from '../shared/system-env';

/** Paths in the payload. A development payload (scripts/stage.mjs) has only the first three. */
type Listed = { agent: string; console: string; node: string;
  /** The folders of the agents' tools. On a Mac one folder has links to all of them. */
  path?: string | string[]; sandboxRuntime?: string; ca?: string;
  /** PowerShell, which agents' commands run in on Windows. */
  shell?: string;
  /** What a session of an agent finds beside its tools, and folders with more programs for it. */
  sessionFiles?: string; tools?: string[];
  /** The agents' browser: its starter and its server. */
  browser?: string; camofox?: string };
export type Payload = { root: string; helper: string; path?: string } & Omit<Listed, 'path'>;

/** `start/first-start.mjs` of the packaging part: it downloads the browsers and says which settings OMA's processes need. */
type Prepare = (options: { payload: string; data: string; onProgress(progress: { step: string; done: number }): void; signal: AbortSignal }) =>
  Promise<{ env: Record<string, string> }>;

export function openPayload(root: string): Payload {
  const listed = readJson<Partial<Listed>>(join(root, 'payload.json'), {});
  if (!listed.agent || !listed.console || !listed.node) throw new Error(`There is no payload in ${root}.`);
  const at = (path?: string) => path && join(root, path);
  return { root, agent: join(root, listed.agent), console: join(root, listed.console), node: join(root, listed.node),
    path: listed.path && [listed.path].flat().map(folder => join(root, folder)).join(delimiter), sandboxRuntime: at(listed.sandboxRuntime), shell: at(listed.shell), ca: at(listed.ca), sessionFiles: at(listed.sessionFiles),
    tools: listed.tools?.map(folder => join(root, folder)), browser: at(listed.browser), camofox: at(listed.camofox),
    helper: join(root, 'helper', process.platform === 'win32' ? 'oma-helper.exe' : 'oma-helper') };
}

export function versionOf({ agent, console }: Payload) {
  const hash = createHash('sha256');
  for (const path of [join(agent, 'manifest.json'), join(agent, 'oma-source-revision'), join(console, '.next', 'BUILD_ID')]) {
    hash.update(readFileSync(path)).update('\0');
  }
  return hash.digest('hex').slice(0, 16);
}

/** On Windows a virus scanner still has some of the new files open for a while, and then their folder can't get its name. */
async function again(action: () => Promise<void>, left: number): Promise<void> {
  try { await action(); } catch (error) {
    if (!left || !['EPERM', 'EACCES', 'EBUSY'].includes((error as NodeJS.ErrnoException).code ?? '')) throw error;
    await wait(500);
    await again(action, left - 1);
  }
}

/**
 * A virus scanner looks at each new file on Windows, so one after the other, as `cp` does it, 50,000 of them take a quarter of an hour.
 * The system's own tool makes 16 at once. Below 8 its codes only say what it did.
 */
const copyOnWindows = (from: string, to: string, signal: AbortSignal) => new Promise<void>((resolve, reject) => {
  execFile(join(systemPath()[0], 'robocopy.exe'), [from, to, '/E', '/MT:16', '/SL', '/COPY:DAT', '/DCOPY:DAT', '/R:5', '/W:1', '/NFL', '/NDL', '/NJH', '/NP'],
    { signal, windowsHide: true, maxBuffer: 1 << 24 }, (error, text) => {
      if (error && !(typeof error.code === 'number' && error.code < 8)) reject(signal.aborted ? error : new Error(`The copy of ${from} failed: ${text.trim().slice(-600) || error.message}`));
      else resolve();
    });
});

async function copyOnce(from: string, to: string, signal: AbortSignal) {
  if (existsSync(to)) return;
  const half = `${to}.new`; // A copy that a crash cut off is made again.
  await rm(half, { recursive: true, force: true });
  if (process.platform === 'win32') await copyOnWindows(from, half, signal);
  else await cp(from, half, { recursive: true, verbatimSymlinks: true, mode: constants.COPYFILE_FICLONE });
  await again(() => rename(half, to), process.platform === 'win32' ? 40 : 0);
}

const agentCopy = (payload: Payload, at: Layout) => join(at.agentReleases, versionOf(payload));

/**
 * The payload as the agent finds it in its copy, for a system that lets only the app's own programs run what is in the app. Windows
 * does that with a package from the Store, and the agent's programs don't count as the app's, as they run from the copy.
 */
export function inAgentCopy(payload: Payload, at: Layout): Payload {
  const copy = agentCopy(payload, at), moved = (path: string) => path.startsWith(payload.agent + sep) ? join(copy, path.slice(payload.agent.length)) : path;
  const { path, node, shell, ca, sessionFiles, tools } = payload;
  return { ...payload, node: moved(node), path: path?.split(delimiter).map(moved).join(delimiter), shell: shell && moved(shell), ca: ca && moved(ca),
    sessionFiles: sessionFiles && moved(sessionFiles), tools: tools?.map(moved) };
}

/** `signal`: OMA quits. On Windows the copies then stop. */
export async function installCopies(payload: Payload, at: Layout, signal: AbortSignal) {
  const agentDir = agentCopy(payload, at), consoleDir = join(at.consoleReleases, versionOf(payload));
  for (const folder of [at.agentReleases, at.consoleReleases]) await mkdir(folder, { recursive: true, mode: 0o700 });
  await Promise.all([copyOnce(payload.agent, agentDir, signal), copyOnce(payload.console, consoleDir, signal)]);
  return { agentDir, consoleDir };
}

/** The settings the payload's programs need. Without the packaging part's step, only the tools and the system's programs. */
export async function payloadSettings(payload: Payload, dir: string, signal: AbortSignal, onProgress: (done: number) => void): Promise<Record<string, string>> {
  const step = join(payload.root, 'start', 'first-start.mjs');
  const settings: Record<string, string> = {
    PATH: [payload.path ?? join(payload.node, '..'), ...systemPath()].join(delimiter),
    ...(payload.ca && { OMA_DESKTOP_CA_FILE: payload.ca }),
    ...(payload.sessionFiles && { OMA_DESKTOP_SESSION_FILES: payload.sessionFiles }),
    ...(payload.tools && { OMA_DESKTOP_TOOLS: payload.tools.join(delimiter) }),
    ...(payload.camofox && { OMA_DESKTOP_CAMOFOX: payload.camofox }),
  };
  if (!existsSync(step)) return settings;
  const { prepare } = await import(pathToFileURL(step).href) as { prepare: Prepare };
  return { ...settings, ...(await prepare({ payload: payload.root, data: dir, signal, onProgress: ({ done }) => onProgress(done) })).env };
}

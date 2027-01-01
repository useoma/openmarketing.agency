/**
 * Runs the agent and the Console of OMA Desktop, without Docker. It is one compiled program beside the app, and most of it is
 * the server version's own code: `oma-cli`'s native agent, supervisor and sandbox files. The one thing that they have for this app is
 * the agent's `environment` option.
 *
 * The app writes a StartRequest and later `{"do":"stop"}`. When the app is gone, even after a crash, stdin ends and
 * everything stops too.
 */
import { createHash, randomUUID } from 'node:crypto';
import { chmodSync, chownSync, existsSync, lstatSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { createForegroundSupervisor, type ForegroundCommand } from '../../oma-cli/src/foreground-supervisor';
import { nativeAgent, nativeCallerIdentity, type SupervisedService } from '../../oma-cli/src/native-agent';
import { prepareSandbox, type SandboxRuntime } from '../../oma-cli/src/sandbox-runtime';
import { onWindows } from '../../oma-cli/src/file-access';
import { batteryPercent } from '../../oma-cli/src/windows';
import { stopLeftovers } from '../src/platform/processes';
import { again } from '../src/shared/again';
import { consoleCommand, consoleEnv, consoleUrl } from '../src/shared/console-env';
import { fullDiskCode } from '../src/shared/disk';
import { readJson, writeJson } from '../src/shared/files';
import { installName, layout, markName, processMark } from '../src/shared/layout';
import { forgetOldCopies } from '../src/shared/old-copies';
import { lineReader, type Command, type HelperEvent, type StartRequest } from '../src/shared/protocol';
import { markUsageData } from './analytics';
import { browserPart, limitsPart } from './extra-parts';
import { serveHost } from './host-service';
import { beginRun, endRun, stopEarlierRun } from './windows';

type Part = SupervisedService | 'browser' | 'limits' | 'console';
const parts: readonly Part[] = ['broker', 'gateway', 'kanban', 'workspace', 'browser', 'limits', 'console'];

process.umask(0o077);
// After a crash of the app nobody reads these. Without a listener, the next line would end this program before it stops the parts.
for (const stream of [process.stdout, process.stderr]) stream.on('error', () => {});
const say = (event: HelperEvent, written?: () => void) => { process.stdout.write(`${JSON.stringify(event)}\n`, written); };
// The app keeps this in its own log. Never print a value from a key file or a request here.
const log = (text: string) => { console.error(`${new Date().toISOString()} ${text}`); };
const words = (error: unknown) => error instanceof Error ? error.message : String(error);

/** The server version starts on a machine that does nothing else. A laptop that just woke up gets three times as long. */
const patientClock = () => performance.now() / 3;

/** Any answer counts: this is where the agents' plugins come from (`oma-agent/plugin-catalog`). */
const pluginsInReach = () => fetch('https://github.com/NousResearch/hermes-official-plugins', { method: 'HEAD', signal: AbortSignal.timeout(3_000) }).then(() => true, () => false);

function folders(at: ReturnType<typeof layout>, { uid, gid }: { uid: number; gid: number }) {
  for (const path of [at.dir, at.oma, at.agentHome, at.console, at.static, at.logs, at.camofox, join(at.camofox, 'profiles'), at.state, at.commands]) {
    mkdirSync(path, { recursive: true, mode: 0o700 });
    const made = lstatSync(path);
    if (!made.isDirectory()) throw new Error(`${path} is not a folder.`);
    if (made.gid !== gid) chownSync(path, uid, gid); // On a Mac a new folder gets the group of the one it is in.
  }
  chmodSync(at.oma, 0o700);
}

/** Settings the agents can read and never change: the isolated terminal, and how many of them work at once. */
function managedSettings({ services }: SandboxRuntime, maxAgents: number) {
  writeFileSync(join(services.HERMES_MANAGED_DIR, 'config.yaml'),
    `terminal:\n  backend: oma_session\n  container_persistent: false\nkanban:\n  max_in_progress: ${maxAgents}\n`, { mode: 0o600 });
}

async function run(request: StartRequest, stopped: AbortSignal) {
  // The folder may be reached through a link (/tmp on a Mac); the agent wants the real one.
  mkdirSync(request.dir, { recursive: true, mode: 0o700 });
  const dir = realpathSync(request.dir), at = layout(dir), install = installName(dir), identity = nativeCallerIdentity();
  const { ports, node, agentDir, consoleDir } = request;
  const start = randomUUID(), desktop = { ...request.desktop, [markName]: processMark(dir, start).slice(markName.length + 1) };
  const old = onWindows ? await stopEarlierRun(dir) : await stopLeftovers({ dir }, log);
  if (onWindows) beginRun(dir);
  folders(at, identity);
  if (old) log(`Stopped ${old} processes that an earlier run left behind.`);
  // Before anything of the agents runs: their setup may already send usage data.
  await markUsageData(at.oma, desktop).catch(error => log(`The usage data isn't marked: ${words(error)}`));

  const supervisor = createForegroundSupervisor<Part>();
  let host: ReturnType<typeof serveHost> | undefined, watch: ReturnType<typeof setInterval> | undefined;
  try {
    say({ event: 'stage', stage: 'prepare' });
    const sandbox = await prepareSandbox({ oma: at.oma, install, image: 'oma-desktop', identity, callerOwned: true,
      dockerHost: '', dockerFolder: onWindows ? '' : '/usr/bin', takenPorts: Object.values(ports) });
    managedSettings(sandbox, request.maxAgents);
    const { DOCKER_HOST: _, ...services } = sandbox.services;
    sandbox.services = services;

    const agent = nativeAgent({ project: install, omaDir: at.oma, releaseDir: agentDir, identity, consoleIdentity: identity,
      // Every part of the agent gets `environment`, behind its own settings and the sandbox's. The setup step too: it starts an
      // installer that runs on by itself, and that needs our git, and the mark, so that it stops with OMA.
      ports, consoleUrl: consoleUrl(ports.console), sandbox, environment: desktop },
    { callerOwned: true, foreground: supervisor, signal: stopped, now: patientClock });

    /** `browser`: which address and key the agents of which version have. */
    let installed = readJson<{ agent?: string; browser?: string }>(at.file('installed'), {});
    const note = (change: typeof installed) => writeJson(at.file('installed'), installed = { ...installed, ...change });
    const installing = installed.agent !== agentDir;
    if (installing) {
      // The first start of this version. Keys are made only where there are none yet.
      await agent.setup({ provisionMissing: !existsSync(join(at.agentHome, '.oma', 'workspace.key')) || !installed.agent, signal: stopped });
      note({ agent: agentDir });
    }
    stopped.throwIfAborted();

    const startPart = (part: Part, spec: Omit<ForegroundCommand, 'log'>) => {
      const path = join(at.logs, `oma-${part}.log`);
      if (!existsSync(path)) writeFileSync(path, '', { mode: 0o600, flag: 'wx' });
      supervisor.start(part, { ...spec, log: path });
    };
    const answers = async (part: Part, url: string, ms: number) => {
      for (const deadline = patientClock() + ms; patientClock() < deadline && supervisor.state(part) !== 'failed'; await Bun.sleep(200)) {
        stopped.throwIfAborted();
        if (supervisor.state(part) === 'active' && await fetch(url, { signal: AbortSignal.timeout(2_000) }).then(answer => answer.ok, () => false)) return true;
      }
      return false;
    };

    /** The agents work without a browser too, so nothing here stops OMA. */
    async function startBrowser() {
      const browser = browserPart(request, desktop, sandbox.services.OMA_BROKER_DIR);
      if ('missing' in browser) {
        log(browser.missing);
        if (installed.browser) { await agent.configureCamofox(false); note({ browser: undefined }); }
        return;
      }
      startPart('browser', { ...browser, keepTrying: true });
      if (!await answers('browser', `${browser.env.CAMOFOX_URL}/health`, 10_000)) throw new Error('it did not answer');
      const known = createHash('sha256').update([agentDir, ports.camofox, readFileSync(join(at.oma, 'camofox.key'), 'utf8')].join('\0')).digest('hex');
      if (installed.browser === known) return;
      // The setup step's installer may be getting the browser's plugin at this very moment. Then ours can't, but finds it soon after.
      // The window waits for this, as the agents read these settings only when they start. So without a network it isn't tried again.
      await again(() => agent.configureCamofox(true), { ms: installing ? 90_000 : 0, stopped, useful: pluginsInReach });
      note({ browser: known });
    }
    await startBrowser().catch(error => { stopped.throwIfAborted(); log(`The agents have no browser: ${words(error)}`); });
    stopped.throwIfAborted();
    host = serveHost({ port: ports.appManager, credentials: await agent.appManagerCredentials(), brokerKey: sandbox.hostKey, desktop, oma: at.oma });

    say({ event: 'stage', stage: 'agents' });
    await agent.start();
    await agent.maintenance().catch(error => log(`The Maintenance board is unavailable: ${words(error)}`));
    stopped.throwIfAborted();
    // After the agents, so that it stops before them: it lets go of the commands it holds, and they can hear their end.
    const limits = limitsPart(request, desktop);
    if ('missing' in limits) log(limits.missing);
    else startPart('limits', { ...limits, keepTrying: true });

    say({ event: 'stage', stage: 'console' });
    startPart('console', { argv: consoleCommand(node), cwd: consoleDir, env: consoleEnv({ dir, ports, desktop }) });
    if (!await answers('console', `${consoleUrl(ports.console)}/health/ready`, 60_000)) throw new Error('The Console did not become ready.');
    say({ event: 'ready' });
    void forgetOldCopies(request, versions => agent.releasesInUse(versions), log).catch(error => { if (!stopped.aborted) log(`Old versions stay: ${words(error)}`); });

    const running = new Map(parts.filter(part => supervisor.state(part) !== 'inactive').map(part => [part, true]));
    watch = setInterval(() => {
      for (const part of running.keys()) {
        const now = supervisor.state(part) === 'active';
        if (running.get(part) === now) continue;
        running.set(part, now);
        say({ event: 'part', part, running: now });
      }
    }, 500);
    const ended = new Promise<undefined>(resolve => stopped.addEventListener('abort', () => resolve(undefined), { once: true }));
    const failure = await Promise.race([supervisor.failure, ended]);
    if (failure) throw failure;
  } finally {
    clearInterval(watch);
    await supervisor.shutdown().catch(error => log(`Could not stop every part: ${words(error)}`));
    await host?.close().catch(() => {});
    // Agents at work are processes of their own, so they can outlive the part that started them. Only this run's: after a crash
    // of the app, its next start may be under way already.
    await stopLeftovers({ dir, run: start }, log);
    if (onWindows) endRun(dir);
  }
}

const stop = new AbortController();
let work: Promise<void> | undefined;
const read = lineReader<StartRequest | Command>(message => {
  if ('do' in message) { if (message.do === 'stop') stop.abort(); return; }
  work ??= run(message, stop.signal).then(() => 0, error => {
    if (stop.signal.aborted) return 0;
    log(`OMA stopped: ${words(error)}${error instanceof Error && error.cause ? ` (${words(error.cause)})` : ''}`);
    say({ event: 'failed', reason: words(error), code: fullDiskCode(error) });
    return 1;
  }).then(code => say({ event: 'stopped' }, () => process.exit(code))); // not before the last lines are out
});
/** What the app can't ask Windows itself. One number is the whole answer. */
async function answer([question, dir]: string[]) {
  if (question === 'battery') return batteryPercent();
  if (question === 'stop-leftovers' && dir) return stopEarlierRun(dir);
}
if (onWindows && process.argv.length > 2) {
  const number = await answer(process.argv.slice(2)).catch(() => undefined);
  process.stdout.write(number === undefined ? '' : `${number}\n`, () => process.exit(number === undefined ? 1 : 0));
} else process.stdin.on('data', read);
process.stdin.on('end', () => { stop.abort(); if (!work) process.exit(0); });
for (const signal of ['SIGTERM', 'SIGINT', 'SIGHUP'] as const) process.on(signal, () => { stop.abort(); if (!work) process.exit(0); });

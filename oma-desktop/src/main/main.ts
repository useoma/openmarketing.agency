import { app, ipcMain, Menu, net, powerMonitor, safeStorage, session, type MenuItemConstructorOptions } from 'electron';
import { spawn } from 'node:child_process';
import { appendFileSync, chmodSync, existsSync, mkdirSync, realpathSync, renameSync, statSync } from 'node:fs';
import { homedir, totalmem } from 'node:os';
import { delimiter, join } from 'node:path';
import { platform } from '../platform';
import { consoleUrl } from '../shared/console-env';
import { diskIsFull } from '../shared/disk';
import { readJson, writeJson } from '../shared/files';
import { layout } from '../shared/layout';
import { choosePorts } from '../shared/ports';
import type { StartRequest } from '../shared/protocol';
import { systemEnv, systemPath } from '../shared/system-env';
import { Engine, onlyWithPerson } from './engine';
import { dataDirOf } from './data-dir';
import { chooseKeySource, type AgentSettings } from './key-source';
import { Owner, ownerBootstrap, signInAgain, type OpenConsole } from './owner';
import { inAgentCopy, installCopies, openPayload, payloadSettings } from './payload';
import { watchPower } from './power';
import { Quit } from './quit';
import { onlyCopy } from './single';
import { readTasks, setPaused, startNow } from './tasks';
import { isOwnPage, MainWindow } from './window';

const root = join(__dirname, '..', '..'), payloadDir = app.isPackaged ? join(process.resourcesPath, 'payload') : process.env.OMA_DESKTOP_PAYLOAD ?? join(root, 'resources');
const system = platform(join(root, 'assets'), () => openPayload(payloadDir).helper);
const wanted = dataDirOf({ packaged: app.isPackaged, asked: app.commandLine.getSwitchValue('oma-data-dir'), env: process.env, usual: system.files.dataDir });
mkdirSync(wanted, { recursive: true, mode: 0o700 });
// On Windows also the real folder behind one that the system redirects, as it does for apps from its Store: every program finds that one.
const at = layout(process.platform === 'win32' ? realpathSync.native(wanted) : realpathSync(wanted));
for (const folder of [at.oma, at.logs, at.state, at.window]) mkdirSync(folder, { recursive: true, mode: 0o700 });
app.setPath('userData', at.window);
app.setName('OMA');
const onSecondStart = onlyCopy(app); // It counts for the window's folder, so not earlier. And not later: the log below is the first copy's.

const logFile = join(at.logs, 'oma-app.log');
const log = (text: string) => {
  try { appendFileSync(logFile, `${new Date().toISOString()} ${text}\n`, { mode: 0o600 }); } catch { /* a full disk must not stop the app */ }
};
if (app.isPackaged && process.env.OMA_DESKTOP_DIR) log('OMA_DESKTOP_DIR changes nothing in the installed app. Use --oma-data-dir=<folder>.');
/** For what the app can do without. */
const attempt = (action: () => void) => { try { action(); } catch (error) { log(String(error)); } };
if (onSecondStart) attempt(() => { if (existsSync(logFile) && statSync(logFile).size > 5_000_000) renameSync(logFile, `${logFile}.1`); });

/** One agent for each 2 GB of memory, from 1 to 10. */
const maxAgents = () => Math.max(1, Math.min(10, Math.floor(totalmem() / 2 ** 31)));

function main(onSecondStart: (openWindow: () => void) => void) {
  // The environment decides nothing about the installed app's programs or keys.
  const packaged = app.isPackaged, env = packaged ? {} : process.env;
  // Both throw when the app is broken or built wrong. So they are asked at each start, where that leads to the error page.
  const ownPayload = () => openPayload(payloadDir);
  const built = readJson<{ keyServer?: string; testKeysFile?: string }>(join(root, 'package.json'), {});
  const keySource = () => chooseKeySource({ packaged, server: env.OMA_DESKTOP_KEY_SERVER ?? built.keyServer, file: env.OMA_DESKTOP_DEV_SETTINGS,
    testFile: built.testKeysFile });
  const windowSession = session.defaultSession;
  const owner = new Owner({ file: at.file('owner'), keysFile: at.file('keys'), secrets: safeStorage, appVersion: app.getVersion(), log });
  let office: OpenConsole | undefined, keys: AgentSettings | undefined, status = 'OMA is starting…';
  const firstStart = () => !existsSync(at.file('installed'));

  const signIn = signInAgain({ running: () => office, signIn: async console => keep(await owner.signIn(console)) });
  /** Without a server that gives keys, the Console asks the person for theirs, as on a server (oma-console/app/agent-setup). */
  const readKeys = async (stopped: AbortSignal) => {
    const source = keySource();
    return source && onlyWithPerson(() => source.read(owner.installation(), stopped));
  };
  /** The cookie the Console's own sign-in sets (oma-console/lib/server/identity). */
  const keep = (token: string) => windowSession.cookies.set({ url: consoleUrl(ports()), name: 'oma_access', value: token, path: '/',
    httpOnly: true, sameSite: 'lax', expirationDate: Date.now() / 1000 + 30 * 86_400 });
  const ports = () => readJson<{ console: number }>(at.file('ports'), { console: 0 }).console;

  const window = new MainWindow({ session: windowSession, icon: process.platform === 'win32' ? join(root, 'assets', 'icon.ico') : undefined, signIn, visible: shown => system.windowShown(shown) });

  const engine = new Engine({
    log, sweep: () => system.processes.stopLeftovers(at.dir, log),
    async prepare(signal): Promise<StartRequest> {
      const first = firstStart(), payload = await onlyWithPerson(ownPayload);
      // Before anything heavy starts: when the server says no, the person knows in seconds.
      if (owner.needsKeys()) keys = await readKeys(signal);
      const agents = process.platform === 'win32' ? inAgentCopy(payload, at) : payload;
      const settings = await payloadSettings(agents, at.dir, signal, done => window.show({ page: 'starting', first, done }));
      if (first) window.show({ page: 'starting', first });
      const copies = await installCopies(payload, at, signal);
      const sandbox = system.sandbox.find(agents);
      // Agents still think, write and use their tools, but no command of theirs runs without it.
      if ('missing' in sandbox) log(`Agents can't run commands: ${sandbox.missing}`);
      return { dir: at.dir, ...copies, browserDir: payload.browser, node: payload.node, ports: await choosePorts(at.file('ports')), maxAgents: maxAgents(), desktop: {
        ...systemEnv(), ...settings, ...('settings' in sandbox ? sandbox.settings : {}),
        OMA_DESKTOP: '1', OMA_DESKTOP_DIR: at.dir, OMA_DESKTOP_STATE_DIR: at.state, OMA_SANDBOX_BACKEND: 'desktop', OMA_DESKTOP_NODE: agents.node,
        OMA_VERSION: app.getVersion(),
        // The team's own starts aren't somebody's use, so their usage data says so (helper/analytics.ts).
        ...(!packaged ? { OMA_ANALYTICS: 'development' } : built.testKeysFile ? { OMA_ANALYTICS: 'testing' } : {}),
      } };
    },
    spawn: () => spawn(ownPayload().helper, [], { stdio: 'pipe', cwd: at.dir, windowsHide: true, env: { ...systemEnv(), HOME: homedir(), PATH: systemPath().join(delimiter), LANG: 'C' } }),
  }, {
    starting(again) {
      status = again ? 'OMA is starting again…' : 'OMA is starting…';
      window.show({ page: 'starting', first: firstStart() });
      refresh();
    },
    async ready(request, life) {
      const next = { url: consoleUrl(request.ports.console), run: ownerBootstrap(request, life), signal: life };
      const token = await owner.signIn(next);
      if (keys) await owner.giveKeys(next, keys);
      life.throwIfAborted();
      keys = undefined;
      office = next;
      await keep(token);
    },
    running(request) {
      status = 'OMA is running';
      log('OMA is ready.');
      window.show({ page: 'console', url: consoleUrl(request.ports.console) });
      refresh();
    },
    gaveUp(_, error) {
      status = 'OMA couldn’t start';
      window.show({ page: 'error', why: diskIsFull(error, at.dir) ? 'space' : firstStart() && !net.isOnline() ? 'offline' : undefined });
      window.open();
      refresh();
    },
  });

  const menu = system.menuBar.show({
    open: () => window.open(),
    pause: paused => { attempt(() => setPaused(at, paused)); refresh(); },
    startNow: id => { attempt(() => startNow(at, id)); refresh(); },
    startAtLogin: on => { system.login.set(on); refresh(); },
    quit: () => app.quit(),
  });
  let shown = '';
  function refresh() {
    const state = { status, ...readTasks(at), startAtLogin: system.login.bySystem ? 'by-system' as const : system.login.isOn() };
    // An open menu closes when it is replaced, so it changes only when a line does.
    if (JSON.stringify(state) !== shown) { shown = JSON.stringify(state); menu.update(state); }
  }
  const menuTimer = setInterval(refresh, 2_000);
  const power = watchPower({ file: at.file('power'), source: system.power, online: () => net.isOnline() });

  // On from the first start, as the person can see and change in the menu.
  const preferences = readJson<{ loginAsked?: boolean }>(at.file('preferences'), {});
  if (!system.login.bySystem && !preferences.loginAsked && system.login.set(true)) attempt(() => writeJson(at.file('preferences'), { ...preferences, loginAsked: true }));

  ipcMain.on('oma:retry', event => { if (event.senderFrame && isOwnPage(event.senderFrame.url)) engine.start(); });
  app.on('activate', () => window.open());
  app.on('window-all-closed', () => { /* OMA keeps working in the menu bar */ });

  const quit = new Quit({
    begin() {
      clearInterval(menuTimer);
      power.stop();
      window.close();
      menu.remove();
      log('Quit.');
    },
    stop: () => engine.stop().catch(error => log(`Quit: ${error}`)),
    exit: () => app.exit(0),
  });
  powerMonitor.on('shutdown', () => quit.systemStops());
  app.on('before-quit', event => quit.asked(event));

  refresh();
  if (!system.login.startedAtLogin()) window.open();
  onSecondStart(() => window.open());
  engine.start();
}

/** Only what works in this app: its own menu, editing, zoom and the window. No developer tools in the installed app. */
function appMenu() {
  const template: MenuItemConstructorOptions[] = [
    ...(process.platform === 'darwin' ? [{ role: 'appMenu' } as const] : []), { role: 'editMenu' },
    { label: 'View', submenu: [{ role: 'reload' }, { role: 'resetZoom' }, { role: 'zoomIn' }, { role: 'zoomOut' }, { role: 'togglefullscreen' },
      ...(app.isPackaged ? [] : [{ role: 'toggleDevTools' } as const])] },
    { role: 'windowMenu' },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

if (!onSecondStart) app.exit(0);
else {
  attempt(() => chmodSync(at.oma, 0o700)); // The helper does it too, and doesn't start OMA without it.
  void app.whenReady().then(() => { appMenu(); main(onSecondStart); }).catch(error => { log(`OMA could not open: ${error?.stack ?? error}`); app.exit(1); });
}

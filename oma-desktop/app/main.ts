/** OMA as a desktop app: starts everything on this computer, signs the owner in and shows the Console. */
import { existsSync } from "node:fs";
import { join } from "node:path";
import { app, BrowserWindow, dialog, ipcMain, Menu, safeStorage, session, shell, type WebContents } from "electron";
import { afterSignIn, isSignInPage, mayNavigate, newWindow } from "./links.ts";
import { nodeProgram } from "./runtime/console.ts";
import { appPaths } from "./runtime/paths.ts";
import { Runtime } from "./runtime/runtime.ts";
import { Account, sessionCookie, type Secrets } from "./session.ts";

type View = { name: "starting" | "failed"; text: string } | { name: "account" };

// A build run from the repository can use other folders. An installed app ignores both settings.
const override = (name: string) => app.isPackaged ? undefined : process.env[name];
const data = override("OMA_DESKTOP_DATA");
if (data) app.setPath("userData", data);

const resources = override("OMA_DESKTOP_RESOURCES") ?? (app.isPackaged ? process.resourcesPath : join(import.meta.dirname, "..", "resources"));
const paths = appPaths(resources, app.getPath("userData"));
const ownerFile = join(paths.data, "owner.json");
const steps = { setup: "Setting up the agents. The first time takes about a minute.", start: "Starting the agents." };

let welcome: BrowserWindow | undefined;
let view: View = { name: "starting", text: steps.setup };
let runtime: Runtime | undefined;
/** Set once everything runs. */
let opened: { origin: string; account: Account } | undefined;
let starting: Promise<void> | undefined;
let quitting: "no" | "stopping" | "stopped" = "no";
let signedInAt = 0;

async function secrets(): Promise<Secrets> {
  // Linux without a keyring: the file stays readable by this user only, like the Console's own signing key beside it.
  if (process.platform === "linux" && !await safeStorage.isAsyncEncryptionAvailable()) safeStorage.setUsePlainTextEncryption(true);
  return {
    encrypt: (text) => safeStorage.encryptStringAsync(text),
    decrypt: async (bytes) => (await safeStorage.decryptStringAsync(Buffer.from(bytes))).result,
  };
}

function show(next: View): void {
  view = next;
  if (!welcome) {
    welcome = new BrowserWindow({ width: 480, height: 560, resizable: false, maximizable: false, show: false, title: "OMA", backgroundColor: "#edeeef",
      webPreferences: { preload: join(import.meta.dirname, "welcome", "preload.cjs") } });
    welcome.setMenuBarVisibility(false);
    welcome.once("ready-to-show", () => welcome?.show());
    welcome.once("closed", () => { welcome = undefined; });
    void welcome.loadFile(join(import.meta.dirname, "welcome", "index.html"));
  } else welcome.webContents.send("welcome:view", view);
}

const reason = (error: unknown) => error instanceof Error ? error.message : String(error);

async function signIn(token: string): Promise<void> {
  if (!opened) return;
  signedInAt = Date.now();
  await session.defaultSession.cookies.set(sessionCookie(opened.origin, token));
}

function openConsole(): void {
  if (!opened) return;
  const window = new BrowserWindow({ width: 1360, height: 880, minWidth: 420, minHeight: 480, show: false, title: "OMA", backgroundColor: "#edeeef" });
  window.once("ready-to-show", () => {
    window.show();
    welcome?.close();
  });
  void window.loadURL(`${opened.origin}/campaigns`);
}

async function startOma(): Promise<void> {
  // The email is all OMA asks, so a first launch asks for it while everything starts.
  show(existsSync(ownerFile) ? { name: "starting", text: steps.setup } : { name: "account" });
  const current = new Runtime(paths, nodeProgram(process.execPath, process.platform), serviceFailed);
  runtime = current;
  try {
    const { origin, owner } = await current.start((step) => {
      if (view.name === "starting") show({ name: "starting", text: steps[step] });
    });
    opened = { origin, account: new Account(ownerFile, await secrets(), origin, owner) };
    const result = await opened.account.signIn();
    if (result === "needs-email") {
      if (view.name !== "account" && !registering) show({ name: "account" });
      return;
    }
    if (result !== "needs-password") await signIn(result.token);
    openConsole();
  } catch (error) {
    opened = undefined;
    if (quitting !== "no") return;
    console.error(error);
    await current.stop();
    show({ name: "failed", text: reason(error) });
    throw error;
  }
}

let registering = false;

/** Returns what to correct, or nothing. */
async function register(email: string): Promise<string | undefined> {
  registering = true;
  show({ name: "starting", text: opened ? "Opening the Console." : steps.setup });
  try {
    await starting;
    if (!opened) return undefined;
    const result = await opened.account.register(email);
    if (result === "invalid-email") {
      show({ name: "account" });
      return "Enter a valid email address.";
    }
    await signIn(result.token);
    openConsole();
  } catch (error) {
    if (quitting === "no" && view.name !== "failed") show({ name: "failed", text: reason(error) });
  } finally {
    registering = false;
  }
  return undefined;
}

function start(): void {
  starting = startOma();
  starting.catch(() => {}); // Shown in the window. An email given meanwhile waits on the same promise.
}

async function serviceFailed(service: string): Promise<void> {
  const { response } = await dialog.showMessageBox({ type: "error", message: `OMA’s ${service} keeps stopping`,
    detail: "It was started again three times. Restart OMA, or open the logs to see why.", buttons: ["Restart OMA", "Open logs", "Later"], defaultId: 0, cancelId: 2 });
  if (response === 0) {
    app.relaunch();
    app.quit();
  } else if (response === 1) void shell.openPath(paths.logs);
}

/** The session ended or the owner signed out. They don't know the password the app made up, so the app signs in again. */
async function signInAgain(contents: WebContents, url: string): Promise<void> {
  if (!opened || !isSignInPage(url, opened.origin) || Date.now() - signedInAt < 5_000) return;
  signedInAt = Date.now();
  const result = await opened.account.signIn().catch(() => "needs-password" as const);
  if (typeof result === "string" || contents.isDestroyed()) return;
  await signIn(result.token);
  void contents.loadURL(afterSignIn(url, opened.origin));
}

app.on("web-contents-created", (_event, contents) => {
  contents.setWindowOpenHandler(({ url }) => {
    const target = opened ? newWindow(url, opened.origin) : "block";
    if (target === "browser") void shell.openExternal(url);
    return target === "app"
      ? { action: "allow", overrideBrowserWindowOptions: { width: 1100, height: 820, title: "OMA", backgroundColor: "#edeeef" } }
      : { action: "deny" };
  });
  contents.on("will-navigate", (details) => {
    if (contents === welcome?.webContents || !mayNavigate(details.url)) details.preventDefault();
  });
  contents.on("did-navigate", (_navigated, url) => void signInAgain(contents, url));
  contents.on("did-navigate-in-page", (_navigated, url, isMainFrame) => {
    if (isMainFrame) void signInAgain(contents, url);
  });
});

const fromWelcome = (sender: WebContents) => sender === welcome?.webContents;
ipcMain.on("welcome:ready", ({ sender }) => {
  if (fromWelcome(sender)) sender.send("welcome:view", view);
});
ipcMain.handle("welcome:register", ({ sender }, email: unknown) =>
  fromWelcome(sender) && !registering && typeof email === "string" ? register(email) : undefined);
ipcMain.on("welcome:act", ({ sender }, action: unknown) => {
  if (!fromWelcome(sender)) return;
  if (action === "retry" && view.name === "failed") start();
  if (action === "logs") void shell.openPath(paths.logs);
  if (action === "quit") app.quit();
});

function menu(): Menu {
  const consoleWindow = () => BrowserWindow.getFocusedWindow() ?? BrowserWindow.getAllWindows()[0];
  return Menu.buildFromTemplate([
    { label: "OMA", submenu: [
      { label: "Campaigns", accelerator: "CmdOrCtrl+Shift+H", click: () => { if (opened) void consoleWindow()?.loadURL(`${opened.origin}/campaigns`); } },
      { label: "Open logs", click: () => void shell.openPath(paths.logs) },
      { type: "separator" }, { role: "quit" },
    ] },
    { role: "editMenu" },
    { label: "View", submenu: [
      { label: "Back", accelerator: "Alt+Left", click: () => consoleWindow()?.webContents.navigationHistory.goBack() },
      { role: "reload" }, { type: "separator" },
      { role: "resetZoom" }, { role: "zoomIn" }, { role: "zoomOut" }, { type: "separator" }, { role: "togglefullscreen" },
    ] },
    { role: "windowMenu" },
  ]);
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", () => {
    const window = BrowserWindow.getAllWindows()[0];
    if (window?.isMinimized()) window.restore();
    window?.focus();
  });
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", (event) => {
    if (quitting === "stopped" || !runtime) return;
    event.preventDefault();
    if (quitting === "stopping") return;
    quitting = "stopping";
    for (const window of BrowserWindow.getAllWindows()) window.hide();
    void runtime.stop().catch(console.error).finally(() => {
      quitting = "stopped";
      app.quit();
    });
  });
  void app.whenReady().then(() => {
    Menu.setApplicationMenu(menu());
    // Only OMA's own pages may ask for the clipboard, the microphone or notifications.
    session.defaultSession.setPermissionRequestHandler((_contents, _permission, allow, { requestingUrl }) =>
      allow(opened !== undefined && URL.parse(requestingUrl)?.origin === opened.origin));
    start();
  });
}

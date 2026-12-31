/** OMA's window: one of the app's two own pages (starting, error) or the local Console, and nothing else. */
import { BrowserWindow, shell, type BrowserWindowConstructorOptions, type Session, type WebContents } from 'electron';
import { join } from 'node:path';
import { appName } from '../shared/name';
import { targetOf } from './links';

export type Page = { page: 'starting'; first: boolean; done?: number } | { page: 'error'; why?: 'offline' | 'space' } | { page: 'console'; url: string };
const pages = join(__dirname, '..', 'pages');
export const isOwnPage = (url: string) => url.startsWith('file:');

const safe = { contextIsolation: true, sandbox: true, nodeIntegration: false, webviewTag: false, spellcheck: true } as const;
const allowed = new Set(['clipboard-sanitized-write', 'fullscreen']);
/** Over the window is the app's name, and not the one that the Console gives a page for a browser's tab. */
const keepName = (window: BrowserWindow) => { window.on('page-title-updated', event => event.preventDefault()); };

export class MainWindow {
  private window: BrowserWindow | undefined;
  private shown: Page = { page: 'starting', first: false };
  /** The Console's address, also while it is being started again: a window of its own may still be open then. */
  private origin: string | undefined;
  private over = false;

  constructor(private readonly options: {
    session: Session;
    /** A window opened or the last one closed. */
    visible(shown: boolean): void;
    /** The Console asked for a sign-in: the session ended or the person signed out. False: its own sign-in page stays. */
    signIn(): Promise<boolean>;
  }) {
    options.session.setPermissionRequestHandler((_, permission, answer) => answer(allowed.has(permission)));
    options.session.setPermissionCheckHandler((_, permission) => allowed.has(permission));
  }

  /** What the window shows, now or when it is opened again. */
  show(page: Page) {
    const before = this.shown;
    this.shown = page;
    if (page.page === 'console') this.origin = new URL(page.url).origin;
    if (!this.window) return;
    if (page.page === 'starting' && before.page === 'starting' && isOwnPage(this.window.webContents.getURL())) this.tell();
    else this.load();
  }

  open() {
    if (this.over) return;
    if (this.window) {
      if (this.window.isMinimized()) this.window.restore();
      this.window.show();
      this.window.focus();
      return;
    }
    const window = this.window = new BrowserWindow({ width: 1280, height: 840, minWidth: 420, minHeight: 480, title: appName, backgroundColor: '#edeeef',
      show: false, webPreferences: { ...safe, session: this.options.session, preload: join(pages, 'preload.js') } });
    window.once('ready-to-show', () => window.show());
    keepName(window);
    // The Dock icon goes with the window; OMA stays in the menu bar.
    window.on('closed', () => { this.window = undefined; this.options.visible(false); });
    this.guard(window.webContents);
    window.webContents.on('did-finish-load', () => this.tell());
    const lost = (_: unknown, url: string) => { if (new URL(url).pathname === '/login') void this.signInAgain(); };
    window.webContents.on('did-navigate', lost);
    window.webContents.on('did-navigate-in-page', lost);
    this.options.visible(true);
    this.load();
  }

  /** For good: OMA quits, and the window would end with it a moment later. */
  close() {
    this.over = true;
    this.window?.destroy();
  }

  private load() {
    const { window, shown } = this;
    if (!window) return;
    const loading = shown.page === 'console' ? window.loadURL(shown.url) : window.loadFile(join(pages, `${shown.page}.html`));
    loading.catch(() => { /* a newer page took its place, or the Console is being started again */ });
  }

  private tell() {
    const contents = this.window?.webContents;
    if (contents && isOwnPage(contents.getURL())) contents.send('oma:state', this.shown);
  }

  private async signInAgain() {
    if (this.shown.page === 'console' && await this.options.signIn()) this.load();
  }

  private guard(contents: WebContents, child?: BrowserWindow) {
    const outside = (url: string) => {
      if (targetOf(url, this.origin) === 'browser') void shell.openExternal(url).catch(() => {});
      child?.destroy();
    };
    const check = (event: { preventDefault(): void }, url: string) => {
      const target = targetOf(url, this.origin);
      if (target === 'blank' && child) return; // it stays hidden, as below
      if (target === 'inside') { child?.show(); return; }
      event.preventDefault();
      outside(url);
    };
    contents.on('will-navigate', event => check(event, event.url));
    contents.on('will-redirect', event => { if (event.isMainFrame) check(event, event.url); });
    contents.on('will-attach-webview', event => event.preventDefault());
    contents.setWindowOpenHandler(({ url }) => {
      const target = targetOf(url, this.origin);
      if (target !== 'inside' && target !== 'blank') { outside(url); return { action: 'deny' }; }
      // The Console opens an empty tab during a click and sends it to a sign-in page a moment later. It stays hidden: its
      // address then opens in the person's browser.
      const options: BrowserWindowConstructorOptions = { width: 1100, height: 800, title: appName, show: target === 'inside',
        webPreferences: { ...safe, session: this.options.session, preload: undefined } };
      return { action: 'allow', overrideBrowserWindowOptions: options };
    });
    contents.on('did-create-window', (window, { url }) => {
      this.guard(window.webContents, window);
      keepName(window);
      if (targetOf(url, this.origin) === 'blank') {
        const late = setTimeout(() => { if (!window.isDestroyed() && !window.isVisible()) window.destroy(); }, 120_000);
        window.once('closed', () => clearTimeout(late));
      }
    });
  }
}

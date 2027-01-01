/** Windows. The helper does what only a program with access to the system's own functions can (helper/windows.ts); WINDOWS.md has what is missing. */
import { execFile } from 'node:child_process';
import { existsSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { app, Menu, nativeImage, powerMonitor, shell, Tray, type MenuItemConstructorOptions } from 'electron';
import { menuLines } from './menu';
import { powerEvents } from './power-events';
import type { MenuState, Platform } from './types';

/** This start came from the login. In the Store's package the manifest gives the same word (packaging/windows/appxmanifest.xml). */
export const loginArgument = '--oma-login';
const login = { args: [loginArgument] };

/** From the helper's own one-line answers. Undefined when it gave none. */
export const wholeNumber = (text: string) => /^\d{1,9}\r?\n?$/.test(text) ? Number(text) : undefined;

export const windows = (assets: string, helper: () => string): Platform => {
  const ask = (args: string[], timeout: number) => new Promise<number | undefined>(resolve => {
    try { execFile(helper(), args, { windowsHide: true, timeout }, (error, text) => resolve(error ? undefined : wholeNumber(text))); } catch { resolve(undefined); }
  });
  let battery: { at: number; percent: number | null } | undefined;
  return {
    // Not in AppData: Windows moves that folder for an app from the Store, to a place whose name alone has more than 100 letters.
    // A path may have 260 on most computers, and the agent's own files need 190 of them.
    files: { dataDir: () => join(homedir(), '.oma-desktop') },
    // The Mac's runtime has a program for Windows too, but that needs an administrator. OMA's own sandbox there uses what Windows has
    // for every app (oma-agent/plugins/oma_session_sandbox/desktop/windows), and only needs a shell that runs in it.
    sandbox: { find: ({ shell: program }) => program && existsSync(program) ? { settings: { OMA_DESKTOP_SHELL: program } } : { missing: 'this copy of OMA has no PowerShell for them.' } },
    processes: {
      async stopLeftovers(dir, log) {
        const count = await ask(['stop-leftovers', dir], 60_000);
        if (count === undefined) log('Could not look for parts that an earlier run left behind.');
        return count ?? 0;
      },
    },
    login: {
      // An app from the Store can't change this by itself. Windows has its own page for it, where every such app is.
      bySystem: process.windowsStore,
      isOn: () => !process.windowsStore && app.isPackaged && app.getLoginItemSettings(login).openAtLogin,
      set(on) {
        if (process.windowsStore) { void shell.openExternal('ms-settings:startupapps'); return true; }
        if (!app.isPackaged) return false;
        app.setLoginItemSettings({ openAtLogin: on, ...login });
        return true;
      },
      startedAtLogin: () => app.isPackaged && process.argv.includes(loginArgument),
    },
    menuBar: {
      show(actions) {
        const tray = new Tray(nativeImage.createFromPath(join(assets, 'icon.ico')));
        tray.setToolTip('OMA');
        tray.on('click', () => actions.open()); // The left button opens an app on Windows, and the right one its menu.
        return {
          update(state: MenuState) {
            tray.setToolTip(state.status);
            tray.setContextMenu(Menu.buildFromTemplate(menuLines(state, actions) as MenuItemConstructorOptions[]));
          },
          remove() { tray.destroy(); },
        };
      },
    },
    power: {
      onBattery: () => powerMonitor.isOnBatteryPower(),
      // It is asked every ten seconds, and each answer is a start of the helper. The level moves slower than that.
      async batteryPercent() {
        if (!battery || performance.now() - battery.at > 60_000) battery = { at: performance.now(), percent: await ask(['battery'], 5_000) ?? null };
        return battery.percent;
      },
      onChange: use => powerEvents(powerMonitor, use),
    },
    windowShown() { /* the taskbar follows the window by itself */ },
  };
};

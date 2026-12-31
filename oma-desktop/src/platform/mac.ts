import { execFile } from 'node:child_process';
import { existsSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { app, Menu, nativeImage, powerMonitor, Tray, type MenuItemConstructorOptions } from 'electron';
import { appName } from '../shared/name';
import { batteryPercent } from './battery';
import { menuLines } from './menu';
import { stopLeftovers } from './processes';
import type { MenuState, Platform, PowerChange } from './types';

const events = { battery: 'on-battery', 'plugged-in': 'on-ac', sleep: 'suspend', wake: 'resume' } as const satisfies Record<PowerChange, string>;

export const mac = (assets: string): Platform => ({
  files: { dataDir: () => join(homedir(), 'Library', 'Application Support', 'OMA') },
  sandbox: {
    find({ sandboxRuntime }) {
      if (!existsSync('/usr/bin/sandbox-exec')) return { missing: 'this Mac has no sandbox-exec.' };
      if (!sandboxRuntime || !existsSync(join(sandboxRuntime, 'package.json'))) return { missing: 'the app was built without the sandbox runtime.' };
      return { settings: { OMA_DESKTOP_SRT: sandboxRuntime } };
    },
  },
  processes: {
    // The background class: macOS runs these on the efficiency cores and slows their disk use.
    background: pid => new Promise(resolve => { execFile('/usr/sbin/taskpolicy', ['-b', '-p', String(pid)], () => resolve()); }),
    stopLeftovers: (dir, log) => stopLeftovers({ dir }, log),
  },
  login: {
    isOn: () => app.getLoginItemSettings().openAtLogin,
    // Only the installed app: not Electron itself from the source folder, and not a copy on a disk image that goes away.
    set(on) {
      if (!app.isPackaged || !app.isInApplicationsFolder()) return false;
      app.setLoginItemSettings({ openAtLogin: on });
      return true;
    },
    // Electron 45 has this from the event that started the app (keyAELaunchedAsLogInItem), not from the list of login items.
    startedAtLogin: () => app.isPackaged && app.getLoginItemSettings().wasOpenedAtLogin,
  },
  menuBar: {
    show(actions) {
      const icon = nativeImage.createFromPath(join(assets, 'menuTemplate.png'));
      icon.setTemplateImage(true);
      const tray = new Tray(icon);
      tray.setToolTip(appName);
      return {
        update(state: MenuState) { tray.setContextMenu(Menu.buildFromTemplate(menuLines(state, actions) as MenuItemConstructorOptions[])); },
        remove() { tray.destroy(); },
      };
    },
  },
  power: {
    onBattery: () => powerMonitor.isOnBatteryPower(),
    batteryPercent,
    onChange(use) {
      const added = (Object.keys(events) as PowerChange[]).map(change => {
        const listener = () => use(change);
        powerMonitor.on(events[change] as 'suspend', listener);
        return () => { powerMonitor.off(events[change] as 'suspend', listener); };
      });
      return () => { for (const remove of added) remove(); };
    },
  },
  windowShown(shown) { if (shown) void app.dock?.show(); else app.dock?.hide(); },
});

/**
 * The two parts of OMA Desktop that a server doesn't have: the agents' browser without Docker (`oma-desktop/browser`) and the
 * limits on heavy work (`hermes_cli.oma_desktop`). An app can be built without them. OMA then runs without that part, and
 * the log says so.
 */
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { readJson } from '../src/shared/files';
import { layout } from '../src/shared/layout';
import type { StartRequest } from '../src/shared/protocol';
import { homeEnv } from '../src/shared/system-env';

type Settings = Record<string, string>;
/** How to start a part, or why this app doesn't have it. */
type Extra = { argv: [string, ...string[]]; cwd: string; env: Settings } | { missing: string };

/** `desktop`: the settings every part gets. `broker`: the folder of the broker, whose web proxy the browser goes through. */
export function browserPart({ dir, node, ports, browserDir }: StartRequest, desktop: Settings, broker: string): Extra {
  const starter = browserDir && join(browserDir, 'bin', 'start.mjs');
  const { OMA_DESKTOP_CAMOFOX: server, CAMOUFOX_EXECUTABLE_PATH: program } = desktop;
  if (!starter || !server || !program || ![starter, server, program].every(existsSync)) return { missing: 'The agents have no browser: this app was built without one.' };
  // The starter gives the browser itself a home of its own in this folder.
  const at = layout(dir);
  return { argv: [node, starter], cwd: at.oma, env: { ...desktop, LANG: 'C', ...homeEnv(at.camofox), OMA_BROKER_DIR: broker, CAMOFOX_URL: `http://127.0.0.1:${ports.camofox}` } };
}

export function limitsPart({ dir, agentDir }: StartRequest, desktop: Settings, windows = process.platform === 'win32'): Extra {
  if (windows) return { missing: 'Heavy work of the agents has no limits: they are not built for Windows yet.' };
  const { runtime } = readJson<{ runtime?: { repoDir?: string; commands?: { hermes?: string } } }>(join(agentDir, 'manifest.json'), {});
  const hermes = runtime?.commands?.hermes, home = layout(dir).agentHome;
  if (!hermes || !runtime.repoDir || !existsSync(join(agentDir, runtime.repoDir, 'hermes_cli', 'oma_desktop', '__main__.py'))) {
    return { missing: 'Heavy work of the agents has no limits: this app was built without them.' };
  }
  return { argv: [join(agentDir, hermes), '--run-module', 'hermes_cli.oma_desktop'], cwd: home, env: { ...desktop, LANG: 'C', ...homeEnv(home), HERMES_HOME: home } };
}

/** The agents' commands always need the sandbox here. Without its runtime, or PowerShell on Windows, none of them runs, and the Console has to say so. */
export const sandboxState = (desktop: Settings) => desktop.OMA_DESKTOP_SRT || desktop.OMA_DESKTOP_SHELL ? { enabled: true }
  : { enabled: true, available: false, reason: 'This copy of OMA has no sandbox, so agents can’t run commands. Install OMA again.' };

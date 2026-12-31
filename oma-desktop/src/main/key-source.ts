/**
 * For a build that brings its own AI and tool keys, such as a test build. The usual app has none: the Console asks the person for
 * their own at the first start. Keys that a build brings are the JSON object that OMA Cloud sends to a new machine
 * (`oma configure-agents --settings-stdin`, docs/hosting-controller.md): a model key and a tools key for this installation only.
 * The app passes it on to the agents and keeps no copy.
 */
import { lstatSync, readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { TryAgain } from './engine';

export type AgentSettings = Record<string, string | boolean>;
export type Installation = { id: string; secret: string; appVersion: string };
export interface KeySource { read(installation: Installation, stopped?: AbortSignal): Promise<AgentSettings> }

const names = new Set(['provider', 'modelId', 'baseUrl', 'modelKey', 'reasoningEffort', 'composioUrl', 'composioKey', 'composioHeader', 'hostKeys']);
const limit = 4096; // bytes, as in oma-console/scripts/owner-bootstrap.ts

/** An answer with anything unexpected is refused whole. The message never has a value in it. */
export function checkSettings(text: string): AgentSettings {
  let value: unknown;
  try { value = Buffer.byteLength(text) > limit ? undefined : JSON.parse(text); } catch { /* refused below */ }
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('The agent settings are not one short JSON object.');
  const settings = Object.fromEntries(Object.entries(value).filter(([, entry]) => entry !== null));
  for (const [name, entry] of Object.entries(settings)) {
    if (!names.has(name) || typeof entry !== (name === 'hostKeys' ? 'boolean' : 'string')) throw new Error(`The agent settings have a wrong field: ${name.slice(0, 40)}.`);
  }
  // With these, OMA doesn't ask the person for any. So one that is missing would never be filled in.
  for (const name of ['provider', 'modelId', 'modelKey', 'composioKey']) if (!settings[name]) throw new Error(`The agent settings have no ${name}.`);
  return settings as AgentSettings;
}

/** The start of an answer: enough to see that it is too long. Something on the way to the server could send without an end. */
async function shortText({ body }: Response): Promise<string> {
  const parts: Uint8Array[] = [];
  let size = 0;
  for await (const part of (body ?? []) as AsyncIterable<Uint8Array>) {
    parts.push(part);
    if ((size += part.length) > limit) break; // This also ends the download.
  }
  return Buffer.concat(parts).toString();
}

/** What a server says when it can't answer now: too slow, too many questions, or a fault of its own. */
const notNow = (status: number) => status >= 500 || [408, 425, 429].includes(status);

/** One HTTPS request to OMA's server. README.md describes what the server has to answer; it doesn't exist yet. */
export function serverKeys(address: string, request: typeof fetch = fetch): KeySource {
  const url = new URL('v1/desktop/installations', address.endsWith('/') ? address : `${address}/`);
  if (url.protocol !== 'https:' || url.username || url.password) throw new Error('The key server needs a plain https:// address.');
  return {
    async read({ id, secret, appVersion }, stopped) {
      let answer: Response, text: string;
      try {
        answer = await request(url, {
          method: 'POST', redirect: 'error', signal: AbortSignal.any([AbortSignal.timeout(30_000), ...(stopped ? [stopped] : [])]),
          headers: { Authorization: `Bearer ${secret}`, 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({ installationId: id, appVersion, platform: process.platform, arch: process.arch }),
        });
        text = await shortText(answer);
      } catch (error) { // No network yet, no address for the name, or no answer in time.
        const { name, cause } = error as Error, { code } = (cause ?? {}) as NodeJS.ErrnoException;
        throw new TryAgain(`The key server can't be reached (${code ?? name}).`, { cause: error });
      }
      if (!answer.ok) throw new (notNow(answer.status) ? TryAgain : Error)(`The key server answered ${answer.status}.`);
      return checkSettings(text);
    },
  };
}

/** Development and test builds only: a file that nobody else on this computer can read. */
export function fileKeys(path: string): KeySource {
  return {
    async read() {
      const info = lstatSync(path);
      if (!info.isFile() || (process.platform !== 'win32' && info.mode & 0o077)) throw new Error('The developer settings must be a private file (chmod 600).');
      return checkSettings(readFileSync(path, 'utf8'));
    },
  };
}

/**
 * Undefined for the usual app: people give their own keys. A test build (packaging/README.md) has `testKeysFile` in its package.json:
 * a file in the home folder of the person who tests it. So the app has no key in it, and on any other Mac it doesn't open.
 */
export function chooseKeySource({ packaged, server, file, testFile, home = homedir() }:
  { packaged: boolean; server?: string; file?: string; testFile?: string; home?: string }): KeySource | undefined {
  if (file && !packaged) return fileKeys(file);
  if (testFile) return fileKeys(join(home, testFile));
  return server ? serverKeys(server) : undefined;
}

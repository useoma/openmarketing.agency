/** Small file helpers: private folders, and files that are replaced whole or not at all. */
import { chmodSync, mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";

/** A folder only this user can open. The agent refuses a home with any other mode. */
export function privateFolder(path: string): void {
  mkdirSync(path, { recursive: true, mode: 0o700 });
  chmodSync(path, 0o700);
}

export function writePrivateFile(path: string, content: string | Uint8Array): void {
  const staged = `${path}.${process.pid}.tmp`;
  writeFileSync(staged, content, { mode: 0o600 });
  renameSync(staged, path);
}

/** The parsed file, or undefined when it is missing or isn't JSON. */
export function readJson(path: string): unknown {
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch {
    return undefined;
  }
}

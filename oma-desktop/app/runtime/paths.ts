/** Where the app's own files and the owner's data live. Nothing is ever written under `resources`. */
import { join } from "node:path";

export interface AppPaths {
  /** The agent release: launcher, Python, tools. */
  release: string;
  /** The Console's standalone server. */
  console: string;
  /** oma-cli/runtime/bootstrap.py, copied at build time. */
  bootstrap: string;
  data: string;
  agentHome: string;
  consoleData: string;
  staticFiles: string;
  keys: string;
  logs: string;
}

export function appPaths(resources: string, data: string): AppPaths {
  return {
    release: join(resources, "agent"),
    console: join(resources, "console"),
    bootstrap: join(resources, "bootstrap.py"),
    data,
    agentHome: join(data, "agent"),
    consoleData: join(data, "console"),
    staticFiles: join(data, "static"),
    keys: join(data, "keys"),
    logs: join(data, "logs"),
  };
}

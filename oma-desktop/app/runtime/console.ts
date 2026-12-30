/** The Console's own server, run by the Node inside Electron, and its host-only owner commands. */
import { existsSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import type { AgentKeys } from "./agent.ts";
import { runCommand } from "./command.ts";
import { writePrivateFile } from "./files.ts";
import type { AppPaths } from "./paths.ts";
import type { Ports } from "./ports.ts";
import type { Service } from "./processes.ts";

export const consoleOrigin = (ports: Ports) => `http://localhost:${ports.console}`;

/** On macOS the app's Helper runs Node without a second Dock icon, as in Presenton's desktop app. */
export function nodeProgram(execPath: string, platform: NodeJS.Platform): string {
  if (platform !== "darwin") return execPath;
  const helper = `${basename(execPath)} Helper`;
  const path = join(dirname(execPath), "..", "Frameworks", `${helper}.app`, "Contents", "MacOS", helper);
  return existsSync(path) ? path : execPath;
}

/** The settings oma-cli/src/native-compose.ts gives the Console's container, without the app manager's. */
function consoleEnv(paths: AppPaths, ports: Ports): Record<string, string> {
  return {
    ELECTRON_RUN_AS_NODE: "1", NODE_ENV: "production", NEXT_TELEMETRY_DISABLED: "1", PATH: "/usr/bin:/bin", LANG: "C",
    OMA_ENVIRONMENT: "production", OMA_CONSOLE_DB_ROLLBACK: "1",
    HOSTNAME: "127.0.0.1", PORT: String(ports.console), OMA_CONSOLE_PORT: String(ports.console),
    OMA_APP_URL: consoleOrigin(ports), OMA_CORS_ORIGINS: "[]", OMA_COOKIE_SECURE: "false", OMA_DOCS_ENABLED: "true",
    // The app creates the owner itself (OwnerCommands), so no other program on this computer can take the only account.
    OMA_REGISTRATION_ENABLED: "false",
    OMA_DATA_DIR: paths.consoleData, OMA_STATIC_DIR: paths.staticFiles,
    OMA_AGENT_URL: `http://127.0.0.1:${ports.gateway}`, OMA_AGENT_API_KEY_FILE: join(paths.keys, "gateway.key"),
    OMA_WORKSPACE_URL: `http://127.0.0.1:${ports.workspace}`, OMA_WORKSPACE_API_KEY_FILE: join(paths.keys, "workspace.key"),
  };
}

export function consoleService(paths: AppPaths, ports: Ports, keys: AgentKeys, node: string): Service {
  writePrivateFile(join(paths.keys, "gateway.key"), keys.gateway);
  writePrivateFile(join(paths.keys, "workspace.key"), keys.workspace);
  return {
    argv: [node, "--require", "./compose-startup.cjs", "server.js"], cwd: paths.console, env: consoleEnv(paths, ports),
    log: join(paths.logs, "console.log"),
    ready: async (signal) => {
      const response = await fetch(`http://127.0.0.1:${ports.console}/health/ready`, { signal, redirect: "error" });
      await response.body?.cancel();
      return response.ok;
    },
  };
}

export interface OwnerCommands {
  exists(): Promise<boolean>;
  register(email: string, password: string): Promise<"registered" | "invalid-input" | "already-registered">;
  /** Also signs out every session and ends the MCP keys, so it is only for a password the app can no longer read. */
  resetPassword(password: string): Promise<void>;
}

/** The host-only commands `oma register` and `oma reset-password` use (oma-console/scripts/owner-bootstrap.ts). */
export function ownerCommands(paths: AppPaths, ports: Ports, node: string, signal: AbortSignal): OwnerCommands {
  const prefix = "oma-owner-bootstrap-v1:";
  const run = async (action: string, input?: object) => {
    const { code, stdout } = await runCommand("account setup", [node, join(".owner-bootstrap", "scripts", "owner-bootstrap.js"), action],
      { cwd: paths.console, env: consoleEnv(paths, ports), log: join(paths.logs, "setup.log"), timeout: 60_000, signal,
        ...(input && { stdin: JSON.stringify(input) }) });
    if (code !== 0 || !stdout.startsWith(prefix)) throw new Error("OMA's account could not be opened.");
    return stdout.slice(prefix.length).trim();
  };
  return {
    exists: async () => await run("status") === "ready",
    register: async (email, password) => {
      const reply = await run("register", { email, password });
      if (reply === "registered" || reply === "invalid-input" || reply === "already-registered") return reply;
      throw new Error("OMA's account could not be created.");
    },
    resetPassword: async (password) => {
      if (await run("reset-password", { password }) !== "password-reset") throw new Error("OMA's account could not be opened.");
    },
  };
}

/**
 * The agent's setup and its three services, run the way `prepare()` and `start()` in oma-cli/src/native-agent.ts run
 * them. Desktop has no session sandbox and no app manager, which that file supports by leaving their settings out.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { runCommand } from "./command.ts";
import { privateFolder, readJson, writePrivateFile } from "./files.ts";
import type { AppPaths } from "./paths.ts";
import type { Ports } from "./ports.ts";
import type { Service } from "./processes.ts";

export interface AgentKeys { gateway: string; workspace: string; dashboard: string }
export type AgentServiceName = "gateway" | "kanban" | "workspace";

interface Release { hermes: string; python: string; sitePackages: string; repo: string; tools: string; revision: string }

export function readRelease(folder: string): Release {
  const manifest = readJson(join(folder, "manifest.json")) as { runtime?: {
    storePython: string; sitePackages: string; repoDir: string; toolsDir?: string; commands: { hermes: string } } } | undefined;
  if (!manifest?.runtime) throw new Error("The agent's files are missing from this app. Install OMA again.");
  const { storePython, sitePackages, repoDir, toolsDir = "tools", commands } = manifest.runtime;
  return { hermes: join(folder, commands.hermes), python: join(folder, storePython), sitePackages: join(folder, sitePackages),
    repo: join(folder, repoDir), tools: join(folder, toolsDir), revision: readFileSync(join(folder, "oma-source-revision"), "utf8").trim() };
}

function agentEnv(paths: AppPaths, release: Release, ports: Ports): Record<string, string> {
  const home = paths.agentHome;
  return { HOME: home, HERMES_HOME: home, PATH: "/usr/local/bin:/usr/bin:/bin", LANG: "C",
    HERMES_INSTALL_ROOT: release.repo, HERMES_RUNTIME_DIR: release.tools, XDG_CACHE_HOME: join(home, ".cache"),
    PYTHONPYCACHEPREFIX: join(home, ".cache", "hermes-pycache"), OMA_GATEWAY_PORT: String(ports.gateway), OMA_MAINTENANCE_QUEUE: "1" };
}

/** Runs oma-cli's bootstrap.py on the release's own Python: `-I` keeps the owner's Python settings and packages out. */
const bootstrapLoader = [
  "import os, site, sys",
  "os.umask(0o077)",
  "site.addsitedir(sys.argv[1])",
  "sys.path.insert(0, sys.argv[2])",
  "del sys.argv[1:3]",
  'exec(compile(sys.stdin.read(), "<oma bootstrap>", "exec"), {"__name__": "__main__"})',
].join("\n");

interface SetupRecord { ready?: boolean; packagesFor?: string }

/** Writes the agent's settings and keys, seeds its workspace, and returns the keys. Safe to run on every launch. */
export async function prepareAgent(paths: AppPaths, ports: Ports, signal: AbortSignal): Promise<AgentKeys> {
  privateFolder(paths.agentHome);
  const release = readRelease(paths.release), env = agentEnv(paths, release, ports), cwd = paths.agentHome;
  const record = join(paths.data, "agent-setup.json");
  const done = (readJson(record) ?? {}) as SetupRecord;
  const shared = { cwd, env, signal, log: join(paths.logs, "setup.log") };
  const bootstrap = (...args: string[]) => runCommand("agent setup",
    [release.python, "-I", "-B", "-c", bootstrapLoader, release.sitePackages, release.repo, ...args],
    { ...shared, timeout: 60_000, stdin: readFileSync(paths.bootstrap) });

  // Only a first setup may create keys. Later, a missing key means damaged data, which new keys would hide.
  const native = await bootstrap("--native", ...(done.ready ? [] : ["--provision-missing"]));
  if (native.code !== 0) {
    throw new Error(done.ready ? "The agent's saved keys are missing or damaged." : "The agent could not be set up in OMA's data folder.");
  }
  const seed = await runCommand("agent workspace setup", [release.hermes, "--run-module", "hermes_cli.oma_campaigns.standalone", "seed",
    "--install-dir", release.repo, "--ensure-maintenance"], { ...shared, timeout: 120_000 });
  if (seed.code !== 0) throw new Error("The agent's workspace could not be prepared.");

  let packagesFor = done.packagesFor;
  if (packagesFor !== release.revision) {
    // A new version needs the Python packages of the plugins the owner turned on. Without them the agent still works,
    // so a failure (no internet) is left for the next launch.
    const sync = await runCommand("agent package setup", [release.hermes, "--run-module", "hermes_cli.venv_sync", "--release",
      "--project-root", release.repo, "--json"], { ...shared, timeout: 30 * 60_000 });
    if (sync.code === 0) packagesFor = release.revision;
  }
  writePrivateFile(record, JSON.stringify({ ready: true, ...(packagesFor && { packagesFor }) } satisfies SetupRecord));

  const read = await bootstrap("--read-native-credentials");
  if (read.code !== 0) throw new Error("The agent's saved keys are missing or damaged.");
  const { gateway, workspace } = JSON.parse(read.stdout) as { gateway: string; workspace: string };
  return { gateway, workspace, dashboard: readFileSync(join(paths.agentHome, ".oma-dashboard-token"), "utf8").trim() };
}

/** Ready means the service answers with its own data, so another program on the port doesn't pass for it. */
async function answers(url: string, headers: Record<string, string>, signal: AbortSignal, isOurs: (body: Record<string, unknown>) => boolean) {
  const response = await fetch(url, { headers, signal, redirect: "error" });
  if (response.ok) return isOurs(await response.json() as Record<string, unknown>);
  await response.body?.cancel();
  return false;
}

export function agentServices(paths: AppPaths, ports: Ports, keys: AgentKeys, consoleUrl: string): Record<AgentServiceName, Service> {
  const release = readRelease(paths.release), home = paths.agentHome;
  const env = { ...agentEnv(paths, release, ports), OMA_STATIC_DIR: paths.staticFiles, OMA_CONSOLE_URL: consoleUrl,
    OMA_EXTERNAL_MCP_ENDPOINTS_FILE: join(paths.data, "external-mcp-endpoints.json") };
  const local = (port: number, path: string) => `http://127.0.0.1:${port}${path}`;
  const service = (name: AgentServiceName, args: string[], extra: Record<string, string>, ready: Service["ready"]): Service =>
    ({ argv: [release.hermes, ...args], cwd: home, env: { ...env, ...extra }, log: join(paths.logs, `${name}.log`), ready });
  return {
    gateway: service("gateway", ["gateway", "run"],
      { API_SERVER_ENABLED: "true", API_SERVER_HOST: "127.0.0.1", API_SERVER_PORT: String(ports.gateway) },
      (signal) => answers(local(ports.gateway, "/v1/models"), { Authorization: `Bearer ${keys.gateway}` }, signal, (body) => Array.isArray(body.data))),
    kanban: service("kanban", ["serve", "--host", "127.0.0.1", "--port", String(ports.kanban)],
      { HERMES_DASHBOARD_SESSION_TOKEN: `file:${join(home, ".oma-dashboard-token")}` },
      (signal) => answers(local(ports.kanban, "/api/plugins/kanban/boards"), { "X-Hermes-Session-Token": keys.dashboard }, signal, (body) => Array.isArray(body.boards))),
    workspace: service("workspace", ["--run-module", "hermes_cli.oma_workspace.server"],
      { OMA_WORKSPACE_HOST: "127.0.0.1", OMA_WORKSPACE_PORT: String(ports.workspace), HERMES_DASHBOARD_PORT: String(ports.kanban),
        OMA_WORKSPACE_API_KEY_FILE: join(home, ".oma", "workspace.key") },
      (signal) => answers(local(ports.workspace, "/health"), { Authorization: `Bearer ${keys.workspace}` }, signal, (body) => body.status === "ok")),
  };
}

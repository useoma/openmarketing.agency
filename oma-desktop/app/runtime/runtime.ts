/** Everything OMA runs on this computer: set up in order, started together, stopped together. */
import { join } from "node:path";
import { agentServices, prepareAgent } from "./agent.ts";
import { consoleOrigin, consoleService, ownerCommands, type OwnerCommands } from "./console.ts";
import { privateFolder } from "./files.ts";
import type { AppPaths } from "./paths.ts";
import { choosePorts } from "./ports.ts";
import { endAll, Supervisor } from "./processes.ts";

export type Step = "setup" | "start";

export class Runtime {
  readonly #paths: AppPaths;
  readonly #node: string;
  readonly #marks: readonly string[];
  readonly #stopping = new AbortController();
  readonly #supervisor: Supervisor;

  constructor(paths: AppPaths, node: string, onFailed: (service: string) => void) {
    this.#paths = paths;
    this.#node = node;
    this.#marks = [`HERMES_HOME=${paths.agentHome}`, `OMA_DATA_DIR=${paths.consoleData}`];
    this.#supervisor = new Supervisor({ marks: this.#marks, onFailed });
  }

  async start(onStep: (step: Step) => void): Promise<{ origin: string; owner: OwnerCommands }> {
    const paths = this.#paths, { signal } = this.#stopping;
    for (const folder of [paths.data, paths.keys, paths.logs, paths.consoleData, paths.staticFiles]) privateFolder(folder);
    // Before the ports are checked: a service left by a crash still holds its own.
    await endAll(this.#marks);
    const ports = await choosePorts(join(paths.data, "ports.json")), origin = consoleOrigin(ports);
    onStep("setup");
    const keys = await prepareAgent(paths, ports, signal);
    onStep("start");
    // None needs another to become ready.
    await Promise.all([
      ...Object.entries(agentServices(paths, ports, keys, origin)),
      ["Console", consoleService(paths, ports, keys, this.#node)] as const,
    ].map(([name, service]) => this.#supervisor.start(name, service)));
    return { origin, owner: ownerCommands(paths, ports, this.#node, signal) };
  }

  async stop(): Promise<void> {
    this.#stopping.abort();
    await this.#supervisor.stop();
  }
}

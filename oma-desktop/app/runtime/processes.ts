/** Starts OMA's local services, waits until each answers, restarts one that stops, and ends them all with the app. */
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { closeSync, openSync, renameSync, statSync } from "node:fs";
import { setTimeout as delay } from "node:timers/promises";

export interface Service {
  argv: readonly [string, ...string[]];
  cwd: string;
  /** The whole environment. Nothing of the app's own is added, so agents never receive the owner's unrelated keys. */
  env: Record<string, string>;
  log: string;
  ready: (signal: AbortSignal) => Promise<boolean>;
}

export interface SupervisorOptions {
  /** `NAME=value` settings that only processes working on this data have. */
  marks: readonly string[];
  /** A service stopped for good, after its restarts. */
  onFailed: (name: string) => void;
  readyTimeout?: number;
  stopTimeout?: number;
  restartDelays?: readonly number[];
  /** A service that ran this long starts again with all its restarts. */
  steadyAfter?: number;
}

const maxLogBytes = 5 * 1024 * 1024;

function openLog(path: string): number {
  if ((statSync(path, { throwIfNoEntry: false })?.size ?? 0) > maxLogBytes) renameSync(path, `${path}.old`);
  return openSync(path, "a", 0o600);
}

/** Every service leads its own process group. */
function signalGroup(pid: number, signal: NodeJS.Signals | 0): boolean {
  try {
    process.kill(-pid, signal);
    return true;
  } catch {
    return false;
  }
}

const alive = (pid: number) => {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
};

/** Asks the processes to end, then ends those that are left. */
async function endProcesses(pids: readonly number[], timeout: number): Promise<void> {
  const signal = (name: NodeJS.Signals) => {
    for (const pid of pids) {
      if (!signalGroup(pid, name) && alive(pid)) process.kill(pid, name);
    }
  };
  signal("SIGTERM");
  const deadline = Date.now() + timeout;
  while (pids.some((pid) => alive(pid) || signalGroup(pid, 0)) && Date.now() < deadline) await delay(50);
  signal("SIGKILL");
}

/**
 * Every running process that works on this data. The agent starts campaign workers and plugin installs in sessions of
 * their own, so they survive a restart of the service that started them. Their environment still names OMA's folder.
 */
function processesOf(marks: readonly string[]): number[] {
  const listing = execFileSync("ps", ["axeww", "-o", "pid=,command="],
    { env: { LC_ALL: "C", PATH: "/usr/bin:/bin" }, encoding: "utf8", maxBuffer: 256 * 1024 * 1024 });
  return listing.split("\n").filter((line) => marks.some((mark) => `${line} `.includes(` ${mark} `) || line.includes(` ${mark}/`)))
    .map((line) => Number.parseInt(line, 10));
}

/** Ends everything that works on this data, also what a crashed app left running. Returns how many processes there were. */
export async function endAll(marks: readonly string[], timeout = 15_000): Promise<number> {
  const found = processesOf(marks);
  if (found.length) await endProcesses(found, timeout);
  const late = found.length ? processesOf(marks) : []; // Started by one of them while it was ending.
  if (late.length) await endProcesses(late, 0);
  return found.length;
}

export class Supervisor {
  readonly #options: Required<SupervisorOptions>;
  readonly #running = new Map<string, number>();
  readonly #stopping = new AbortController();

  constructor(options: SupervisorOptions) {
    this.#options = { readyTimeout: 90_000, stopTimeout: 15_000, restartDelays: [1_000, 5_000, 15_000], steadyAfter: 10 * 60_000, ...options };
  }

  /** Starts a service and waits until it answers. From then on it is kept running. */
  async start(name: string, service: Service): Promise<void> {
    const child = this.#spawn(name, service);
    try {
      await this.#untilReady(name, service, child);
    } catch (error) {
      await this.#end(name, child);
      throw error;
    }
    void this.#keepRunning(name, service, child);
  }

  /** Ends every service and what they started. Nothing starts again afterwards. */
  async stop(): Promise<void> {
    this.#stopping.abort();
    await Promise.all([endProcesses([...this.#running.values()], this.#options.stopTimeout), endAll(this.#options.marks, this.#options.stopTimeout)]);
    this.#running.clear();
  }

  #spawn(name: string, service: Service): ChildProcess {
    this.#stopping.signal.throwIfAborted();
    const log = openLog(service.log);
    try {
      const [command, ...args] = service.argv;
      const child = spawn(command, args, { cwd: service.cwd, env: service.env, detached: true, stdio: ["ignore", log, log] });
      child.on("error", () => {}); // `exitCode` and `pid` tell the rest: there is no process to wait for.
      if (child.pid) this.#running.set(name, child.pid);
      return child;
    } finally {
      closeSync(log);
    }
  }

  async #untilReady(name: string, service: Service, child: ChildProcess): Promise<void> {
    const deadline = Date.now() + this.#options.readyTimeout;
    while (Date.now() < deadline) {
      this.#stopping.signal.throwIfAborted();
      if (!child.pid || child.exitCode !== null || child.signalCode !== null) throw new Error(`OMA's ${name} stopped while it was starting.`);
      if (await service.ready(AbortSignal.timeout(2_000)).catch(() => false)) return;
      await delay(150);
    }
    throw new Error(`OMA's ${name} did not answer in time.`);
  }

  async #end(name: string, child: ChildProcess): Promise<void> {
    if (child.pid) await endProcesses([child.pid], this.#options.stopTimeout);
    if (this.#running.get(name) === child.pid) this.#running.delete(name);
  }

  async #keepRunning(name: string, service: Service, first: ChildProcess): Promise<void> {
    let child = first, attempt = 0, since = Date.now();
    for (;;) {
      if (child.exitCode === null && child.signalCode === null) await new Promise((resolve) => child.once("exit", resolve));
      if (this.#stopping.signal.aborted) return;
      await this.#end(name, child); // What it had started may still hold its port.
      if (Date.now() - since > this.#options.steadyAfter) attempt = 0;
      for (;;) {
        const wait = this.#options.restartDelays[attempt++];
        if (wait === undefined) return this.#options.onFailed(name);
        try {
          await delay(wait, undefined, { signal: this.#stopping.signal });
          child = this.#spawn(name, service);
          since = Date.now();
          await this.#untilReady(name, service, child);
          break;
        } catch {
          if (this.#stopping.signal.aborted) return;
          await this.#end(name, child);
        }
      }
    }
  }
}

/** Runs one helper command to its end. Its output goes to the log only when it fails, and its input never does. */
import { spawn } from "node:child_process";
import { appendFileSync } from "node:fs";

export interface CommandOptions {
  cwd: string;
  env: Record<string, string>;
  log: string;
  timeout: number;
  signal: AbortSignal;
  stdin?: string | Uint8Array;
}

const maxOutput = 256 * 1024;

export function runCommand(name: string, argv: readonly [string, ...string[]], options: CommandOptions): Promise<{ code: number | null; stdout: string }> {
  const { cwd, env, log, timeout, signal, stdin } = options;
  return new Promise((resolve, reject) => {
    const [command, ...args] = argv;
    const child = spawn(command, args, { cwd, env, stdio: "pipe", signal: AbortSignal.any([signal, AbortSignal.timeout(timeout)]) });
    let stdout = "", stderr = "";
    child.stdout.setEncoding("utf8").on("data", (text: string) => { stdout = (stdout + text).slice(-maxOutput); });
    child.stderr.setEncoding("utf8").on("data", (text: string) => { stderr = (stderr + text).slice(-maxOutput); });
    child.stdin.on("error", () => {}); // It may end without reading its input.
    child.stdin.end(stdin ?? "");
    child.once("error", (error) => reject(signal.aborted ? signal.reason : new Error(`OMA's ${name} could not finish.`, { cause: error })));
    child.once("close", (code) => {
      if (code !== 0) appendFileSync(log, `[${new Date().toISOString()}] ${name}: exit ${code}\n${stderr.trim()}\n`, { mode: 0o600 });
      resolve({ code, stdout });
    });
  });
}

import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { setTimeout as delay } from "node:timers/promises";
import { endAll, Supervisor, type Service } from "../app/runtime/processes.ts";

const folder = () => mkdtempSync(join(tmpdir(), "oma-processes-"));
const alive = (pid: number) => { try { process.kill(pid, 0); return true; } catch { return false; } };
const pids = (path: string) => existsSync(path) ? readFileSync(path, "utf8").trim().split("\n").map(Number) : [];

async function until(check: () => boolean, what: string) {
  const deadline = Date.now() + 5_000;
  while (!check()) {
    if (Date.now() > deadline) assert.fail(`timed out: ${what}`);
    await delay(20);
  }
}

/** A service that writes its process ID to `pids`, then runs `script`. Ready once it wrote it. */
function service(dir: string, script: string, ready?: Service["ready"]): Service {
  const file = join(dir, "pids");
  return { argv: [process.execPath, "-e", `require("node:fs").appendFileSync(${JSON.stringify(file)}, process.pid + "\\n");${script}`],
    cwd: dir, env: { PATH: "/usr/bin:/bin", HERMES_HOME: dir }, log: join(dir, "log"), ready: ready ?? (async () => existsSync(file)) };
}
const forever = "setInterval(() => {}, 1000);";

function supervisor(dir: string, options: Partial<ConstructorParameters<typeof Supervisor>[0]> = {}) {
  const failed: string[] = [];
  const it = new Supervisor({ marks: [`HERMES_HOME=${dir}`], onFailed: (name) => failed.push(name), restartDelays: [10, 10, 10],
    stopTimeout: 500, readyTimeout: 3_000, ...options });
  return { it, failed };
}

test("starts a service again after it stops", async () => {
  const dir = folder(), { it, failed } = supervisor(dir);
  await it.start("demo", service(dir, forever));
  process.kill(pids(join(dir, "pids"))[0]!, "SIGKILL");
  await until(() => pids(join(dir, "pids")).length === 2, "a second process");
  await it.stop();
  assert.deepEqual(failed, []);
  assert.ok(!pids(join(dir, "pids")).some(alive));
});

test("gives up after three restarts and says so once", async () => {
  const dir = folder(), { it, failed } = supervisor(dir);
  await it.start("demo", service(dir, "setTimeout(() => process.exit(1), 300);"));
  await until(() => failed.length > 0, "giving up");
  assert.deepEqual(failed, ["demo"]);
  assert.equal(pids(join(dir, "pids")).length, 4);
  await it.stop();
});

test("stopping ends what a service started, even when it ignores the request", async () => {
  const dir = folder(), { it } = supervisor(dir);
  const child = `require("node:child_process").spawn(process.execPath, ["-e", ${JSON.stringify(
    `require("node:fs").appendFileSync(${JSON.stringify(join(dir, "pids"))}, process.pid + "\\n"); process.on("SIGTERM", () => {}); ${forever}`)}]);`;
  await it.start("demo", service(dir, child + forever, async () => pids(join(dir, "pids")).length === 2));
  await it.stop();
  await until(() => !pids(join(dir, "pids")).some(alive), "both processes to end");
});

test("nothing starts again once stopping began", async () => {
  const dir = folder(), { it, failed } = supervisor(dir, { restartDelays: [400, 400, 400] });
  await it.start("demo", service(dir, "setTimeout(() => process.exit(1), 300);"));
  await until(() => !alive(pids(join(dir, "pids"))[0]!), "the service to stop");
  await delay(50); // It waits to start again.
  await it.stop();
  await delay(500);
  assert.equal(pids(join(dir, "pids")).length, 1);
  assert.deepEqual(failed, []);
  await assert.rejects(it.start("late", service(dir, forever)));
});

test("a service that stops, is missing or never answers fails its start", async () => {
  const dir = folder(), { it } = supervisor(dir, { readyTimeout: 400 });
  const never = async () => false;
  await assert.rejects(it.start("demo", service(dir, "process.exit(1)", never)), /stopped while it was starting/);
  await assert.rejects(it.start("demo", { ...service(dir, ""), argv: [join(dir, "missing")] }), /stopped while it was starting/);
  await assert.rejects(it.start("demo", service(dir, forever, never)), /did not answer in time/);
  assert.ok(!pids(join(dir, "pids")).some(alive));
});

test("a service gets its own environment only", async () => {
  const dir = folder(), { it } = supervisor(dir), out = join(dir, "env");
  process.env.OMA_TEST_SECRET = "owner's own key";
  await it.start("demo", service(dir, `require("node:fs").writeFileSync(${JSON.stringify(out)}, JSON.stringify(process.env));${forever}`, async () => existsSync(out)));
  await until(() => readFileSync(out, "utf8").length > 0, "the environment");
  assert.deepEqual(Object.keys(JSON.parse(readFileSync(out, "utf8"))), ["PATH", "HERMES_HOME"]);
  await it.stop();
});

test("stopping also ends work that a service started in a session of its own", async () => {
  const dir = folder(), { it } = supervisor(dir);
  const detached = `require("node:child_process").spawn(process.execPath, ["-e", ${JSON.stringify(
    `require("node:fs").appendFileSync(${JSON.stringify(join(dir, "pids"))}, process.pid + "\\n");${forever}`)}], { detached: true, stdio: "ignore" }).unref();`;
  await it.start("demo", service(dir, detached + forever, async () => pids(join(dir, "pids")).length === 2));
  await it.stop();
  await until(() => !pids(join(dir, "pids")).some(alive), "both processes to end");
});

test("ends what a crashed app left running, and nothing that belongs to other data", async () => {
  const data = join(folder(), "Application Support", "agent");
  const start = (home: string) => spawn(process.execPath, ["-e", forever], { detached: true, stdio: "ignore", env: { HERMES_HOME: home } });
  const left = start(data), profile = start(join(data, "profiles", "maintenance")), other = start(`${data}-2`);
  try {
    await delay(50);
    assert.equal(await endAll([`HERMES_HOME=${data}`], 2_000), 2);
    await until(() => left.signalCode !== null && profile.signalCode !== null, "the leftovers to end");
    assert.ok(alive(other.pid!));
    assert.equal(await endAll([`HERMES_HOME=${data}`]), 0);
  } finally {
    other.kill("SIGKILL");
  }
});

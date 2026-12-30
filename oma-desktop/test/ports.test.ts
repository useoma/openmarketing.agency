import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { choosePorts, portIsFree } from "../app/runtime/ports.ts";

const file = () => join(mkdtempSync(join(tmpdir(), "oma-ports-")), "ports.json");
const free = async () => true;

test("keeps the ports of the first launch", async () => {
  const path = file();
  const first = await choosePorts(path, async (port) => port !== 23000);
  assert.equal(first.console, 23010);
  // 23000 is free again, but signed-in tools know the Console at 23010.
  assert.deepEqual(await choosePorts(path, free), first);
});

test("moves only the port another program took, and remembers it", async () => {
  const path = file();
  const first = await choosePorts(path, free);
  const second = await choosePorts(path, async (port) => port !== first.gateway);
  assert.deepEqual(second, { ...first, gateway: first.gateway + 10 });
  assert.deepEqual(JSON.parse(readFileSync(path, "utf8")), second);
});

test("gives every service its own port, whatever the file says", async () => {
  const path = file();
  writeFileSync(path, JSON.stringify({ console: 28642, gateway: 28642, workspace: "28643", kanban: 80 }));
  const ports = await choosePorts(path, free);
  assert.equal(new Set(Object.values(ports)).size, 4);
  assert.equal(ports.kanban, 29119);
  writeFileSync(path, "not json");
  assert.equal((await choosePorts(path, free)).console, 23000);
});

test("a port in use on either loopback address is not free", async () => {
  for (const host of ["127.0.0.1", "::1"]) {
    const server = createServer();
    await new Promise<void>((resolve) => server.listen(0, host, resolve));
    const { port } = server.address() as { port: number };
    assert.equal(await portIsFree(port), false, host);
    await new Promise((resolve) => server.close(resolve));
    assert.equal(await portIsFree(port), true, host);
  }
});

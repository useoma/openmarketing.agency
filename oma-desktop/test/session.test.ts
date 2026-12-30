import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";
import type { OwnerCommands } from "../app/runtime/console.ts";
import { Account, newPassword, sessionCookie, type Secrets } from "../app/session.ts";

const keychain = (key: number): Secrets => ({
  encrypt: async (text) => Buffer.from([key, ...Buffer.from(text).map((byte) => byte ^ key)]),
  decrypt: async (bytes) => {
    if (bytes[0] !== key) throw new Error("another keychain");
    return Buffer.from(bytes.subarray(1).map((byte) => byte ^ key)).toString();
  },
});

/** A Console with the one account it allows. */
async function fakeConsole(t: TestContext) {
  const state: { owner?: { email: string; password: string }; resets: number } = { resets: 0 };
  const server = createServer(async (request, response) => {
    let body = "";
    for await (const chunk of request) body += chunk;
    const form = new URLSearchParams(body);
    const ok = request.url === "/api/v1/auth/jwt/login" && form.get("username") === state.owner?.email && form.get("password") === state.owner?.password;
    response.writeHead(ok ? 200 : 400).end(JSON.stringify(ok ? { access_token: "token" } : { detail: "LOGIN_BAD_CREDENTIALS" }));
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => server.close());
  const commands: OwnerCommands = {
    exists: async () => state.owner !== undefined,
    register: async (email, password) => {
      if (state.owner) return "already-registered";
      if (!email.includes("@")) return "invalid-input";
      state.owner = { email, password };
      return "registered";
    },
    resetPassword: async (password) => {
      state.resets += 1;
      state.owner!.password = password;
    },
  };
  const file = join(mkdtempSync(join(tmpdir(), "oma-session-")), "owner.json");
  const origin = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
  return { state, file, account: (secrets = keychain(7)) => new Account(file, secrets, origin, commands) };
}

test("asks for an email once, then signs in by itself", async (t) => {
  const { state, file, account } = await fakeConsole(t);
  assert.equal(await account().signIn(), "needs-email");
  assert.equal(await account().register("nobody"), "invalid-email");
  assert.equal(await account().signIn(), "needs-email");
  assert.deepEqual(await account().register("owner@example.com"), { token: "token" });
  assert.deepEqual(await account().signIn(), { token: "token" });
  assert.equal(statSync(file).mode & 0o777, 0o600);
  assert.ok(!readFileSync(file, "utf8").includes(state.owner!.password));
  assert.equal(state.resets, 0);
});

test("a lost keychain doesn't lock the owner out", async (t) => {
  const { state, account } = await fakeConsole(t);
  await account().register("owner@example.com");
  assert.deepEqual(await account(keychain(9)).signIn(), { token: "token" });
  assert.deepEqual(await account(keychain(9)).signIn(), { token: "token" });
  assert.equal(state.resets, 1);
});

test("a password the owner chose is asked for, never replaced", async (t) => {
  const { state, account } = await fakeConsole(t);
  await account().register("owner@example.com");
  state.owner!.password = "their own";
  assert.equal(await account().signIn(), "needs-password");
  assert.equal(state.resets, 0);
});

test("made-up passwords meet the Console's rules", async () => {
  const rules = new URL("../../oma-console/lib/auth/password-policy.ts", import.meta.url).href; // Outside this project's types.
  const { passwordPolicyError } = await import(rules) as { passwordPolicyError: (password: string) => string | null };
  for (let i = 0; i < 200; i++) assert.equal(passwordPolicyError(newPassword()), null);
});

test("the session cookie is for the Console only and ends with its token", () => {
  const token = `x.${Buffer.from(JSON.stringify({ exp: 1_900_000_000 })).toString("base64url")}.y`;
  assert.deepEqual(sessionCookie("http://localhost:23000", token), { url: "http://localhost:23000", name: "oma_access", value: token, path: "/",
    httpOnly: true, secure: false, sameSite: "lax", expirationDate: 1_900_000_000 });
});

import assert from "node:assert/strict";
import { test } from "node:test";
import { afterSignIn, isSignInPage, mayNavigate, newWindow } from "../app/links.ts";

const origin = "http://localhost:23000";

test("OMA's own pages open in the app and other sites in the browser", () => {
  assert.equal(newWindow(`${origin}/preview-files/a`, origin), "app");
  for (const url of ["https://example.com/", "http://localhost:3000/", "http://127.0.0.1:23000/", "https://localhost:23000/",
    "http://localhost:23000@evil.example/", "mailto:a@example.com"]) assert.equal(newWindow(url, origin), "browser", url);
});

test("nothing but web and mail links leaves the app", () => {
  for (const url of ["file:///etc/passwd", "javascript:alert(1)", "about:blank", "ssh://host", "vscode://file/a", "", "nonsense"]) {
    assert.equal(newWindow(url, origin), "block", url);
    assert.equal(mayNavigate(url), false, url);
  }
  // Connecting an MCP tool goes to its provider and back in the same window.
  assert.equal(mayNavigate("https://provider.example/authorize?client_id=1"), true);
});

test("signing in again returns to the page that was asked for, on OMA only", () => {
  assert.ok(isSignInPage(`${origin}/login?next=%2Fcalendar`, origin));
  assert.ok(!isSignInPage("https://provider.example/login", origin));
  assert.equal(afterSignIn(`${origin}/login?next=%2Fcalendar`, origin), `${origin}/calendar`);
  for (const next of ["https://evil.example/", "//evil.example/", "/\\evil.example", ""]) {
    assert.equal(afterSignIn(`${origin}/login?next=${encodeURIComponent(next)}`, origin), `${origin}/campaigns`, next);
  }
});

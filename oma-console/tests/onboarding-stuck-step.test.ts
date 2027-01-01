/** Checks the way from a stopped research step to Approvals, which the console keeps closed until the plan is confirmed. */

import assert from "node:assert/strict";
import Module, { createRequire } from "node:module";
import { test, type TestContext } from "node:test";
import { AppRouterContext } from "next/dist/shared/lib/app-router-context.shared-runtime";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import type { OnboardingProgress } from "../lib/server/onboarding/onboarding-progress";
import { markCelebrated, wasCelebrated, winOf } from "../lib/onboarding/celebration";
import type { Finding } from "../lib/onboarding/onboarding-findings";
import { plainActions } from "../lib/onboarding/plain-actions";
import { setupLaterCookie } from "../lib/onboarding/setup-later";

const require = createRequire(import.meta.url);

function stub(t: TestContext, path: string, exports: object) {
  const file = require.resolve(path);
  const previous = require.cache[file];
  const replacement = new Module(file);
  replacement.exports = exports;
  replacement.loaded = true;
  require.cache[file] = replacement;
  t.after(() => { if (previous) require.cache[file] = previous; else delete require.cache[file]; });
}

test("leaving setup lets the console open, then goes where the button said", async (t) => {
  const cookies: [string, string][] = [];
  stub(t, "next/headers", { cookies: async () => ({ set: (name: string, value: string) => cookies.push([name, value]) }) });
  stub(t, "next/navigation", { redirect: (to: string) => { throw new Error(`to ${to}`); } });
  stub(t, "../lib/auth/dal.ts", { requireUser: async () => ({ id: "owner" }) });
  const file = require.resolve("../app/actions/leave-setup.ts");
  const previous = require.cache[file];
  delete require.cache[file];
  t.after(() => { if (previous) require.cache[file] = previous; else delete require.cache[file]; });
  const { leaveSetup } = require(file) as typeof import("../app/actions/leave-setup");
  for (const [to, path] of [["approvals", "/approvals"], ["chat", "/campaigns?setup=1"], ["https://example.com", "/campaigns"], [null, "/campaigns"]] as const) {
    const form = new FormData();
    if (to) form.set("to", to);
    cookies.length = 0;
    await assert.rejects(leaveSetup(form), { message: `to ${path}` });
    assert.deepEqual(cookies, [[setupLaterCookie, "1"]]);
  }
});

test("a stopped step opens Approvals by leaving setup, since a plain link is sent back to onboarding", (t) => {
  stub(t, "server-only", {});
  const { ProgressView } = require("../app/onboarding/progress/progress-view.tsx") as typeof import("../app/onboarding/progress/progress-view");
  const problem = "This step stopped before it finished, so OMA paused it until you try it again.";
  const progress = {
    phase: "researching", setupRun: "active", site: "example.com", brandName: null, feed: [],
    steps: [{ id: "playbook", label: "Playbook", state: "blocked", now: "", startedAt: 1, completedAt: null, problem }],
  } as unknown as OnboardingProgress;
  const html = renderToStaticMarkup(createElement(AppRouterContext.Provider, { value: {} as never },
    createElement(ProgressView, { initial: progress, site: "example.com" })));
  assert.doesNotMatch(html, /href="\/approvals"/);
  // Once in the alert and once on the step's card.
  const forms = [...html.matchAll(/<form[^>]*>(?:(?!<\/form>)[^])*Open Approvals<\/button><\/form>/g)].map(([form]) => form);
  assert.equal(forms.length, 2);
  for (const form of forms) {
    assert.ok(form.includes(problem));
    assert.match(form, /<input type="hidden" name="to" value="approvals"\/>/);
  }
});

test("the coffee card stands by while the research goes on by itself, and never beside a stop or a finished plan", (t) => {
  stub(t, "server-only", {});
  const { ProgressView } = require("../app/onboarding/progress/progress-view.tsx") as typeof import("../app/onboarding/progress/progress-view");
  const shown = (fields: object) => renderToStaticMarkup(createElement(AppRouterContext.Provider, { value: {} as never },
    createElement(ProgressView, { site: "example.com", initial: {
      phase: "researching", setupRun: "active", site: "example.com", brandName: null, feed: [], campaigns: [], steps: [], ...fields,
    } as unknown as OnboardingProgress }))).includes("Grab a coffee.");
  const step = (state: string) => ({ id: "market", label: "Market", state, now: "", startedAt: 1, completedAt: null, problem: "" });
  assert.equal(shown({ phase: "starting" }), true);
  assert.equal(shown({ steps: [step("running")] }), true);
  assert.equal(shown({ steps: [step("blocked")] }), false);
  assert.equal(shown({ phase: "starting", setupRun: "question" }), false);
  assert.equal(shown({ phase: "review", steps: [step("done")] }), false);
});

test("the research says how many steps are done, and never how long is left", (t) => {
  stub(t, "server-only", {});
  const { ProgressView } = require("../app/onboarding/progress/progress-view.tsx") as typeof import("../app/onboarding/progress/progress-view");
  const shown = (fields: object) => renderToStaticMarkup(createElement(AppRouterContext.Provider, { value: {} as never },
    createElement(ProgressView, { site: "example.com", initial: {
      phase: "researching", setupRun: "active", site: "example.com", brandName: null, feed: [], campaigns: [], steps: [], ...fields,
    } as unknown as OnboardingProgress })));
  const step = (id: string, state: string) => ({ id, label: id, state, now: "", startedAt: 1, completedAt: null, problem: "" });
  const starting = shown({ phase: "starting" });
  const running = shown({ steps: [step("brand", "done"), step("market", "running"), step("posts", "waiting")] });
  assert.match(starting, /Getting started/);
  assert.match(running, />1 of 3 done</);
  for (const html of [starting, running]) assert.doesNotMatch(html, /\d+ ?m(in|inutes)?\b|remaining/);
});

test("OMA's work shows as up to five plain sentences, and what it is after before there is any", (t) => {
  stub(t, "server-only", {});
  const { ProgressView } = require("../app/onboarding/progress/progress-view.tsx") as typeof import("../app/onboarding/progress/progress-view");
  const bubbles = (texts: string[][]) => {
    const html = renderToStaticMarkup(createElement(AppRouterContext.Provider, { value: {} as never },
      createElement(ProgressView, { site: "example.com", initial: {
        phase: "researching", setupRun: "active", site: "example.com", brandName: null, feed: [], campaigns: [],
        steps: [{ id: "market", label: "Market", state: "running", now: "Sizing your market", startedAt: 1, completedAt: null, problem: "" }],
        activity: { items: texts.map(([kind, text], index) => ({ id: String(index), at: index + 1, card: "market", kind, text })),
          totals: { pages: 0, searches: 0, files: 0, images: 0 } },
      } as unknown as OnboardingProgress })));
    return [...html.matchAll(/class="flow-thought"[^>]*><span>([^<]*)</g)].map(([, text]) => text);
  };
  assert.deepEqual(bubbles([]), ["Sizing your market"]);
  assert.deepEqual(bubbles([["search", "Searched for “first”"], ["search", "Searched for “second”"], ["search", "Searched for “third”"], ["page", "Opened example.com"], ["file", "Writing market.md"],
    ["page", "Checked example.com/_next/static/a1"], ["page", "Read producthunt.com/products/adlume"]]),
  ["Looking up second", "Looking up third", "Writing up your market", "Reading your website", "Looking at Product Hunt"]);
});

test("a finished step is celebrated once, and again when it runs again", (t) => {
  const store = new Map<string, string>();
  const before = Object.getOwnPropertyDescriptor(globalThis, "window");
  Object.defineProperty(globalThis, "window", { configurable: true, value: { localStorage: {
    getItem: (key: string) => store.get(key) ?? null, setItem: (key: string, value: string) => { store.set(key, value); } } } });
  t.after(() => { if (before) Object.defineProperty(globalThis, "window", before); else Reflect.deleteProperty(globalThis, "window"); });
  assert.equal(wasCelebrated("brand:5"), false);
  markCelebrated("brand:5");
  assert.equal(wasCelebrated("brand:5"), true);
  assert.equal(wasCelebrated("brand:9"), false);
  assert.deepEqual([...store.values()], ['["brand:5"]']);
});

test("a win says only what was found", () => {
  const win = (fields: Partial<Finding>) => winOf({ step: "brand", title: "", summary: "", tags: [], groups: [], ...fields });
  assert.deepEqual(win({ tags: ["Website", "Blog", "X", "YouTube", "Instagram"] }), { title: "Found you in 5 places", detail: "Website, Blog, X and 2 more" });
  assert.deepEqual(win({ tags: ["Website", "Blog", "X", "YouTube"] }), { title: "Found you in 4 places", detail: "Website, Blog, X and YouTube" });
  assert.deepEqual(win({ step: "market", stats: [{ value: "$97.2B", label: "US footwear", note: "" }] }), { title: "$97.2B", detail: "US footwear" });
  assert.deepEqual(win({ step: "market" }), { title: "Your market is mapped", detail: "" });
  assert.deepEqual(win({ step: "posts", summary: "Collected 6 posts across 3 platforms. More." }),
    { title: "Your posts are in", detail: "Collected 6 posts across 3 platforms." });
  assert.deepEqual(win({ step: "posts", summary: "Collected 0 posts across 0 platforms." }),
    { title: "Your social channels are checked", detail: "No posts of yours to learn from yet" });
  assert.deepEqual(win({ step: "posts" }), { title: "Your social channels are checked", detail: "" });
  assert.deepEqual(win({ step: "playbook", title: "Competitor ads, decoded" }), { title: "Your playbook is written", detail: "Competitor ads, decoded" });
});

test("plain sentences for the pages and searches of a run", () => {
  const say = (kind: "page" | "search", text: string) =>
    plainActions({ items: [{ id: "1", at: 1, card: "market", kind, text }], totals: { pages: 0, searches: 0, files: 0, images: 0 } }, "example.com", 3)[0];
  assert.equal(say("page", "Opened docs.example.com/start"), "Reading your help pages");
  assert.equal(say("page", "Read example.com/pricing"), "Reading your pricing page");
  assert.equal(say("page", "Opened notexample.com/pricing"), "Reading notexample.com");
  assert.equal(say("page", "Checked en.wikipedia.org/wiki/Advertising"), "Looking at Wikipedia");
  assert.equal(say("search", "Searched for “2025”"), "Searching the web");
  assert.equal(say("search", "Searched for “ad research tools”"), "Looking up ad research tools");
  assert.equal(say("search", "Searched for “Meta Ad Library all ads Europe DSA October 2026 requirement”"),
    "Looking up Meta Ad Library all ads");
});

test("the campaigns card names every campaign of the plan, in its order", (t) => {
  stub(t, "server-only", {});
  const { ProgressView } = require("../app/onboarding/progress/progress-view.tsx") as typeof import("../app/onboarding/progress/progress-view");
  const names = ["Directory Listings", "Product Social", "SEO Blog Engine", "Founder Posts", "Technical SEO Sweep", "Product Hunt Launch"];
  const html = renderToStaticMarkup(createElement(AppRouterContext.Provider, { value: {} as never },
    createElement(ProgressView, { site: "example.com", initial: {
      phase: "review", setupRun: "finished", site: "example.com", brandName: null, feed: [],
      steps: [{ id: "campaigns", label: "Campaigns", state: "done", now: "", startedAt: 1, completedAt: 2, problem: "" }],
      findings: [{ step: "playbook", title: "", summary: "", tags: [], groups: [], report: false,
        campaigns: names.map((name) => ({ id: name, name, description: "", team: [], tools: [] })) }],
    } as unknown as OnboardingProgress })));
  assert.deepEqual([...html.matchAll(/<strong>([^<]+)<\/strong>/g)].map(([, name]) => name), names);
});

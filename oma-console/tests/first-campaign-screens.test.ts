/** The setup chat's messages as the owner reads them: what they are offered, what they can connect, and that they start it. */

import assert from "node:assert/strict";
import Module, { createRequire } from "node:module";
import { test } from "node:test";
import { AppRouterContext } from "next/dist/shared/lib/app-router-context.shared-runtime";
import { createElement, type ComponentProps, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { guidedCampaign, guideSteps } from "../lib/onboarding/first-campaign";
import { starterRules, toggleRule } from "../lib/onboarding/starter-rules";
import type { CampaignToolConnections, ToolIntegration } from "../lib/server/agent/agent-workspace";

// The step's server actions need a request, and these tests only render it. Stylesheets load as nothing here.
const require = createRequire(import.meta.url);
const actions = new Module(require.resolve("../app/actions/workspace.ts"));
actions.exports = Object.fromEntries(["composioSignInAction", "saveBadgeChoiceAction", "saveCampaignIntegrationConnectionAction", "updateAppLoginAction",
  "updateCampaignToolAction", "searchCampaignIntegrationsAction"].map((name) => [name, async () => ({})]));
actions.loaded = true;
require.cache[actions.id] = actions;
require.extensions[".css"] = () => {};
const { ConnectStep } = require("../app/onboarding/plan/connect-step.tsx") as typeof import("../app/onboarding/plan/connect-step");
const { InstructionsStep } = require("../app/onboarding/plan/instructions-step.tsx") as typeof import("../app/onboarding/plan/instructions-step");
const { PickStep, RunningCard, StepFoot, TeamStep } = require("../app/onboarding/plan/steps.tsx") as typeof import("../app/onboarding/plan/steps");

const noop = () => {};
const render = (element: ReactElement) => renderToStaticMarkup(createElement(AppRouterContext.Provider, {
  value: { back: noop, forward: noop, refresh: noop, push: noop, replace: noop, prefetch: noop, bfcacheId: "test" },
}, element));
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();

const ideas = ["Directory Listings", "Founder Posts"].map((name, index) => ({ id: `idea-${index}`, name, description: `What ${name} does.`, picked: false }));
const flow = { goal: "Be found.", steps: [{ title: "Existing listings", text: "Finds where you are listed.", agent: "researcher", glyph: "baseline" }] };
const campaign = (setup: "planning" | "installing" | "installed") => guidedCampaign({
  id: "listings", name: "Directory Listings", description: "", orchestrator: "listings__orchestrator",
  agentIds: ["listings__orchestrator", "listings__researcher"], playFlow: flow,
}, setup);

const row = (id: string, name: string, more: Partial<ToolIntegration> = {}): ToolIntegration => ({
  id, name, composio: id, local: false, binding: null, explicit: false, effective_source: null, deployments: [], local_status: "unsupported",
  external_endpoints: [], applied: true, composio_status: "not-selected", ...more,
});
const tools = (integrations: ToolIntegration[], connections: Record<string, boolean>, more: Partial<CampaignToolConnections> = {}): CampaignToolConnections =>
  ({ configured: true, revision: "a".repeat(64), connections, integrations, ...more });
const connect = (setup: Parameters<typeof campaign>[0], initial?: CampaignToolConnections, props: Partial<ComponentProps<typeof ConnectStep>> = {}) =>
  render(createElement(ConnectStep, { campaign: campaign(setup), initial, revision: "a".repeat(64), retrying: false, onSetUpAgain: noop, onReady: noop, ...props }));

test("an app that OMA installs itself is not the owner's to connect while the plan is written", () => {
  const app = (state?: string): ToolIntegration => ({ ...row("wordpress", "WordPress"), local: true, local_status: state ?? "missing",
    deployments: state ? [{ instance_id: "inst_0123456789ab", app_id: "wordpress", deployment_id: "74f98ef1-888f-4fb8-ad4e-89eb1c38ff1c", state, url: "http://wordpress.localhost:3000" }] : [] });
  const questions = [{ id: "own", ask: "Install one?", multiple: false, suggested: [], options: [
    { id: "yes", label: "Yes", alone: false, tool: true, install: "wordpress" }, { id: "no", label: "No", alone: false, tool: false }] }];
  const show = (answer: string, shown: ToolIntegration, more: ToolIntegration[] = [row("gmail", "Gmail")]) =>
    connect("planning", tools([...more, shown], { gmail: false }, { early: true }), { campaign: { ...campaign("planning"), questions, answers: { own: [answer] } } });
  const ready = show("yes", app("running"));
  assert.match(text(ready), /always uses Gmail, so you can connect it now\..*Installed\. I’ll connect it once the plan is ready\./);
  assert.doesNotMatch(ready, /aria-label="Connect: WordPress"/);
  assert.match(text(show("yes", app())), /I’ll connect it once it’s installed and the plan is ready\./);
  assert.match(text(show("yes", app("running"), [])), /Last step\. I connect its apps once the plan is ready\./);
  assert.match(show("no", app("running")), /aria-label="Connect: WordPress"/, "their own blog is still theirs to connect");
});

test("an app that is being installed says so, with nothing to press until it runs", () => {
  const deployment = { instance_id: "inst_0123456789ab", app_id: "umami", deployment_id: "74f98ef1-888f-4fb8-ad4e-89eb1c38ff1c", url: "http://umami.localhost:3000" };
  const umami = (state: string): ToolIntegration => ({ ...row("umami", "Umami"), composio: null, local: true, local_status: state, deployments: [{ ...deployment, state }] });
  const questions = [{ id: "visits", ask: "Install Umami?", multiple: false, suggested: [], options: [
    { id: "yes", label: "Yes", alone: false, tool: true, install: "umami" }, { id: "no", label: "No", alone: false, tool: false }] }];
  const show = (state: string, answer = "yes") =>
    connect("installed", tools([umami(state)], {}), { campaign: { ...campaign("installed"), questions, answers: { visits: [answer] } } });
  assert.match(text(show("starting")), /Umami Installing… I’ll connect it when it’s ready\./);
  assert.doesNotMatch(show("starting"), /aria-label="Connect: Umami"/);
  assert.match(show("starting"), /aria-label="Remove Umami from the campaign"/);
  assert.match(text(show("starting")), /Once Umami is installed, you can start the campaign\./, "the team would begin without it");
  assert.doesNotMatch(text(show("starting", "no")), /is installed/);
  const group = { id: "visits", name: "Umami", needed: "none" as const, integrations: ["umami"] };
  const optional = (state: string) => text(connect("installed", tools([{ ...umami(state), group: "visits" }], {}, { groups: [group] }),
    { campaign: { ...campaign("installed"), questions, answers: { visits: ["yes"] } } }));
  assert.match(optional("starting"), /Once Umami is installed, you can start.*I’m installing it for this campaign\./);
  assert.match(optional("stopped"), /Start the campaign when you’re ready\./, "an install that stopped holds nothing up");
  assert.match(text(show("starting", "no")), /Umami Starting… You can connect it in a moment\./);
  for (const state of ["running", "stopped", "unhealthy"]) assert.match(show(state), /aria-label="Connect: Umami"/, state);
});

test("OMA suggests the first campaign, and leaves the choice of a later one to the owner", () => {
  const pick = (later: boolean) => render(createElement(PickStep, {
    ideas, pick: ideas[0], chosen: "idea-1", done: false, later, revising: false, onChoose: noop,
  }));
  const first = pick(false);
  assert.match(text(first), /^Which one do you want first\? My pick is Directory Listings\. You’ll see the first drafts/);
  assert.equal(first.match(/>My pick</g)?.length, 1);
  assert.match(text(pick(true)), /^Which one do you want next\? You’ll see the first drafts/);
  assert.doesNotMatch(pick(true), /My pick/);
});

test("the owner picks from every campaign of the plan at once", () => {
  const many = Array.from({ length: 8 }, (_, index) => ({ id: `idea-${index}`, name: `Campaign ${index}`, description: "", picked: false }));
  const html = render(createElement(PickStep, {
    ideas: many, pick: many[0], chosen: "idea-2", done: false, later: true, revising: false, onChoose: noop,
  }));
  assert.equal(html.match(/type="radio"/g)?.length, many.length);
  assert.match(text(html), /Campaign 7$/);
});

test("a card names the first three apps of its campaign and counts the rest", () => {
  const tools = ["Zoom", "Slack", "Notion", "Airtable", "Gmail"].map((name) => ({ id: name.toLowerCase(), name, composio: null }));
  const webinars = { id: "webinars", name: "Partner Webinars", description: "One webinar a month with a partner.", tools, picked: false };
  const html = render(createElement(PickStep, {
    ideas: [webinars, { ...webinars, id: "tutorials", name: "Product Tutorials" }], pick: webinars, chosen: "webinars", done: false, later: true,
    revising: false, onChoose: noop,
  }));
  assert.match(text(html), /Partner Webinars One webinar a month with a partner\. Works with .*Zoom .*Slack .*Notion \+2 more/);
  assert.doesNotMatch(text(html), /Airtable/);
  assert.match(text(html), /Product Tutorials Records short tutorials of your real product and writes a guide for each\. Works with YouTube$/);
  assert.doesNotMatch(html, /title=/, "nothing of a card waits behind a hover hint");
});

test("the row under a step leads back to the one before it, which the plan has none of", () => {
  const foot = (props: ComponentProps<typeof StepFoot>) => text(render(createElement(StepFoot, props)));
  assert.deepEqual(guideSteps.map((step) => foot({ step, back: { press: noop }, next: { label: "Continue", press: noop } })), [
    "Step 1 of 4 Continue", "Back to plan Step 2 of 4 Continue", "Back to agents Step 3 of 4 Continue", "Back to instructions Step 4 of 4 Continue",
  ]);
  assert.equal(foot({ step: "plan", asked: true, back: { press: noop }, next: { label: "Continue", press: noop } }), "Back to questions Step 1 of 4 Continue");
  assert.equal(foot({ step: "questions", asked: true, next: { label: "Continue", press: noop } }), "Continue", "the questions come before the numbered steps");
  assert.equal(foot({ custom: { press: noop }, next: { label: "Start Founder Posts", press: noop } }), "Custom campaign Start Founder Posts");
});

test("the setup ends with the running campaign and offers nothing more", () => {
  const running = (more: Partial<ReturnType<typeof campaign>> = {}, board?: ComponentProps<typeof RunningCard>["board"]) =>
    render(createElement(RunningCard, { campaign: { ...campaign("installed"), running: true, ...more }, board }));
  const html = running();
  assert.match(text(html), new RegExp("Directory Listings is running The first drafts come to Approvals today\\. "
    + "Researcher Starting Finds where you are listed\\. You Approve the drafts Today Nothing goes out until you do\\.$"));
  assert.doesNotMatch(html, /<button|another one/);
  assert.equal(html.match(/<img /g)?.length, 3, "the team of two on the band, and the one at work");

  const steps = [
    { title: "Today’s picks", text: "Picks the directories.", agent: "orchestrator", glyph: "schedule" as const },
    { title: "Check", text: "Checks the picks.", agent: "orchestrator", glyph: "review" as const },
    ...campaign("installed").plan!.flow.steps,
  ];
  const plan = { flow: { goal: "Be found.", steps }, own: true };
  assert.match(text(running({ plan })), /Team lead Starting Picks the directories\. Researcher Next Finds where you are listed\. You /, "next is someone else’s turn");
  // One that publishes without asking needs nothing from the owner.
  assert.match(text(running({ approves: false })), /is running Your team is on it now\. Researcher Starting Finds where you are listed\.$/);
  assert.match(text(running({ plan: undefined })), /is running The first drafts come to Approvals today\.$/);
});

test("once a draft waits, the running card says so and leads to it", () => {
  const saved = { id: "listings", name: "Directory Listings", description: "", orchestrator: "listings__orchestrator",
    agentIds: ["listings__orchestrator", "listings__researcher"], playFlow: flow, installationState: "installed" };
  const show = (waiting: string[] | undefined, mode = "approve", more: Partial<ReturnType<typeof campaign>> = {}) =>
    render(createElement(RunningCard, { campaign: { ...guidedCampaign({ ...saved, configuration: { mode } }, "installed"), ...more }, waiting }));
  const review = (html: string) => /<a[^>]*href="([^"]+)"[^>]*>Review<\/a>/.exec(html)?.[1];

  const one = show(["d1"]);
  assert.match(text(one), /is running 1 draft is ready for you\. Researcher Starting Finds where you are listed\. You 1 draft is ready Review Nothing goes out until you approve it\.$/);
  assert.equal(review(one), "/approvals/listings/d1", "the draft itself");
  const three = show(["d1", "d2", "d3"]);
  assert.match(text(three), /is running 3 drafts are ready for you\. .* You 3 drafts are ready Review Nothing goes out until you approve them\.$/);
  assert.equal(review(three), "/approvals?campaign=listings");
  // A campaign with no plan to name its turns still has the way to its drafts.
  assert.equal(review(show(["d1"], "approve", { plan: undefined })), "/approvals/listings/d1");

  // No draft yet, none known, or a campaign in Control or YOLO mode: the words it always had.
  const before = show([]);
  assert.match(text(before), /is running The first drafts come to Approvals (today|by tomorrow)\. .* You Approve the drafts (Today|By tomorrow) Nothing goes out until you do\.$/);
  assert.equal(show(undefined), before);
  assert.equal(show(["d1"], "control"), before);
  assert.match(text(show(["d1"], "yolo")), /is running Your team is on it now\. Researcher Starting Finds where you are listed\.$/);
});

test("while the plan is written, the apps the campaign always uses can be connected", () => {
  const rows = [row("gmail", "Gmail"), row("github", "GitHub")];
  const early = connect("planning", tools(rows, { gmail: false, github: true }, { early: true }));
  assert.match(text(early), /Last step\. This campaign always uses Gmail and GitHub, so you can connect them now\./);
  assert.match(text(early), /I’m writing the full plan for your brand now, .* You can close this page: I’ll keep your place\.$/);
  assert.match(early, /<button [^>]*aria-label="Connect: Gmail"[^>]*>Connect<\/button>/);
  assert.match(early, /data-on="true"><span class="fc-tool-on">/, "GitHub is signed in already");
  assert.doesNotMatch(early, /Remove|Add tools|team lead/, "nothing can be saved on the campaign yet");
  assert.match(text(connect("installing", tools(rows, { gmail: true, github: true }, { early: true }))), /Last step\. Gmail and GitHub are connected\./);
  assert.match(text(connect("installing", tools([], {}, { early: true }))),
    /The tools the campaign uses show up here once it is set up\. Setting up the campaign’s team… The full plan is written\. I’m setting up/);

  // A play without such an app, and an agent from before it offered them, wait for the plan.
  for (const nothing of [tools([], {}, { early: true }), tools([], {}), undefined]) {
    const html = connect("planning", nothing);
    assert.match(text(html), /Last step\. I need the full plan first, because it says which tools the campaign uses\./);
    assert.doesNotMatch(html, /fc-tool"/);
  }
});

test("setting up a campaign never asks the owner for a channel", () => {
  for (const setup of ["planning", "installing", "installed"] as const) {
    assert.doesNotMatch(connect(setup, tools([row("gmail", "Gmail")], { gmail: false }, { early: setup !== "installed" })), /channel/i, setup);
  }
});

test("connecting everything only makes the campaign ready: the owner starts it", () => {
  const gmail = row("gmail", "Gmail", { binding: { source: "composio" }, explicit: true });
  const waiting = connect("installed", tools([gmail, row("reddit", "Reddit")], { gmail: true, reddit: false }));
  assert.match(text(waiting), /Once Reddit is connected, you can start the campaign\./);
  assert.match(text(waiting), /Add tools Connect any app$/);
  assert.match(waiting, /aria-label="Remove Reddit from the campaign"/);
  const ready = connect("installed", tools([gmail], { gmail: true }));
  assert.match(text(ready), /Everything is connected\. Start the campaign when you’re ready\./);
  assert.doesNotMatch(ready, /Starting|starts on its own|flow-spinner/);
});

test("a connected tile shows its account, and lets the owner switch between several", () => {
  const accounts = [{ id: "gmail_blue-fox", name: "hi@acme.test" }, { id: "gmail_red-owl", name: "ines@acme.test", title: "Ines Duarte", picture: "https://cdn.test/ines.jpg" }];
  const gmail = (more: Partial<ToolIntegration>) => connect("installed", tools([row("gmail", "Gmail", { binding: { source: "composio" }, ...more })], { gmail: true }));
  const one = gmail({ accounts: accounts.slice(0, 1) });
  assert.match(one, /<strong title="Gmail">Gmail<\/strong><span class="fc-tool-note" title="hi@acme\.test">hi@acme\.test<\/span>/);
  assert.doesNotMatch(one, /role="menu"|tool-face/);
  // An account with a name and picture of its own shows them, with the app's badge on the picture.
  const own = gmail({ accounts: accounts.slice(1) });
  assert.match(own, /<article class="fc-tool" aria-label="Gmail" data-on="true">/);
  assert.match(own, /<span class="tool-face"><img src="https:\/\/cdn\.test\/ines\.jpg"[^>]*><span class="tool-face-badge" data-tool="gmail">/);
  assert.match(own, /<strong title="Ines Duarte">Ines Duarte<\/strong><span class="fc-tool-note" title="ines@acme\.test">/);
  const several = gmail({ accounts, binding: { source: "composio", account: "gmail_red-owl" } });
  assert.match(several, /<strong title="Ines Duarte">.*aria-label="Gmail account: ines@acme\.test"/);
  assert.doesNotMatch(several, /through Composio/);
  assert.match(text(several), /Everything is connected\./);
  // The chosen account signed out: the campaign waits, and the tile offers the other account.
  const gone = gmail({ accounts: accounts.slice(0, 1), binding: { source: "composio", account: "gmail_red-owl" }, account_missing: true });
  assert.match(text(gone), /Once Gmail is connected, you can start the campaign\./);
  assert.match(text(gone), /The chosen account is signed out\. Choose another or sign in again\. Choose another Gmail accounts/);
  assert.doesNotMatch(gone, /<strong title="Ines Duarte">/, "the tile stands for the app until an account is chosen");
  assert.match(gone, /aria-label="Connect: Gmail"/);
});

test("on a hosted install, connecting never sends the owner to Composio's key, credentials or wallet", () => {
  // X has no one-click sign-in, and Gemini runs on Composio Instant.
  const rows = [row("x", "X", { composio: "twitter", connectable: false }), row("gemini", "Gemini", { composio_instant: true }), row("reddit", "Reddit")];
  const connections = { twitter: false, gemini: false, reddit: false };
  const hosted = connect("installed", tools(rows, connections, { hostKeys: true }));
  assert.match(text(hosted), /X can’t be connected here yet\. Remove it to run this campaign without it\./);
  assert.doesNotMatch(hosted, /aria-label="Connect: X"/, "there is nothing the owner could press");
  assert.match(hosted, /aria-label="Remove X from the campaign"/);
  assert.match(hosted, /aria-label="Connect: Reddit"/);
  assert.doesNotMatch(hosted, /settings#composio-url|dashboard\.composio|docs\.composio|wallet/i);
  assert.match(connect("installed", tools(rows, connections)), /aria-label="Connect: X"/, "an owner with a Composio project of their own can add credentials");

  for (const [setup, early] of [["planning", true], ["installed", undefined]] as const) {
    const without = (hostKeys?: boolean, desktop?: boolean) => connect(setup, tools([row("reddit", "Reddit")], {}, { configured: false, early, hostKeys, desktop }));
    assert.match(text(without(true)), /Your hosting service hasn’t turned on app sign-ins yet\./);
    assert.doesNotMatch(without(true), /Composio/);
    assert.match(without(), /href="\/settings\/agents#composio-url"[^>]*>Add your Composio key</);
    // The desktop app: OMA's own keys come by themselves, the owner's own key doesn't.
    assert.match(text(without(true, true)), /App sign-ins aren’t ready yet\. Try again in a moment\./);
    assert.doesNotMatch(without(true, true), /Composio|hosting service/);
    assert.match(without(false, true), /href="\/settings\/agents#composio-url"[^>]*>Add your Composio key</);
    assert.doesNotMatch(without(false, true), /Try again in a moment/);
  }
});

test("alternatives for one job stand together, and one of them is enough", () => {
  const video = { id: "video", name: "Video generation", needed: "one" as const, integrations: ["fal-ai", "higgsfield", "kling"] };
  const fal = row("fal-ai", "fal.ai", { group: "video", composio_instant: true });
  const higgsfield = row("higgsfield", "Higgsfield", { group: "video" });
  const kling = row("kling", "Kling", { composio: null, group: "video", external_mcp: { url: "https://kling.ai/mcp/plugin", auth: "oauth" } });
  const github = row("github", "GitHub", { binding: { source: "composio" } });
  const waiting = connect("installed", tools([github, fal, higgsfield, kling], { github: true }, { groups: [video] }));
  assert.match(text(waiting), /Once you connect one tool for Video generation, you can start the campaign\./);
  const [alone, group] = waiting.split('<section class="fc-group"');
  assert.match(alone, /aria-label="GitHub"/);
  assert.doesNotMatch(alone, /aria-label="Kling"/);
  assert.match(text(group), /Video generation Connect one or more\. You can skip the rest\./);
  assert.equal(group.match(/<article class="fc-tool"/g)?.length, 3);

  const ready = connect("installed", tools([github, { ...fal, binding: { source: "composio" } }, higgsfield, kling], { github: true }, { groups: [video] }));
  assert.match(text(ready), /Everything the campaign needs is connected\. Start the campaign when you’re ready\./);
  assert.match(text(connect("installed", tools([github, kling], { github: true }, { groups: [{ ...video, needed: "none" }] }))), /Everything the campaign needs is connected\./);

  // The one tool the owner picked in the setup questions holds back the start; one that doesn't isn't called optional.
  const one = (needed: "one" | "none", binding: typeof github.binding) => text(connect("installed",
    tools([github, { ...higgsfield, binding }], { github: true, higgsfield: true }, { groups: [{ ...video, needed }] })));
  assert.match(one("one", null), /Once you connect one tool for Video generation, you can start the campaign\.[^]*Video generation Connect it for this campaign\./);
  assert.match(one("one", { source: "composio" }), /Everything is connected\.[^]*Video generation Connected\./);
  assert.match(one("none", null), /Start the campaign when you’re ready\.[^]*Video generation Connect it for this campaign, or skip it\./);

  // Before the plan is written only a sign-in can be done; the choices that have to be saved wait for it.
  const early = connect("planning", tools([row("gmail", "Gmail"), fal, higgsfield, kling], { gmail: false }, { early: true, groups: [video] }));
  assert.match(text(early), /This campaign always uses Gmail, so you can connect it now\./);
  assert.match(early, /aria-label="Connect: Higgsfield"/);
  assert.doesNotMatch(early, /aria-label="Connect: (?:Kling|fal\.ai)"/);
  assert.match(text(early), /You can choose Kling once the plan is ready\./);
});

test("the team step marks the lead, and shows the owner unless everything goes out on its own", () => {
  const show = (approves: boolean) => render(createElement(TeamStep, { campaign: { ...campaign("installed"), approves } }));
  assert.match(show(true), /<li[^>]*><span class="fc-team-lead"[^>]*><svg.*?<\/svg><\/span><img[^>]*><strong>Team lead<\/strong>/);
  assert.equal(show(true).match(/fc-team-lead/g)?.length, 1);
  assert.match(text(show(true)), /These 2 agents do the work\..* You Your approval Nothing goes out until you approve it\.$/, "Approve and Control");
  assert.doesNotMatch(show(false), /data-you|Nothing goes out/, "Yolo");
  assert.doesNotMatch(text(show(true)), /0[1-9]/);
});

test("the instructions step offers rules that suit the campaign, and shows the count only near the end", () => {
  const show = (written: string, done = false) => render(createElement(InstructionsStep, { campaign: campaign("installed"), text: written, maxLength: 100, done, onChange: noop }));
  const [first] = starterRules(campaign("installed"));
  assert.equal(first, "Only use free listings.");
  assert.match(show(""), /aria-pressed="false"[^>]*>Only use free listings\./);
  assert.match(show(first), /aria-pressed="true"[^>]*>Only use free listings\./);
  assert.match(text(show("")), /Don’t put passwords, API keys or other secrets here\./);
  assert.doesNotMatch(show(""), /fc-count/);
  assert.match(text(show("x".repeat(81))), /81 \/ 100/);
  assert.match(show("x".repeat(99)), /<button[^>]*disabled=""[^>]*>Only use free listings\./, "one that doesn't fit");
  assert.doesNotMatch(show(first, true), /Tap to add|secrets/, "once they went on");
  assert.ok(!starterRules({ name: "Comparison pages", description: "" }).includes("Don’t name competitors."));
});

test("a rule is added as the next line, and taken out without touching the rest", () => {
  assert.equal(toggleRule("", "A."), "A.");
  assert.equal(toggleRule("Mine.\n", "A."), "Mine.\nA.");
  assert.equal(toggleRule("Mine.\nA.\nAlso mine.", "A."), "Mine.\nAlso mine.");
});

test("the running card follows who is at work on the board", () => {
  const plan = { flow: { goal: "Be found.", steps: [
    { title: "Picks", text: "Picks the directories.", agent: "orchestrator", glyph: "schedule" as const },
    ...campaign("installed").plan!.flow.steps,
  ] }, own: true };
  const show = (board?: ComponentProps<typeof RunningCard>["board"]) =>
    render(createElement(RunningCard, { campaign: { ...campaign("installed"), running: true, plan }, board }));
  const task = (role: string, status: string, startedAt: number | null, completedAt: number | null = null) =>
    ({ id: role, title: `The ${role}’s task`, status, assignee: `listings__${role}`, startedAt, completedAt }) as never;
  const ready = (...tasks: never[]) => show({ state: "ready", tasks });

  assert.match(text(ready()), /Team lead Starting .* Researcher Next /, "nothing was picked up yet");
  const lead = ready(task("orchestrator", "running", 1));
  assert.match(text(lead), /Team lead Now Picks the directories\. Researcher Next /);
  assert.equal(lead.match(/data-busy/g)?.length, 1, "only the one at work hops on the band");
  const researcher = text(ready(task("orchestrator", "done", 1, 2), task("researcher", "running", 3)));
  assert.match(researcher, /Researcher Now Finds where you are listed\. You /);
  assert.doesNotMatch(researcher, /Team lead/);
  assert.match(text(ready(task("orchestrator", "running", 1), task("researcher", "running", 2))), /Team lead Now .* Researcher Now /);
  assert.match(text(ready(task("orchestrator", "done", 1, 2))), /Team lead Done .* Researcher Next /);
  assert.match(text(show({ state: "unavailable" })), /Team lead First .* Researcher Next /, "never says who is at work without knowing");
  assert.doesNotMatch(text(ready(task("analyst", "running", 1))), /analyst|Now/i, "one who isn’t on the card");
});

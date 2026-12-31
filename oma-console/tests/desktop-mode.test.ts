/** Desktop mode: what the app hides (pages, API routes, MCP tools, hosted apps, technical words), and that without OMA_DESKTOP=1 nothing changes. */

import assert from "node:assert/strict";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import Module, { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, afterEach, before, test } from "node:test";
import { NextRequest } from "next/server";
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { widget } from "./widget-page";

const directory = mkdtempSync(join(tmpdir(), "oma-desk-"));
process.env.OMA_DATA_DIR = join(directory, "data");
process.env.OMA_WORKSPACE_SOCKET = join(directory, "ws");
delete process.env.OMA_DESKTOP;

const require = createRequire(import.meta.url);
/** Stand-ins for what only runs inside Next.js: the server marker, server actions and the router. */
for (const [path, exports] of Object.entries<Record<string, unknown>>({
  "server-only": {},
  "next/navigation": { redirect: (to: string) => { throw new Error(`redirect:${to}`); }, usePathname: () => "/settings", useRouter: () => ({ refresh() {} }) },
  "../app/actions/workspace.ts": { saveStandaloneModelAction: async () => ({}) },
})) {
  const resolved = require.resolve(path);
  const stub = new Module(resolved);
  stub.exports = exports;
  stub.loaded = true;
  require.cache[resolved] = stub;
}
(Module as unknown as { _extensions: Record<string, (module: { exports: unknown }) => void> })._extensions[".css"] = (module) => { module.exports = {}; };

const { isDesktop } = require("../lib/server/shared/desktop") as typeof import("../lib/server/shared/desktop");
const { hiddenOnDesktop } = require("../lib/server/desktop/hidden") as typeof import("../lib/server/desktop/hidden");
const { proxy } = require("../proxy") as typeof import("../proxy");
const { allTools, toolAreas } = require("../lib/server/mcp/tools") as typeof import("../lib/server/mcp/tools");
const { readCampaignToolConnections, saveCampaignConfiguration, saveCampaignIntegrationConnection, searchCampaignIntegrations } = require("../lib/server/agent/agent-workspace") as typeof import("../lib/server/agent/agent-workspace");
const { ensureAgentSetup } = require("../lib/server/mcp/tools/chat-shared") as typeof import("../lib/server/mcp/tools/chat-shared");
const { needsAgentSetup } = require("../lib/server/agent/agent-setup") as typeof import("../lib/server/agent/agent-setup");
const { getDb } = require("../lib/db") as typeof import("../lib/db");
const { connectionForSource, localAppPreview, missingNeeds, toolState, toolStep } = require("../lib/campaigns/campaign-tools-view") as typeof import("../lib/campaigns/campaign-tools-view");
const { DesktopMode } = require("../components/shell/desktop-mode") as typeof import("../components/shell/desktop-mode");
const { SettingsNavigation } = require("../components/settings/settings-navigation") as typeof import("../components/settings/settings-navigation");
const { StandaloneModelSettings } = require("../components/settings/standalone-model-settings") as typeof import("../components/settings/standalone-model-settings");
const { PrivacySettings } = require("../components/settings/privacy-settings") as typeof import("../components/settings/privacy-settings");
const { ModelPicker } = require("../components/settings/model-picker") as typeof import("../components/settings/model-picker");
const { ClaudeSubscriptionGuide } = require("../components/settings/claude-subscription") as typeof import("../components/settings/claude-subscription");
const { HermesPrompt } = require("../components/chat/hermes-prompt") as typeof import("../components/chat/hermes-prompt");
const { CampaignLibrary } = require("../components/campaigns/campaign-library") as typeof import("../components/campaigns/campaign-library");
const { ChannelGuidePanel } = require("../components/channels/channel-setup-guide") as typeof import("../components/channels/channel-setup-guide");
const { CampaignIntegrationRow } = require("../components/campaigns/campaign-integration-row") as typeof import("../components/campaigns/campaign-integration-row");

const origin = "http://localhost:3000";
const hiddenPages = ["/apps", "/incidents", "/settings/hosting", "/settings/console", "/settings/updates", "/settings/backups"];
const hiddenApis = ["/api/apps", "/api/apps/camofox", "/api/apps/catalog/wordpress", "/api/incidents", "/api/incidents/maintenance", "/api/settings/hosting",
  "/api/settings/console-domain", "/api/settings/updates", "/api/settings/backups", "/api/settings/sandbox"];
const shown = ["/", "/home", "/settings", "/settings/passwords", "/settings/privacy", "/settings/mcp", "/external-mcps", "/appsx", "/campaigns",
  "/api/settings/analytics", "/api/settings/mcp-keys", "/api/external-mcps", "/api/approvals/waiting", "/api/approvals/sandbox"];

/** A connection with a hosted app, as the agent workspace reports it. */
const hosted = (id: string, more: object = {}) => ({
  id, name: id, composio: null, local: true, binding: null, explicit: false, effective_source: null, deployments: [], local_status: "missing", external_endpoints: [], applied: true, ...more,
});
const place = { instance_id: "host-1", deployment_id: "site-1" };
const answers: Record<string, unknown> = {
  "/workspace/campaigns/demo/tool-connections": {
    configured: true, connections: { wordpress_com: false, github: true },
    integrations: [
      hosted("wordpress", { name: "WordPress", composio: "wordpress_com", binding: { source: "oma-managed", app_id: "wordpress", ...place },
        deployments: [{ ...place, app_id: "wordpress", state: "running", url: "https://blog.test/" }], local_status: "running" }),
      hosted("ghost"), hosted("umami"),
      hosted("listmonk", { binding: { source: "external-mcp", endpoint_id: "mine" }, external_endpoints: [{ id: "mine", name: "My list" }] }),
      hosted("github", { name: "GitHub", composio: "github", local: false, local_status: "unsupported" }),
      hosted("kit", { name: "Kit", composio: "kit", local: false, local_status: "unsupported", group: "list" }),
      hosted("shlink", { group: "list" }),
    ],
    groups: [{ id: "list", name: "Newsletter list", needed: "one", integrations: ["kit", "shlink"] }],
    elsewhere: [
      { id: "ghost", name: "Ghost", connections: [{ binding: { source: "oma-managed", app_id: "ghost", ...place }, account: null, used_in: ["Blog"], working: true }] },
      { id: "github", name: "GitHub", connections: [{ binding: { source: "composio" }, account: "bluebird", used_in: ["OMA"], working: true }] },
    ],
  },
  "/workspace/campaign-integrations": { total: 9, results: [
    { id: "wordpress", slug: "wordpress_com", name: "WordPress", local: true }, { id: "ghost", slug: null, name: "Ghost", local: true },
    { id: "github", slug: "github", name: "GitHub" },
  ] },
};
/** What the Console sent to the agent workspace. */
const sent: { path: string; body: unknown }[] = [];
const workspace = createServer(async (request, response) => {
  let body = "";
  for await (const part of request) body += String(part);
  if (request.method !== "GET") sent.push({ path: request.url ?? "", body: body ? JSON.parse(body) : undefined });
  const url = new URL(request.url ?? "", "http://workspace");
  let answer = answers[url.pathname];
  // As the agent does: `total` counts every match, and `results` stops at the limit.
  if (url.pathname === "/workspace/campaign-integrations") {
    const { total, results } = answer as { total: number; results: unknown[] };
    answer = { total, results: results.slice(0, Number(url.searchParams.get("limit"))) };
  }
  response.writeHead(answer ? 200 : 404).end(JSON.stringify(answer ?? { message: "Not found" }));
});
before(() => new Promise<void>((done) => { workspace.listen(process.env.OMA_WORKSPACE_SOCKET, done); }));
after(() => { workspace.close(); getDb().close(); rmSync(directory, { recursive: true, force: true }); });
afterEach(() => { delete process.env.OMA_DESKTOP; });

const token = `x.${Buffer.from(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 })).toString("base64url")}.x`;
async function visit(path: string, signedIn = true) {
  const response = await proxy(new NextRequest(origin + path, signedIn ? { headers: { cookie: `oma_access=${token}` } } : {}));
  return { status: response.status, to: response.headers.get("location")?.replace(origin, ""), body: response.status === 404 ? await response.json() as unknown : undefined };
}

test("only OMA_DESKTOP=1 turns desktop mode on", () => {
  for (const value of [undefined, "", "0", "true", "yes", " 1"]) {
    if (value === undefined) delete process.env.OMA_DESKTOP; else process.env.OMA_DESKTOP = value;
    assert.equal(isDesktop(), false, String(value));
    for (const path of [...hiddenPages, ...hiddenApis]) assert.equal(hiddenOnDesktop(path), undefined);
  }
  process.env.OMA_DESKTOP = "1";
  assert.equal(isDesktop(), true);
  for (const path of hiddenPages) assert.equal(hiddenOnDesktop(path), "page", path);
  for (const path of hiddenApis) assert.equal(hiddenOnDesktop(path), "api", path);
  for (const path of shown) assert.equal(hiddenOnDesktop(path), undefined, path);
});

test("each hidden address is a real page or route, so a renamed one can't come back unseen", () => {
  const app = join(import.meta.dirname, "../app");
  for (const page of ["apps", "incidents", "(console)/(workspace)/settings/hosting", "(console)/(workspace)/settings/console", "(console)/(workspace)/settings/updates"]) {
    assert.ok(existsSync(join(app, page, "page.tsx")), page);
  }
  for (const api of ["apps/[[...segments]]", "incidents", "settings/hosting", "settings/console-domain", "settings/updates", "settings/backups", "settings/sandbox"]) {
    assert.ok(existsSync(join(app, "api", api, "route.ts")), api);
  }
});

test("a direct visit to a hidden page opens Settings, and its API routes are not there", async () => {
  const before = await Promise.all([...hiddenPages, ...hiddenApis, ...shown].map((path) => visit(path)));
  process.env.OMA_DESKTOP = "1";
  for (const path of hiddenPages) {
    assert.deepEqual(await visit(path), { status: 307, to: "/settings", body: undefined }, path);
    assert.match((await visit(path, false)).to ?? "", /^\/login\?next=/, "signing in comes first");
  }
  for (const path of hiddenApis) for (const signedIn of [true, false]) {
    assert.deepEqual(await visit(path, signedIn), { status: 404, to: undefined, body: { error: "Not found." } }, path);
  }
  const desktop = await Promise.all(shown.map((path) => visit(path)));
  assert.deepEqual(desktop, before.slice(-shown.length), "every other address answers the same in both modes");
  delete process.env.OMA_DESKTOP;
  assert.deepEqual(await Promise.all(hiddenPages.map(async (path) => (await visit(path)).to)),
    [undefined, undefined, undefined, "/settings/hosting", undefined, "/settings/updates"], "the server keeps its own pages and old links");
  for (const path of hiddenApis) assert.equal((await visit(path)).status, 200, path);
});

test("the MCP list leaves out the tools for what the app hides, and only those", () => {
  const every = Object.values(toolAreas).flatMap((area) => area.tools.map(({ name }) => name));
  assert.deepEqual(allTools().map(({ name }) => name), every, "a server lists every tool");
  process.env.OMA_DESKTOP = "1";
  const left = new Set(allTools().map(({ name }) => name));
  assert.deepEqual(every.filter((name) => !left.has(name)).sort(), [
    "apply_wordpress_brand", "change_app_domain", "change_hosting", "confirm_app_change", "create_backup", "delete_backup", "list_apps",
    "list_incidents", "plan_app_change", "read_app_domains", "read_app_operation", "read_app_settings", "read_backups", "read_camofox",
    "read_console_url", "read_hosting", "read_incident", "read_maintenance", "read_maintenance_board", "read_maintenance_chat", "read_updates",
    "read_wordpress_brand", "roll_back_oma", "save_app_settings", "send_maintenance_message", "set_console_url", "set_maintenance",
    "stop_maintenance_turn", "update_oma", "wait_for_maintenance_reply",
  ]);
  const gone = every.filter((name) => !left.has(name));
  for (const { name, description } of allTools()) assert.deepEqual(gone.filter((other) => description.includes(other)), [], `${name} sends a client to a tool that isn't there`);
  const answers = () => allTools().find(({ name }) => name === "answer_campaign_questions")!.description;
  assert.match(answers(), /until the campaign first starts\.$/);
  delete process.env.OMA_DESKTOP;
  assert.match(answers(), /until the campaign first starts\. A picked option with `install` names an app .* once it runs\.$/);
});

test("a campaign offers only tools the owner has already: nothing to host, and WordPress.com and GitHub stay", async () => {
  const server = await readCampaignToolConnections("demo");
  assert.deepEqual(server.integrations?.map(({ id }) => id), ["wordpress", "ghost", "umami", "listmonk", "github", "kit", "shlink"]);
  assert.equal(server.desktop, undefined);
  assert.equal(server.integrations?.[0].binding?.source, "oma-managed");
  assert.deepEqual(server.elsewhere?.map(({ id }) => id), ["ghost", "github"]);
  assert.deepEqual((await searchCampaignIntegrations("")), { total: 9, results: [
    { id: "wordpress", slug: "wordpress_com", name: "WordPress", local: true, instant: false, connectable: true, logo: null },
    { id: "ghost", slug: null, name: "Ghost", local: true, instant: false, connectable: true, logo: null },
    { id: "github", slug: "github", name: "GitHub", instant: false, connectable: true, logo: null },
  ] });

  process.env.OMA_DESKTOP = "1";
  const app = await readCampaignToolConnections("demo");
  assert.deepEqual(app.integrations?.map(({ id }) => id), ["wordpress", "ghost", "umami", "listmonk", "github", "kit"], "the owner's own Listmonk server stays");
  assert.ok(app.integrations?.every(({ local, deployments, binding }) => !local && !deployments.length && binding?.source !== "oma-managed"));
  const [wordpress, listmonk, github] = ["wordpress", "listmonk", "github"].map((id) => app.integrations!.find((row) => row.id === id)!);
  assert.equal(toolStep(wordpress, app, "demo", "connect").label, "Sign in with WordPress");
  assert.equal(toolStep(github, app, "demo", "connect").label, "Use GitHub");
  assert.deepEqual(missingNeeds(app).map(({ name, chooseFrom }) => chooseFrom?.map((tool) => tool.name) ?? name), ["WordPress", "ghost", "umami", "GitHub", ["Kit"]]);
  assert.deepEqual(app.elsewhere?.map(({ id }) => id), ["github"]);
  const found = await searchCampaignIntegrations("");
  assert.deepEqual([found.total, found.results.map(({ id, local }) => [id, Boolean(local)])], [8, [["wordpress", false], ["github", false]]]);

  const row = (status: typeof app) => renderToStaticMarkup(createElement(CampaignIntegrationRow,
    { row: status.integrations![0], status, campaignId: "demo", revision: "a".repeat(64), disabled: false, refresh() {} }));
  assert.doesNotMatch(row(app), /href="\/apps|Self-host|your (own )?server/);
  // Its own server is gone: the way on is the owner's own servers, never Apps.
  assert.equal(toolStep({ ...listmonk, external_endpoints: [] }, app, "demo", "self").href, "/external-mcps");
});

/** A campaign from before the app: it uses Ghost and WordPress as OMA hosted them on a server. */
const revision = "a".repeat(64);
const oldCampaign = (...more: object[]) => ({
  configured: true, connections: { wordpress_com: false, github: true }, revision,
  integrations: [
    hosted("ghost", { name: "Ghost", explicit: true, binding: { source: "oma-managed", app_id: "ghost", ...place } }),
    hosted("wordpress", { name: "WordPress", composio: "wordpress_com", explicit: true, binding: { source: "oma-managed", app_id: "wordpress", ...place } }),
    hosted("github", { name: "GitHub", composio: "github", local: false, local_status: "unsupported", explicit: true, binding: { source: "composio" } }),
    ...more,
  ],
});
answers["/workspace/campaigns/old/tool-connections"] = oldCampaign();
answers["/workspace/campaigns/old/integration-connection"] = { revision: "b".repeat(64) };
answers["/workspace"] = { brands: [], playbooks: [], agents: [], skipped: 0, campaigns: [{
  id: "old", name: "Old blog", description: "", playbookId: "p", version: "1", orchestrator: "lead", agentIds: [], goals: [], plans: [], board: "",
  configuration: { revision, provider: "", modelId: "", baseUrl: "", hasModelKey: false },
}] };

test("an old campaign's hosted tool stays in sight, holds the start, and can only be removed", async () => {
  process.env.OMA_DESKTOP = "1";
  const app = await readCampaignToolConnections("old");
  const [ghost] = app.integrations ?? [];
  assert.equal(ghost.id, "ghost");
  assert.deepEqual(missingNeeds(app).map(({ name }) => name), ["Ghost", "WordPress"]);
  assert.deepEqual(toolStep(ghost, app, "old", "self"), { note: "Not available in the desktop app.", unavailable: true });
  const row = renderToStaticMarkup(createElement(CampaignIntegrationRow, { row: ghost, status: app, campaignId: "old", revision, disabled: false, refresh() {} }));
  assert.equal(row.split("Not available in the desktop app.").length, 2, "one plain line");
  assert.deepEqual([...row.matchAll(/<button[^>]*>(?:<[^>]+>)*([^<]*)/g)].map(([, label]) => label), ["Remove"]);

  sent.length = 0;
  const started = await saveCampaignConfiguration("old", { revision, provider: "", modelId: "", baseUrl: "", modelKey: "" }, true);
  assert.equal(started.error, "Ghost isn’t available in the desktop app. Remove it from the campaign’s tools, then start the campaign.");
  assert.deepEqual(sent.map(({ path }) => path), ["/workspace/campaigns/old/tool-connections"], "nothing was started");

  // A tool that another one of its group stands in for never holds the start, so it needs no row.
  answers["/workspace/campaigns/old/tool-connections"] = { ...oldCampaign(hosted("shlink", { group: "links" }), hosted("umami", { group: "extra" }), hosted("listmonk", { group: "list" })),
    groups: [{ id: "links", name: "Short links", needed: "one", integrations: ["github", "shlink"] }, { id: "extra", name: "Numbers", needed: "none", integrations: ["umami"] },
      { id: "list", name: "Newsletter list", needed: "one", integrations: ["listmonk"] }] };
  const grouped = await readCampaignToolConnections("old");
  assert.deepEqual(grouped.integrations?.map(({ id }) => id), ["ghost", "wordpress", "github", "shlink", "listmonk"].filter((id) => id !== "shlink"));
  assert.deepEqual(missingNeeds(grouped).map(({ name }) => name), ["Ghost", "WordPress", "Newsletter list"]);
  // Before the plan is written nothing can be removed yet, so there is nothing to show either.
  answers["/workspace/campaigns/old/tool-connections"] = { ...oldCampaign(), early: true };
  assert.deepEqual((await readCampaignToolConnections("old")).integrations?.map(({ id }) => id), ["wordpress", "github"]);
  answers["/workspace/campaigns/old/tool-connections"] = oldCampaign();
});

test("No connection clears a connection that OMA hosted", async () => {
  process.env.OMA_DESKTOP = "1";
  const app = await readCampaignToolConnections("old");
  const wordpress = app.integrations!.find(({ id }) => id === "wordpress")!;
  assert.equal(toolState(wordpress, app), "missing", "it isn't switched off: it has to be connected again");
  assert.equal(toolStep(wordpress, app, "old", "connect").label, "Sign in with WordPress");
  const choice = connectionForSource(wordpress, app, localAppPreview(wordpress), { source: "none" });
  assert.equal(choice, null, "there is a saved connection to clear");
  sent.length = 0;
  assert.deepEqual(await saveCampaignIntegrationConnection("old", { revision, integration_id: "wordpress", binding: choice }), { staged: true });
  assert.deepEqual(sent, [{ path: "/workspace/campaigns/old/integration-connection", body: { revision, integration_id: "wordpress", binding: null } }]);
  // Once it is cleared, the choice stands.
  assert.equal(toolState({ ...wordpress, explicit: true }, app), "off");
});

test("the tool search counts only what the app can offer, also past the first page", async () => {
  const before = answers["/workspace/campaign-integrations"];
  const tools = Array.from({ length: 60 }, (_, index) => index < 50 ? { id: `tool-${index}`, slug: `tool_${index}`, name: `Tool ${index}` } : { id: `host-${index}`, slug: null, name: `Host ${index}`, local: true });
  answers["/workspace/campaign-integrations"] = { total: 60, results: tools };
  process.env.OMA_DESKTOP = "1";
  const found = await searchCampaignIntegrations("o");
  assert.deepEqual([found.results.length, found.total], [40, 50]);
  answers["/workspace/campaign-integrations"] = before;
});

test("setup starts with the person's own model and keys, unless the build brought them", () => {
  getDb().prepare("INSERT INTO users (id, slot, email, hashed_password) VALUES ('owner', 1, 'owner@example.com', 'x')").run();
  assert.equal(needsAgentSetup("owner"), true);
  assert.throws(() => ensureAgentSetup("owner"), /Finish connecting oma-agent in Console \(Agent setup\) first\./);
  process.env.OMA_DESKTOP = "1";
  assert.equal(needsAgentSetup("owner"), true);
  // What the setup screen does when it saved them, and `configure-agents` with a build's keys.
  getDb().prepare("UPDATE users SET agent_setup_complete = 1 WHERE id = 'owner'").run();
  assert.equal(needsAgentSetup("owner"), false);
  assert.doesNotThrow(() => ensureAgentSetup("owner"), "an AI client can chat with OMA and read results at once");
});

test("the first save goes on while the agent still changes its settings, and shows any other error at once", async () => {
  const { saveFirstModel } = require("../lib/server/desktop/first-setup") as typeof import("../lib/server/desktop/first-setup");
  /** Settings that change during the first saves, as when the agent installs a plugin. */
  const agent = (changes: number, error = "An agent configuration changed.") => {
    let now = 1;
    const saved: unknown[] = [];
    const read = async () => ({ records: { standaloneModels: { revision: `r${now}` } } });
    const save = async (revision?: string) => {
      saved.push(revision);
      if (changes-- > 0) now++;
      else if (error !== "wrong key") return { models: { ...models, revision: "saved" } } as never;
      return { error, models: { ...models, revision: `r${now}` } } as never;
    };
    return { saved, done: saveFirstModel(read, save) };
  };
  const busy = agent(2);
  assert.equal((await busy.done).error, undefined);
  assert.deepEqual(busy.saved, ["r1", "r2", "r3"]);
  const wrong = agent(0, "wrong key");
  assert.deepEqual([(await wrong.done).error, wrong.saved.length], ["wrong key", 1]);
  const never = agent(99);
  assert.deepEqual([(await never.done).error, never.saved.length], ["An agent configuration changed.", 5]);
});

test("the list of providers is asked for again while the agent still loads, only in the app", async () => {
  const { modelCatalogResponse } = require("../lib/server/settings/provider-auth-http") as typeof import("../lib/server/settings/provider-auth-http");
  let asked = 0;
  const ask = () => modelCatalogResponse(async () => ({ id: "owner" }), async () => ++asked < 3 ? undefined : { providers: [] });
  assert.deepEqual([(await ask()).status, asked], [503, 1], "a server says at once that the agent doesn't answer");
  asked = 0;
  process.env.OMA_DESKTOP = "1";
  assert.deepEqual([(await ask()).status, asked], [200, 3]);
});

test("the tools card says the same about app sign-ins as its rows: wait, or add the key where the owner has their own", () => {
  const row = { id: "reddit", name: "Reddit", composio: "reddit", local: false, binding: null, explicit: false, deployments: [], external_endpoints: [], applied: true };
  const card = (more: object) => widget("tool-connections", { configured: false, campaign_id: "demo", revision: "a".repeat(64), connections: {}, integrations: [row], ...more }).words();
  const [app, own] = [card({ desktop: true, hostKeys: true }), card({ desktop: true })];
  assert.match(app, /App sign-ins aren't ready yet\. Try again in a moment\./);
  assert.doesNotMatch(app, /hosting service|Composio/);
  assert.match(own, /Add its key in Console settings\./);
  assert.doesNotMatch(own, /Try again in a moment/);
  assert.match(card({ hostKeys: true }), /Your hosting service hasn't turned on app sign-ins yet\./);
});

const selection = { provider: "", modelId: "", baseUrl: "", reasoningEffort: "" } as const;
const Field = ({ label, hint, children }: { id: string; label: string; hint?: string; children: React.ReactNode }) => createElement("label", null, label, children, hint);
const custom = { id: "custom:mine", name: "Mine", provider: "custom", auth: "api_key", signedIn: false, canSignIn: false, models: [], needsBaseUrl: true, baseUrl: "https://llm.test/v1" };
const hostOnly = { ...custom, id: "elsewhere", name: "Elsewhere", provider: "elsewhere", auth: "unsupported", needsBaseUrl: false, baseUrl: "" };
const models = { revision: "a".repeat(64), default: selection, maintenance: selection, composioUrl: "", hasComposioKey: false };
/** Every part whose words differ in the app, and what a server says there. */
const parts: [name: string, element: ReactElement, server: RegExp][] = [
  ["Settings", createElement(SettingsNavigation, { current: "agents" }),
    /how OMA is reached[\s\S]*Agents<\/a>.*Hosting<\/a>.*Incidents<\/a>.*Apps<\/a>.*Passwords<\/a>.*External MCP<\/a>.*AI clients<\/a>.*Privacy<\/a>.*Updates &amp; backups<\/a>/],
  ["Agents", createElement(StandaloneModelSettings, { models } as never), /Agent browser/],
  ["First setup", createElement(StandaloneModelSettings, { setup: true, models } as never), /MCP endpoint is already filled in[\s\S]*id="composio-url"[\s\S]*Camofox/],
  ["Models with a sign-in on the host", createElement(ModelPicker, { idPrefix: "p", catalog: { providers: [custom, hostOnly] }, reload() {}, value: { ...selection, provider: "custom", baseUrl: custom.baseUrl }, onChange() {}, Field } as never),
    /Elsewhere · sign in on the agent host/],
  ["Privacy", createElement(PrivacySettings, { setting: { enabled: true, installId: "id-1" } as never }), /which CLI commands ran[\s\S]*On the host, <code>oma analytics disable<\/code>/],
  ["Privacy unread", createElement(PrivacySettings, { setting: null }), /On the host, run <code>oma analytics status<\/code>/],
  ["Models failed", createElement(ModelPicker, { idPrefix: "p", failed: true, reload() {}, value: selection, onChange() {}, Field } as never), /Enter a Hermes provider ID/],
  ["Models", createElement(ModelPicker, { idPrefix: "p", catalog: { providers: [custom] }, reload() {}, value: { ...selection, provider: "custom", baseUrl: custom.baseUrl }, onChange() {}, Field } as never),
    /Hermes custom providers[\s\S]*From the Hermes custom provider “Mine”/],
  ["Claude", createElement(ClaudeSubscriptionGuide, { id: "c", claudeKey: "", onClaudeKey() {} }), /Use a terminal instead[\s\S]*claude setup-token/],
  ["Approval in the chat", createElement(HermesPrompt, { prompt: { kind: "approval", id: "1", command: "ls", description: "" }, onAnswer: async () => undefined } as never), /Hermes is asking to run a command/],
  ["Campaigns", createElement(CampaignLibrary, {}), /Start the full Docker stack/],
  ["Slack", createElement(ChannelGuidePanel, { platform: "slack" }), /hermes-agent\.nousresearch\.com/],
];
const technical = /hermes|docker|terminal|\bssh\b|\bsudo\b|\bCLI\b|\bcontainers?\b|on the host|<code>oma |href="\/(apps|incidents|settings\/(hosting|updates))/i;

test("the app's words are plain: no Hermes, terminal, Docker or host commands, and no way to a hidden page", () => {
  for (const [name, element, server] of parts) {
    const plain = renderToStaticMarkup(element);
    assert.match(plain, server, `${name}: a server says what it always said`);
    const app = renderToStaticMarkup(createElement(DesktopMode.Provider, { value: true }, element));
    assert.doesNotMatch(app, technical, name);
    assert.equal(renderToStaticMarkup(createElement(DesktopMode.Provider, { value: false }, element)), plain, name);
  }
  // The app has no part that keeps this setting, so "still starting" would stand there for good.
  const unread = renderToStaticMarkup(createElement(DesktopMode.Provider, { value: true }, createElement(PrivacySettings, { setting: null })));
  assert.ok(unread.includes("OMA can’t read this setting.") && !unread.includes("still starting"));
  // The app asks for the two keys only. It still sends the usual address of Composio with them.
  const setup = renderToStaticMarkup(createElement(DesktopMode.Provider, { value: true }, createElement(StandaloneModelSettings, { setup: true, models } as never)));
  assert.match(setup, /id="composio-key"[\s\S]*<input type="hidden" name="composioUrl" value="https:\/\/[^"]+"/);
  assert.doesNotMatch(setup.replace(/<[^>]*>/g, " "), /camofox|MCP/i);
  const tabs = renderToStaticMarkup(createElement(DesktopMode.Provider, { value: true }, parts[0][1]));
  assert.deepEqual([...tabs.matchAll(/class="stg-tab"[^>]*>([^<]+)</g)].map(([, label]) => label), ["Agents", "Passwords", "External MCP", "AI clients", "Privacy"]);
});

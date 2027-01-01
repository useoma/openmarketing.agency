import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import test from "node:test";

import { splitAbout } from "../lib/chat/chat-about";
import { campaignBasics } from "../lib/onboarding/campaign-basics";
import { afterStep, beforeStep, currentStep, guidedCampaign, guidePrefix, openingSteps, placeSteps, planIdeas, readGuide, type Guide } from "../lib/onboarding/first-campaign";

const chat = "0f8fad5b-d9cb-469f-a165-70867728950e";
const flow = (goal: string) => ({
  goal, steps: [
    { title: "Listings", text: "Finds the directories.", agent: "researcher", glyph: "baseline", when: "First" },
    { title: "You approve", text: "Nothing goes out until you say yes.", agent: "you", glyph: "approve" },
    { title: "Copy", text: "Writes each listing.", agent: "writer", glyph: "draft" },
    { title: "Checks", text: "Checks the listings.", agent: "researcher", glyph: "results" },
  ],
});
const saved = {
  id: "listings", name: "Public Directory Listings", description: "", orchestrator: "listings__orchestrator",
  agentIds: ["listings__orchestrator", "listings__writer", "listings__researcher", "listings__analyst"],
};

test("the steps go one at a time and remember where in the chat each was shown", () => {
  let guide: Guide = { chat, campaign: "listings", shown: [0] };
  assert.equal(currentStep(guide), "plan");
  guide = afterStep(guide, "plan", 2);
  assert.deepEqual([currentStep(guide), guide.shown], ["agents", [0, 2]]);
  assert.equal(afterStep(guide, "plan", 5), guide, "a second press on the same step changes nothing");
  guide = afterStep(afterStep(guide, "agents", 1), "instructions", 3);
  assert.deepEqual([currentStep(guide), guide.shown], ["connect", [0, 2, 2, 3]], "a step never stands above the one before it");
  const started = afterStep(guide, "connect", 9);
  assert.deepEqual([currentStep(started), started.shown], ["connect", [0, 2, 2, 3, 9]], "finishing the last step is starting the campaign");
  assert.deepEqual(afterStep(started, "connect", 12).shown, [0, 2, 2, 3, 12], "started again after a stop");
  for (const each of [guide, started]) assert.deepEqual(readGuide(JSON.stringify(each)), each);
  assert.ok(JSON.stringify({ ...guide, campaign: "a".repeat(64), shown: Array(5).fill(9999) }).length <= 256, "fits a user mark");
});

test("going back shows the step before again, below what was said since, and never leaves the plan", () => {
  const guide: Guide = { chat, campaign: "listings", shown: [0, 2, 2, 3] };
  const back = beforeStep(guide, "connect", 5);
  assert.deepEqual([currentStep(back), back.shown], ["instructions", [0, 2, 5]]);
  assert.equal(beforeStep(back, "connect", 6), back, "a second press on the same step changes nothing");
  assert.deepEqual(afterStep(back, "instructions", 5).shown, [0, 2, 5, 5], "and on again from there");
  const plan: Guide = { ...guide, shown: [1] };
  assert.equal(beforeStep(plan, "plan", 4), plan);
  assert.deepEqual(beforeStep({ ...guide, shown: [0, 2, 2, 3, 9] }, "connect", 9).shown, [0, 2, 9], "from a campaign that was started and stopped again");
});

test("a guide that can't be read starts over instead of failing the page", () => {
  for (const value of [undefined, "", "no", "{}", JSON.stringify({ chat: "x", shown: [] }), JSON.stringify({ chat, shown: [0] }),
    JSON.stringify({ chat, campaign: "listings", shown: [] })]) assert.equal(readGuide(value), undefined, String(value));
  assert.deepEqual(readGuide(JSON.stringify({ chat, shown: [] })), { chat, shown: [] });
});

test("a campaign that asks something starts with its questions, and its plan leads back to them", () => {
  const question = { id: "video", ask: "Which video tool?", multiple: false, suggested: [], options: [{ id: "a", label: "A", alone: false, tool: true }] };
  assert.deepEqual(openingSteps({}, 3), { shown: [3] });
  const asking: Guide = { chat, campaign: "listings", ...openingSteps({ questions: [question] }, 3) };
  assert.deepEqual([currentStep(asking), readGuide(JSON.stringify(asking))], ["questions", asking]);
  const planned = afterStep(asking, "questions", 2);
  assert.deepEqual([currentStep(planned), planned.asked, planned.shown], ["plan", 3, [3]], "never above the questions");
  const back = beforeStep(planned, "plan", 5);
  assert.deepEqual([currentStep(back), back.asked, back.shown], ["questions", 5, []]);
  assert.equal(beforeStep(back, "questions", 6), back, "nothing comes before them");
  assert.deepEqual(guidedCampaign({ ...saved, questions: [question], answers: { video: ["a"] } }, "planning").answers, { video: ["a"] });
  assert.equal(guidedCampaign({ ...saved, questions: [] }, "planning").questions, undefined);
  assert.match(guidePrefix("questions", { id: "listings", setup: "planning" }), /I see a few questions about what I use now/);
});

test("ideas are the plan's campaigns in the plan's order, with the ones already picked", () => {
  const campaigns = ["seo", "listings", "posts"].map((id) => ({ id, name: id, description: "", notice: id === "seo" ? "Costs money." : undefined }));
  const setup = [{ campaignId: "listings", card: "campaign-1", state: "installed" as const }];
  const ideas = planIdeas(campaigns, ["listings", "posts", "gone", "seo"], setup);
  assert.deepEqual(ideas.map(({ id, picked, notice }) => [id, picked, notice]), [["listings", true, undefined], ["posts", false, undefined], ["seo", false, "Costs money."]]);
  const [planned] = planIdeas([{ ...campaigns[0], requiredIntegrations: [{ id: "zoom", name: "Zoom", slug: "zoom" }] }], ["seo"], []);
  assert.deepEqual(planned.tools, [{ id: "zoom", name: "Zoom", composio: "zoom" }], "the tools its own plan names");
  assert.equal(ideas[0].tools, undefined, "an idea names none yet");
});

test("a card says in plain words what its campaign does, and with which apps", () => {
  const basics = (id: string, name: string, description = "") => {
    const { does, apps } = campaignBasics({ id, name, description });
    return { does, apps: apps.map((each) => each.name) };
  };
  for (const play of readdirSync(new URL("../../oma-agent/oma-bundle/skills/oma/oma-campaigns/plays/", import.meta.url), { withFileTypes: true })) {
    if (!play.isDirectory()) continue;
    const { does, apps } = basics(play.name, "Our campaign", "A line of the agent's own.");
    assert.match(does, /^[A-Z][a-z]+s [^;]{20,80}\.$/, `${play.name} says what it does in one short line`);
    assert.ok(apps.length > 0 && apps.length <= 3, `${play.name} names its apps`);
  }
  assert.deepEqual(basics("buying-intent-listening", "Buyer Questions").apps, ["Reddit", "Hacker News", "X"]);
  assert.deepEqual(basics("buying-intent-listening", "Reddit Posts & Replies", "Answer them before they ask on X.").apps, ["Reddit"], "only where its name says");
  assert.deepEqual(basics("founder-posts", "Founder Posts", "Turn your own LinkedIn into first buyers.").apps, ["LinkedIn"], "or else where its line says");
  assert.deepEqual(basics("product-hunt-launch", "Product Hunt Launch").apps, ["Product Hunt", "YouTube"], "a launch needs both, whatever its name");
  assert.deepEqual(basics("seo-blog-engine-2", "Comparison Pages"), basics("seo-blog-engine", "SEO Blog Engine"), "a second campaign of the same play");
  const zoom = { id: "zoom", name: "Zoom", composio: "zoom" };
  assert.deepEqual(campaignBasics({ id: "webinars", name: "Webinars", description: "One webinar a month.", tools: [zoom] }), { does: "One webinar a month.", apps: [zoom] });
});

test("each step stays where it was shown while the person and OMA go on talking", () => {
  const steps = [{ key: "pick", after: 0 }, { key: "plan", after: 1 }, { key: "running", after: Infinity }];
  const keys = (list: { key: string }[]) => list.map(({ key }) => key);
  const chat = (...ids: string[]) => ids.map((id) => ({ id, role: id.startsWith("u") ? "user" : "assistant" }));
  let placed = placeSteps(steps, chat());
  assert.deepEqual([placed.sent, keys(placed.now), keys(placed.last)], [0, ["pick"], ["plan", "running"]]);
  placed = placeSteps(steps, chat("u1", "a1", "u2", "a2"));
  assert.deepEqual([keys(placed.before("u1")), keys(placed.before("a1")), keys(placed.before("u2"))], [["pick"], [], ["plan"]]);
  assert.deepEqual([keys(placed.now), keys(placed.last)], [[], ["running"]]);
});

test("the play's short plan stands in until the campaign's own is written", () => {
  const early = guidedCampaign({ ...saved, playFlow: flow("Be found.") }, "planning");
  assert.deepEqual([early.plan?.own, early.plan?.flow.goal, early.running], [false, "Be found.", false]);
  const written = guidedCampaign({ ...saved, flow: flow("Get listed."), playFlow: flow("Be found."), installationState: "installed",
    lifecycleState: "paused" }, "installed");
  assert.deepEqual([written.plan?.own, written.plan?.flow.goal, written.running], [true, "Get listed.", false]);
  assert.equal(guidedCampaign({ ...saved, flow: { goal: 3 }, playFlow: flow("Be found.") }, "installed").plan?.own, false, "a broken plan never hides the step");
  const own = guidedCampaign(saved, "planning");
  assert.equal(own.plan, undefined);
  assert.deepEqual(own.team.map(({ role, does }) => [role, does]), [["Team lead", ""], ["Writer", ""], ["Researcher", ""]]);
});

test("the team is told in the order of the plan, each with its first job", () => {
  const { team } = guidedCampaign({ ...saved, playFlow: flow("Be found.") }, "planning");
  assert.deepEqual(team.map(({ role, does }) => [role, does]),
    [["Researcher", "Finds the directories."], ["Writer", "Writes each listing."], ["Team lead", ""]]);
});

test("OMA is told which step the owner sees, and the chat shows only their own words", () => {
  const picking = guidePrefix();
  const planning = guidePrefix("plan", { id: "listings", setup: "planning" });
  const installed = guidePrefix("agents", { id: "listings", setup: "installed" });
  assert.match(picking, /revise the plan/);
  assert.match(planning, /campaign `listings`.*its plan now.*`board\.py steer`.*don’t start it/);
  assert.match(installed, /its team now.*leave it stopped: I start it on the screen myself/);
  for (const prefix of [picking, planning, installed]) {
    assert.deepEqual(splitAbout(`${prefix}\n\nThree posts a week, please.`), { text: "Three posts a week, please." });
  }
});

/** The questions after a campaign was picked: what is asked, what a press does, and how the owner sees them. */

import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { QuestionsStep } from "../app/onboarding/plan/questions-step";
import { installApp, untilRunning } from "../lib/apps/install-app";
import { appsToInstall, askedQuestions, givenAnswers, openingAnswers, pressOption, setupQuestion, type SetupAnswers, type SetupQuestion } from "../lib/onboarding/setup-questions";

const option = (id: string, tool = true, alone = false) => ({ id, label: id.toUpperCase(), tool, alone });
const video: SetupQuestion = { id: "video", ask: "Which video tool?", multiple: true, suggested: [], options: [option("kling"), option("fal"), option("none", false, true)] };
const limit: SetupQuestion = { id: "limit", ask: "How much?", multiple: false, after: "video", suggested: [], options: [option("low", false), option("high", false)] };
const questions = [video, limit];

test("a press picks an option, and pressing it again leaves the question open", () => {
  const press = (question: SetupQuestion, ...keys: string[]) => keys.reduce((answers: SetupAnswers, key) => pressOption(question, answers, key), {});
  assert.deepEqual(press(video, "kling", "fal"), { video: ["kling", "fal"] });
  assert.deepEqual(press(video, "kling", "fal", "none"), { video: ["none"] }, "None excludes the others");
  assert.deepEqual(press(video, "none", "fal"), { video: ["fal"] }, "and they exclude it");
  assert.deepEqual(press(limit, "low", "high"), { limit: ["high"] });
  assert.deepEqual(press(limit, "low", "low"), { limit: [] });
});

test("the limit is asked and sent only with a tool to spend it on", () => {
  const ids = (answers: SetupAnswers) => askedQuestions(questions, answers).map(({ id }) => id);
  assert.deepEqual([ids({}), ids({ video: ["none"] }), ids({ video: ["kling"] })], [["video"], ["video"], ["video", "limit"]]);
  assert.deepEqual(givenAnswers(questions, { video: ["none"], limit: ["low"] }), { video: ["none"] });
  assert.deepEqual(givenAnswers(questions, { video: [] }), {});
});

test("a limit for two kinds of tools is asked with a tool for either, and once", () => {
  const pictures: SetupQuestion = { ...video, id: "pictures", options: [option("gemini"), option("fal"), option("none", false, true)] };
  const both = [video, pictures, { ...limit, after: ["video", "pictures"], only: ["kling", "fal"] }];
  const asks = (answers: SetupAnswers) => askedQuestions(both, answers).filter(({ id }) => id === "limit").length;
  assert.deepEqual([asks({}), asks({ video: ["none"], pictures: ["gemini"] }), asks({ video: ["none"], pictures: ["fal"] }), asks({ video: ["kling"] }),
    asks({ video: ["kling"], pictures: ["fal"] })], [0, 0, 1, 1, 1]);
  assert.deepEqual(both.map((question) => setupQuestion.parse(question).after), [undefined, undefined, ["video", "pictures"]]);
});

test("the research picks ahead until the owner answered, also when they left all open", () => {
  const known = [{ ...video, suggested: ["fal"] }, limit];
  assert.deepEqual(openingAnswers({ questions: known }), { video: ["fal"] });
  assert.deepEqual(openingAnswers({ questions: known, answers: {} }), {});
  assert.deepEqual(openingAnswers({}), {});
});

test("an app is installed only for a yes to a question that is still asked", () => {
  const blog: SetupQuestion = { id: "blog", ask: "Where?", multiple: false, suggested: [], options: [option("wordpress"), option("none")] };
  const own: SetupQuestion = { id: "own", ask: "Install one?", multiple: false, after: "blog", only: ["none"], suggested: [],
    options: [{ ...option("yes"), install: "wordpress" }, option("no", false)] };
  const apps = (answers: SetupAnswers) => appsToInstall([blog, own], answers);
  assert.deepEqual(apps({ blog: ["none"], own: ["yes"] }), ["wordpress"]);
  assert.deepEqual([apps({ blog: ["none"], own: ["no"] }), apps({ blog: ["none"] }), apps({ blog: ["wordpress"], own: ["yes"] })], [[], [], []]);
});

test("a question is not asked once the one before it isn't, whatever was picked there", () => {
  const after = (id: string, first: string): SetupQuestion => ({ id, ask: id, multiple: false, after: first, suggested: [], options: [{ ...option("yes"), install: "umami" }, option("no", false)] });
  const chain = [video, after("second", "video"), after("third", "second")], picked = { second: ["yes"], third: ["yes"] };
  assert.equal(askedQuestions(chain, { video: ["kling"], ...picked }).length, 3);
  assert.deepEqual(askedQuestions(chain, { video: ["none"], ...picked }).map(({ id }) => id), ["video"]);
  assert.deepEqual(appsToInstall(chain, { video: ["none"], ...picked }), []);
});

test("an app that is still coming up is waited for", async () => {
  const states = ["starting", "starting", "running"];
  const client = { inventory: async () => ({ instance_id: "host", initialized: true, apps: [{ app_id: "wordpress", name: "WordPress", description: "", version: "1", installable: true, settings: [],
    deployment: { deployment_id: "one", version: "1", state: states.length > 1 ? states.shift()! : states[0], url: null } }] }) };
  assert.equal(await untilRunning("wordpress", new AbortController().signal, client, 0), "installed");
});

test("an install sets the host up first, waits for the end and never installs twice", async () => {
  const host = { initialized: false, state: "", fails: false, done: [] as string[] };
  const client = {
    inventory: async () => ({ instance_id: "host", initialized: host.initialized, apps: [{ app_id: "umami", name: "Umami", description: "", version: "1", installable: true, settings: [],
      deployment: host.state ? { deployment_id: "one", version: "1", state: host.state, url: null } : null }] }),
    preview: async ({ action }: { action: string }) => ({ plan_id: action, steps: [] }),
    execute: async (plan: string) => ({ operation_id: plan, status: "running" as const }),
    status: async (id: string) => {
      host.done.push(id);
      if (id === "install" && host.fails) return { operation_id: id, status: "failed" as const, error: "No space left." };
      if (id === "init") host.initialized = true; else host.state = "running";
      return { operation_id: id, status: "succeeded" as const };
    },
  };
  const install = () => installApp("umami", new AbortController().signal, client, 0);
  host.fails = true;
  await assert.rejects(install, /No space left/);
  host.fails = false;
  assert.equal(await install(), "installed");
  assert.equal(await install(), "installed");
  assert.deepEqual(host.done, ["init", "install", "install"]);
});

test("the owner sees what they picked, and afterwards only what they answered", () => {
  const show = (answers: SetupAnswers, done = false) => renderToStaticMarkup(createElement(QuestionsStep, { questions, answers, done, onChange: () => {} }));
  const open = show({ video: ["kling"] });
  assert.match(open, /aria-pressed="true"[^>]*>KLING</);
  assert.match(open, /aria-pressed="false"[^>]*>FAL</);
  assert.match(open, /Leave one open.*Which video tool\?.*Pick all that fit.*How much\?/);
  const done = show({ video: ["kling"] }, true);
  assert.doesNotMatch(done, /How much|Leave one open|Pick all/);
  assert.equal(done.match(/<button/g)?.length, done.match(/disabled=""/g)?.length);
  assert.doesNotMatch(show({}, true), /<button/);
});

test("a question that offers to install an app shows its logo and name", () => {
  const ask: SetupQuestion = { id: "install", ask: "Should OMA install Umami to count them?", multiple: false, suggested: [], options: [
    { id: "yes", label: "Yes, install it", alone: false, tool: true, install: "umami" }, { id: "no", label: "No", alone: false, tool: false }] };
  const show = (question: SetupQuestion) =>
    renderToStaticMarkup(createElement(QuestionsStep, { questions: [question], answers: { install: ["yes"] }, done: false, onChange: () => {} }));
  assert.match(show(ask), /Should OMA install <span class="fc-ask-app"><img [^>]*alt=""[^>]*\/><strong>Umami<\/strong><\/span> to count them\?/);
  assert.match(show({ ...ask, ask: "Should OMA count them?" }), /<p[^>]*>Should OMA count them\?<\/p>/, "a question that doesn't name the app stays as it is");
});

/** The best thing a finished research step found, said in a few words, for the moment that celebrates it. */

import type { Finding } from "./onboarding-findings";

export type Win = { title: string; detail: string };

const named = 3;

/** "Website, Blog, X and 3 more". */
function listed(names: string[]) {
  const rest = names.length - named;
  if (rest > 1) return `${names.slice(0, named).join(", ")} and ${rest} more`;
  return names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

/** Only what was found is said: a step whose report has nothing short to show is just done. */
export function winOf({ step, title, summary, tags, stats, themes }: Finding): Win {
  if (step === "brand") {
    return tags.length ? { title: `Found you in ${tags.length} ${tags.length === 1 ? "place" : "places"}`, detail: listed(tags) }
      : { title: "OMA knows your brand now", detail: "" };
  }
  if (step === "market") {
    const stat = stats?.[0];
    return stat ? { title: stat.value, detail: stat.label } : { title: "Your market is mapped", detail: "" };
  }
  if (step === "search") {
    const [first, second] = (themes ?? []).flatMap(({ seeds }) => seeds.slice(0, 1));
    return first ? { title: `You could win “${first}”`, detail: second ? `And “${second}”, in search` : "In search" }
      : { title: "Your search presence is mapped", detail: "" };
  }
  if (step === "posts") {
    const none = /^Collected 0 posts/.test(summary);
    if (none || !summary) return { title: "Your social channels are checked", detail: none ? "No posts of yours to learn from yet" : "" };
    return { title: "Your posts are in", detail: /^.+?[.!?](?=\s|$)/.exec(summary)?.[0] ?? "" };
  }
  return { title: "Your playbook is written", detail: title };
}

const celebratedKey = "oma.onboarding.celebrated";
/** Also kept here, so a browser without storage doesn't celebrate the same step on every poll. */
const celebrated = new Set<string>();

function saved(): string[] {
  try {
    const value: unknown = JSON.parse(window.localStorage.getItem(celebratedKey) ?? "[]");
    return Array.isArray(value) ? value.filter((key) => typeof key === "string") : [];
  } catch { return []; }
}

/** `key` names a step and when it finished, so a step that runs again is celebrated again. */
export const wasCelebrated = (key: string) => celebrated.has(key) || saved().includes(key);

export function markCelebrated(key: string) {
  celebrated.add(key);
  try { window.localStorage.setItem(celebratedKey, JSON.stringify([...saved(), key].slice(-24))); } catch { /* Storage is off: this page still remembers. */ }
}

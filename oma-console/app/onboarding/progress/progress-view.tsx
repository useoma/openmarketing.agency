/**
 * Step 2: the research as it happens, which becomes "Your marketing plan" once every step is done. On the left, OMA's
 * thoughts stream in as the research workers act; on the right, six cards go from a skeleton to what each step found.
 * Once the plan is ready the thoughts sum it up and lead on to picking campaigns.
 */

"use client";

import { ArrowLeft, ArrowRight, Bell, BellRing, Heart, Image as ImageIcon, MessageCircle, TriangleAlert, X, Zap } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useActionState, useEffect, useRef, useState, useSyncExternalStore, type CSSProperties, type ReactNode } from "react";

import { leaveSetup } from "@/app/actions/leave-setup";
import { retryProjectSetup } from "@/app/actions/project-setup";
import {
  ChannelMark, CrewStack, Cushion, findings as findingArt, HarborDialog, objects, type FindingArt, type HarborTone,
} from "@/components/design-system";
import { captureUsage } from "@/components/shell/product-analytics";
import { MarkdownContent } from "@/components/documents/workspace-document";
import { markCelebrated, wasCelebrated, winOf } from "@/lib/onboarding/celebration";
import { platformName, type CampaignPreview, type Finding, type FindingStep, type MarketStat, type PostPreview } from "@/lib/onboarding/onboarding-findings";
import { mergeActivity, type FeedItem, type ResearchStep, type StepId } from "@/lib/onboarding/onboarding-progress";
import { plainActions } from "@/lib/onboarding/plain-actions";
import { askForNotice, readyNotice, sendNotice, subscribeToNotice, type ReadyNotice } from "@/lib/onboarding/ready-notice";
import type { OnboardingProgress } from "@/lib/server/onboarding/onboarding-progress";
import { DesktopMode, useDesktopMode, usePlainWords } from "@/components/shell/desktop-mode";
import { stillStarting } from "@/lib/desktop/plain-words";

import { campaignCount } from "../campaign-look";
import { useSailIn } from "../sail-in";
import { useNow, useOnboardingProgress, useTabTitle } from "../use-onboarding-progress";

type CardLook = { title: string; art: FindingArt; tone: HarborTone };

const looks: Record<StepId, CardLook> = {
  brand: { title: "Brand Discovery", art: "brand", tone: "mint" },
  market: { title: "Marketing Research", art: "market", tone: "peach" },
  search: { title: "Search Footprint", art: "search", tone: "lilac" },
  posts: { title: "Social Search", art: "posts", tone: "sky" },
  playbook: { title: "Playbook", art: "playbook", tone: "lemon" },
  campaigns: { title: "Campaigns", art: "campaigns", tone: "peach" },
};

const reportTitle: Record<FindingStep, string> = {
  brand: "Your brand profile", market: "Your market report", search: "Your search report",
  posts: "Your social analysis", playbook: "Your strategy",
};

/** The steps that write the plan; the ones before them only find things out. */
const planSteps: ReadonlySet<StepId> = new Set(["playbook", "campaigns"]);

const minute = 60_000;
/** Usual step lengths. They only pace the bar: a run can take far longer, so the page never says how long is left. */
const typicalMs: Record<Exclude<StepId, "campaigns">, number> = {
  brand: 4 * minute, market: 4 * minute, search: 6 * minute, posts: 3.5 * minute, playbook: 5 * minute,
};

const shownBubbles = 5;
/** How long a finished step waits for what it found before it is celebrated without, as when its report can't be read. */
const lateFindingMs = 10_000;
/** Paper thrown from the middle of the screen: each piece has its own way out, turn, size and colour. */
const paper = ["peach", "mint", "lilac", "sky", "lemon"];
const confetti = Array.from({ length: 80 }, (_, index) => {
  const angle = index * 2.4;
  const reach = 0.35 + ((index * 37) % 65) / 100;
  return {
    "--x": `${Math.round(Math.cos(angle) * reach * 52)}vw`, "--y": `${Math.round(Math.sin(angle) * reach * 46 - 8)}vh`,
    "--turn": `${(index % 2 ? 1 : -1) * (300 + (index * 53) % 500)}deg`, "--late": `${(index * 29) % 260}ms`,
    width: 8 + index % 4 * 2, height: index % 3 ? 14 : 9, borderRadius: index % 5 ? 2 : 99, background: `var(--harbor-${paper[index % 5]}-deep)`,
  } as CSSProperties;
});
const shownPosts = 3;
const shownChannels = 6;
const clock = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

/** "4:38" from milliseconds. */
function minutes(ms: number) {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

const number = (index: number) => String(index + 1).padStart(2, "0");

const placeholderSteps: ResearchStep[] = (["brand", "market", "search", "posts", "playbook", "campaigns"] as const).map((id) => ({
  id, label: { brand: "Brand", market: "Market", search: "Search", posts: "Social posts", playbook: "Playbook", campaigns: "Campaigns" }[id],
  state: "waiting", now: "", startedAt: null, completedAt: null, problem: "",
}));

/** `problem`: what the desktop app says while `offline`. Its button uses `look` to read again at once. */
type Lost = Pick<ReturnType<typeof useOnboardingProgress>, "offline" | "problem" | "look">;

export function ProgressView({ initial, site, desktop = false }: {
  initial?: OnboardingProgress; site: string;
  /** This Console runs inside the desktop app. */
  desktop?: boolean;
}) {
  const router = useRouter();
  const notice = useSyncExternalStore<ReadyNotice>(subscribeToNotice, readyNotice, () => "unsupported");
  const { progress, offline, problem, look } = useOnboardingProgress(initial, { background: notice === "on" });
  const now = useNow();
  const ready = progress?.phase === "review";
  const confirmed = progress?.phase === "launching" || progress?.phase === "saved";
  const [report, setReport] = useState<FindingStep | null>(null);
  const openReport = (step: FindingStep) => {
    captureUsage("onboarding_report_opened", { report: step });
    setReport(step);
  };

  // Confirmed from another tab: the second stage is followed on the dashboard.
  useEffect(() => {
    if (confirmed) router.replace("/home");
  }, [confirmed, router]);

  const steps = progress?.steps.length ? progress.steps : placeholderSteps;
  const done = steps.filter(({ state }) => state === "done").length;
  const name = progress?.brandName ?? site;
  useTabTitle(ready ? `✓ Your plan is ready · ${name}` : `(${done}/${steps.length}) Researching ${name}`);

  // An owner who asked is told when the plan is ready or a step stops, not what was so when the page opened.
  const stuck = steps.find(({ state }) => state === "blocked")?.label ?? "";
  const known = useRef<{ ready: boolean; stuck: string } | null>(null);
  const loaded = progress !== undefined;
  useEffect(() => {
    if (!loaded) return;
    const before = known.current;
    known.current = { ready, stuck };
    if (!before) return;
    if (ready && !before.ready) sendNotice("Your marketing plan is ready", `Open OMA to pick campaigns for ${name}.`, true);
    else if (stuck && stuck !== before.stuck) sendNotice("OMA needs you", `${stuck} needs attention before the research can go on.`, false);
  }, [loaded, ready, stuck, name]);

  const found = new Map((progress?.findings ?? []).map((finding) => [finding.step, finding]));
  const reports = steps.flatMap(({ id, state }) => id !== "campaigns" && state === "done" && found.get(id)?.report ? [id] : []);
  // Opened from the start form, the top bar and the plan fade in as the sea settles (the sea is the page's).
  const sailing = useSailIn();

  return (
    <DesktopMode.Provider value={desktop}><div className="flow-research-page" data-sail-in={sailing || undefined}>
      <TopBar progress={progress} steps={steps} ready={ready} now={now} />
      <div className="flow-research">
        <Thinking progress={progress} steps={steps} ready={ready} offline={offline} problem={problem} look={look} now={now} site={site} notice={notice} />
        <main id="main-content" tabIndex={-1} className="flow-board" aria-labelledby="flow-board-title">
          <h1 id="flow-board-title">{ready ? "Your marketing plan" : `Researching ${name}`}</h1>
          <ol className="flow-cards">
            {steps.map((step) => (
              <StepCard key={step.id} step={step}
                finding={found.get(step.id === "campaigns" ? "playbook" : step.id as FindingStep)} onReport={openReport} />
            ))}
          </ol>
        </main>
      </div>
      {report && <FullReport step={report} reports={reports} onStep={openReport} onClose={() => setReport(null)} />}
    </div>
    {!confirmed && <Celebration steps={steps} findings={found} paused={report !== null} onReport={openReport} />}</DesktopMode.Provider>
  );
}

/** Leave, and how far along the setup is. */
function TopBar({ progress, steps, ready, now }: {
  progress?: OnboardingProgress; steps: ResearchStep[]; ready: boolean; now: number | null;
}) {
  const done = steps.filter(({ state }) => state === "done").length;
  const running = steps.filter(({ state }) => state === "running" && now !== null);
  // The bar slows down as it fills: half way at a real run's length, about twice the usual one, and never full before the
  // step is done, so a slow step still moves and doesn't look finished.
  const fill = ready ? 1 : !running.length ? 0 : Math.max(0.04, running.reduce((sum, step) => {
    const spent = Math.max(0, now! - (step.startedAt ?? now!));
    return sum + spent / (spent + 2 * typicalMs[step.id === "campaigns" ? "playbook" : step.id]);
  }, 0) / running.length);
  const label = ready ? "Plan ready" : !progress || progress.phase === "starting" ? "Getting started"
    : steps.some(({ state }) => state === "blocked") ? "Needs a look" : `${done} of ${steps.length} done`;
  const upcoming = ready ? 0 : Math.max(0, steps.length - done - 1);
  return (
    <header className="flow-topbar">
      <form action={leaveSetup} className="flow-topbar-out">
        <button type="submit" className="flow-topbar-close" aria-label="Leave setup for now" title="Leave setup for now">
          <X size={16} strokeWidth={2.2} aria-hidden="true" />
        </button>
      </form>
      <div className="flow-meter" role="progressbar" aria-label="Research steps done" aria-valuemin={0} aria-valuemax={steps.length}
        aria-valuenow={done} aria-valuetext={`${done} of ${steps.length} research steps done`}>
        {steps.slice(0, done).map(({ id }) => <span key={id} className="flow-meter-pill" data-done="" />)}
        <span className="flow-meter-bar"><span style={{ "--fill": fill } as CSSProperties} /></span>
        {Array.from({ length: upcoming }, (_, index) => <span key={index} className="flow-meter-pill" />)}
      </div>
      <span className="flow-topbar-left" role="status">{label}<Zap size={17} fill="currentColor" strokeWidth={0} aria-hidden="true" /></span>
    </header>
  );
}

/** OMA's thoughts: what the research workers are doing, then what they found, then the way on. */
function Thinking({ progress, steps, ready, offline, problem, look, now, site, notice }: Lost & {
  progress?: OnboardingProgress; steps: ResearchStep[]; ready: boolean; now: number | null;
  site: string; notice: ReadyNotice;
}) {
  const starts = steps.flatMap(({ startedAt }) => startedAt === null ? [] : [startedAt]);
  const ends = steps.flatMap(({ completedAt }) => completedAt === null ? [] : [completedAt]);
  const began = starts.length ? Math.min(...starts) : null;
  const time = began === null ? "" : ready ? (ends.length ? minutes(Math.max(...ends) - began) : "")
    : now !== null ? minutes(now - began) : "";
  const running = steps.find(({ state }) => state === "running");
  // Only while the research goes on by itself: a stop needs the person, and takes as long as they do.
  const waiting = !ready && !offline && !steps.some(({ state }) => state === "blocked")
    && !(progress?.phase === "starting" && ["question", "stopped", "finished"].includes(progress.setupRun ?? ""));

  const doing = !progress ? "Connecting to OMA…" : progress.phase === "starting" ? `Getting ready to read ${site}…`
    : running?.now ?? (waiting ? "Lining up the next step…" : "");
  const thoughts: { id: string; text: string }[] = ready
    ? [...(progress?.feed ?? []).filter(({ tone }) => tone === "done").slice(-5).map(({ id, text }) => ({ id, text })),
      { id: "ready", text: "Your plan is ready. Next, I’ll turn it into campaign ideas for you to pick and draft." }]
    : plainActions(progress?.activity, site, shownBubbles).map((text) => ({ id: text, text }));
  if (!ready && !thoughts.length && doing) thoughts.push({ id: "doing", text: doing });

  const log = ready ? mergeActivity(progress?.feed ?? [], progress?.activity) : [];

  return (
    <aside className="flow-think" aria-label="What OMA is doing" data-ready={ready || undefined}>
      {waiting && <Coffee notice={notice} />}
      <div className="flow-think-top">
        <p className="flow-think-head" data-ready={ready || undefined}>
          <span className="flow-think-dot" aria-hidden="true" />{ready ? "Plan ready" : "Thinking"}{time && <>&nbsp;&nbsp;·&nbsp;&nbsp;{time}</>}
        </p>
        {log.length > 0 && <ActivityLog items={log} showTimes={now !== null} />}
      </div>
      <ol className="flow-thoughts" aria-live="polite">
        {thoughts.map(({ id, text }, index) => {
          const live = waiting && index === thoughts.length - 1;
          return (
            <li key={id} className="flow-thought" data-live={live || undefined}>
              <span>{text}</span>
              {live && <span className="flow-typing" aria-hidden="true"><i /><i /><i /></span>}
            </li>
          );
        })}
        <Alerts progress={progress} offline={offline} problem={problem} look={look} site={site} />
      </ol>
      {ready && (
        <Cushion asChild tone="coal" size="control" className="flow-think-next">
          <Link href="/onboarding/plan">Next: pick campaigns<ArrowRight size={16} strokeWidth={2} aria-hidden="true" /></Link>
        </Cushion>
      )}
    </aside>
  );
}

/** Brings a step's card into view, wherever the board is scrolled to. */
function scrollToCard(id: StepId) {
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(`flow-card-${id}`)?.closest("li")?.scrollIntoView({ block: "center", behavior: calm ? "auto" : "smooth" });
}

/** Ends a step's celebration for good, and brings its card into view. `key` is the step with when it finished. */
function endCelebration(key: string) {
  markCelebrated(key);
  scrollToCard(key.split(":")[0] as StepId);
}

/**
 * Every finished step takes the whole screen: its picture, the best thing it found, and confetti. It stays until the
 * person goes on to what was found, so none is missed. Steps finish in any order and some at once: the next one waits
 * until this one and the report it opened are closed, or until the page is in view again.
 */
function Celebration({ steps, findings, paused, onReport }: {
  steps: ResearchStep[]; findings: ReadonlyMap<FindingStep, Finding>; paused: boolean; onReport: (step: FindingStep) => void;
}) {
  const [showing, setShowing] = useState<string | null>(null);
  const findingOf = (id: StepId) => {
    const finding = findings.get(id === "campaigns" ? "playbook" : id);
    return id === "campaigns" && !finding?.campaigns?.length ? undefined : finding;
  };
  // Each with when it finished, so a step that ran again is new. A "?" says that what it found isn't here yet.
  const finished = steps.filter(({ state }) => state === "done")
    .map(({ id, completedAt }) => `${id}:${completedAt ?? ""}${findingOf(id) ? "" : "?"}`).join(" ");

  useEffect(() => {
    if (showing || paused || !finished) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const celebrate = () => {
      clearTimeout(timer);
      if (document.visibilityState !== "visible") return;
      const news = finished.split(" ").filter((key) => !wasCelebrated(key.replace("?", "")));
      const next = news.find((key) => !key.endsWith("?")) ?? news[0];
      if (next) timer = setTimeout(() => setShowing(next.replace("?", "")), next.endsWith("?") ? lateFindingMs : 700);
    };
    celebrate();
    document.addEventListener("visibilitychange", celebrate);
    return () => { clearTimeout(timer); document.removeEventListener("visibilitychange", celebrate); };
  }, [finished, paused, showing]);

  useEffect(() => {
    if (!showing) return;
    // An Escape that closed a dialog above it was not meant for it.
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape" && !event.defaultPrevented) { setShowing(null); endCelebration(showing); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showing]);

  const id = showing?.split(":")[0] as StepId | undefined;
  const finding = id && findingOf(id);
  const win = !id ? null : id !== "campaigns" ? winOf(finding ?? { step: id, title: "", summary: "", tags: [], groups: [] })
    : { title: "Your marketing plan is ready", detail: finding?.campaigns ? `${campaignCount(finding.campaigns.length)} to pick from` : "" };
  // The campaigns have no report: their card is it.
  const report = id !== "campaigns" && finding?.report ? finding.step : null;
  return (
    <div role="status" className="flow-party" data-on={win ? "" : undefined}>
      {showing && id && win && (
        <div key={showing} className="flow-party-stage" data-tint={looks[id].tone}>
          <span className="flow-party-paper" aria-hidden="true">{confetti.map((style, index) => <i key={index} style={style} />)}</span>
          <div className="flow-party-win">
            {/* eslint-disable-next-line @next/next/no-img-element -- a decorative picture from public/ */}
            <span className="flow-party-art"><img src={findingArt[looks[id].art].src ?? undefined} alt="" /></span>
            <p>{looks[id].title} done</p>
            <strong>{win.title}</strong>
            {win.detail && <span className="flow-party-detail">{win.detail}</span>}
            <Cushion asChild tone="coal" size="control">
              <button type="button" onClick={() => { setShowing(null); endCelebration(showing); if (report) onReport(report); }}>
                {id === "campaigns" ? "See the campaigns" : report ? "See what I found" : "Continue"}<ArrowRight size={16} strokeWidth={2} aria-hidden="true" />
              </button>
            </Cushion>
          </div>
        </div>
      )}
    </div>
  );
}

/** The wait is long enough for a coffee: a steaming cup, and that nobody has to sit and watch. */
function Coffee({ notice }: { notice: ReadyNotice }) {
  return (
    <div className="flow-coffee">
      <span className="flow-coffee-cup" aria-hidden="true">
        <span className="flow-coffee-mug">
          {/* eslint-disable-next-line @next/next/no-img-element -- a decorative picture from public/ */}
          <img src={objects.coffee.src ?? undefined} alt="" width={68} height={60} />
          <b>OMA</b>
        </span>
        {[20, 27, 34].map((x) => (
          <svg key={x} width="8" height="16" viewBox="0 0 8 16" style={{ left: x }}>
            <path d="M3.97 15C.97 12 6.97 10 3.97 7 1.47 4.5 5.97 3 3.97 1" />
          </svg>
        ))}
      </span>
      <div>
        <p><strong>Grab a coffee.</strong> This takes a while. OMA keeps working if you leave this page.</p>
        {notice === "off" && (
          <button type="button" className="flow-notice" onClick={() => void askForNotice()}>
            <Bell size={13} strokeWidth={2.2} aria-hidden="true" />Tell me when it’s ready
          </button>
        )}
        <span role="status">
          {notice === "on" && <span className="flow-notice"><BellRing size={13} strokeWidth={2.2} aria-hidden="true" />I’ll tell you. Keep this tab open.</span>}
          {notice === "blocked" && <span className="flow-notice">Your browser blocks notifications from this page.</span>}
        </span>
      </div>
    </div>
  );
}

/** The way to a stopped step's "Try again", inside a `leaveSetup` form: until the plan is confirmed, a link to Approvals is sent back here. */
function OpenApprovals() {
  return <><input type="hidden" name="to" value="approvals" /><button type="submit" className="flow-link-button">Open Approvals</button></>;
}

/** Everything that needs the user: a lost connection, a question before the research starts, or a stuck step. */
function Alerts({ progress, offline, problem = stillStarting, look, site }: Lost & { progress?: OnboardingProgress; site: string }) {
  const [retry, retryAction, retrying] = useActionState(retryProjectSetup, {});
  const say = usePlainWords();
  const desktop = useDesktopMode();
  const lines: ReactNode[] = [];
  if (offline) lines.push(<p key="offline">{desktop ? problem : "Can’t reach oma-agent right now. Checking again in a few seconds."}{desktop && <>{" "}
    <button type="button" className="flow-link-button" onClick={look}>Try again</button></>}</p>);
  if (progress?.phase === "starting" && progress.setupRun === "question") {
    lines.push(<form key="question" action={leaveSetup}>{say("oma-agent")} has a question before it starts reading {site}.{" "}
      <input type="hidden" name="to" value="chat" /><button type="submit" className="flow-link-button">Answer in Chat</button></form>);
  }
  if (progress?.phase === "starting" && (progress.setupRun === "stopped" || progress.setupRun === "finished")) {
    lines.push(
      <form key="stopped" action={retryAction}>
        {retry.error ?? "Onboarding stopped before the research began."}{" "}
        <button type="submit" disabled={retrying}>{retrying ? "Starting again…" : "Try again"}</button>
      </form>,
    );
  }
  for (const step of progress?.steps ?? []) {
    if (step.state === "blocked") {
      lines.push(<form key={step.id} action={leaveSetup}><strong>{step.label}</strong> needs attention: {step.problem} <OpenApprovals /></form>);
    }
  }
  if (!lines.length) return null;
  return (
    <li className="flow-thought" data-tone="warning" role="alert">
      <TriangleAlert size={15} aria-hidden="true" />
      <div>{lines}</div>
    </li>
  );
}

function StepCard({ step, finding, onReport }: { step: ResearchStep; finding?: Finding; onReport: (step: FindingStep) => void }) {
  const look = looks[step.id];
  const art = findingArt[look.art].src;
  const filled = step.state === "done";
  return (
    <li className="flow-slot" data-state={step.state}>
      <article className="flow-card" data-tint={look.tone} aria-busy={step.state === "running" || undefined}
        aria-labelledby={`flow-card-${step.id}`}>
        {step.state === "running" && <span className="flow-card-pill" data-tone="coal"><span className="flow-spinner" aria-hidden="true" />{planSteps.has(step.id) ? "Drafting" : "Researching"}</span>}
        {step.state === "waiting" && <span className="flow-card-pill">Up next</span>}
        {step.state === "blocked" && <span className="flow-card-pill" data-tone="peach"><TriangleAlert size={12} aria-hidden="true" />Needs a look</span>}
        {/* A decorative picture from public/; next/image would add nothing here. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img className={filled ? "flow-card-art ds-pop" : "flow-card-art"} src={art ?? undefined} alt="" aria-hidden="true" />
        <h2 id={`flow-card-${step.id}`}>{look.title}</h2>
        {filled ? <div className="flow-card-body ds-reveal"><Findings id={step.id} finding={finding} onReport={onReport} /></div>
          : step.state === "blocked" ? <form action={leaveSetup} className="flow-card-problem">{step.problem} <OpenApprovals /></form>
            : <Skeleton />}
        {step.state === "running" && <span className="flow-card-shimmer" aria-hidden="true" />}
        {step.state === "running" && step.now && <span className="sr-only" role="status">{step.now}</span>}
      </article>
    </li>
  );
}

/** Grey lines where the findings will go, as the design drafts them. */
function Skeleton() {
  return (
    <div className="flow-skeleton" aria-hidden="true">
      <span className="flow-skeleton-lines" data-size="head"><i style={{ width: 220 }} /><i style={{ width: 160 }} /></span>
      <span className="flow-skeleton-lines"><i style={{ width: "100%" }} /><i style={{ width: "91%" }} /><i style={{ width: "73%" }} /></span>
      <span className="flow-skeleton-chips"><b><i style={{ width: 38 }} /></b><b><i style={{ width: 54 }} /></b><b><i style={{ width: 30 }} /></b></span>
      <span className="flow-skeleton-rows"><i style={{ width: 208 }} /><i style={{ width: 178 }} /><i style={{ width: 228 }} /></span>
    </div>
  );
}

const firstSentence = /^(.{20,160}?[.!?])\s+(.+)$/s;

/** What a finished step found. A step whose preview hasn't loaded says so instead. */
function Findings({ id, finding, onReport }: { id: StepId; finding?: Finding; onReport: (step: FindingStep) => void }) {
  if (!finding || (id === "campaigns" && !finding.campaigns?.length)) {
    return <p className="flow-card-quiet">Saved. Preparing the preview…</p>;
  }
  if (id === "campaigns") return <CampaignRows campaigns={finding.campaigns!} />;
  const groups = finding.groups.filter(({ items }) => items.length);
  const more = finding.report ? <button type="button" className="flow-card-more" onClick={() => onReport(finding.step)}>
    Read the full report<ArrowRight size={13} strokeWidth={2.2} aria-hidden="true" /></button> : null;

  if (id === "brand") {
    const [, lead] = firstSentence.exec(finding.summary) ?? [null, finding.summary];
    return (
      <>
        {lead && <Section label="Research findings"><p className="flow-card-lead">{lead}</p></Section>}
        {finding.tags.length > 0 && <Section label="Where you show up"><Channels names={finding.tags} /></Section>}
        {groups.map((group) => <Section key={group.label} label={group.label}><Bullets items={group.items} /></Section>)}
        {more}
      </>
    );
  }

  if (id === "market") {
    const facts = groups.find(({ label }) => label === "Key facts")?.items ?? [];
    const meaning = groups.find(({ label }) => label !== "Key facts")?.items ?? [];
    const lead = finding.summary || facts[0];
    // One list per card, like the others: what it means when the report says, otherwise the facts the lead didn't use.
    const list = meaning.length ? { label: "What it means for you", items: meaning }
      : { label: "Key facts", items: facts.filter((fact) => fact !== lead) };
    return (
      <>
        <Section label="Market findings">
          {lead && <p className="flow-card-lead">{lead}</p>}
          {finding.stats && finding.stats.length > 0 && <Stats stats={finding.stats} />}
        </Section>
        {list.items.length > 0 && <Section label={list.label}><Bullets items={list.items} /></Section>}
        {more}
      </>
    );
  }

  if (id === "search") {
    return (
      <>
        <Section label="Search findings">
          <p className="flow-card-lead">{finding.summary || "Saved your pages, the search demand around them, and who ranks."}</p>
          {finding.stats && finding.stats.length > 0 && <Stats stats={finding.stats} />}
        </Section>
        {finding.themes && finding.themes.length > 0 && (
          <Section label="Searches you could win">
            <ul className="flow-searches">
              {finding.themes.slice(0, 2).map((theme) => (
                <li key={theme.name}><span>{theme.seeds[0] ?? theme.name}</span>{theme.intent && <em>{theme.intent}</em>}</li>
              ))}
            </ul>
          </Section>
        )}
        {groups.map((group) => <Section key={group.label} label={group.label}><Bullets items={group.items.slice(0, 1)} /></Section>)}
        {more}
      </>
    );
  }

  if (id === "posts") {
    const [, lead, rest] = firstSentence.exec(finding.summary) ?? [null, finding.summary, ""];
    return (
      <>
        <Section label="Social findings">
          {lead && <p className="flow-card-lead">{lead}</p>}
          {finding.posts && finding.posts.length > 0 && (
            <ul className="flow-posts" aria-label="Your recent posts">
              {finding.posts.slice(0, shownPosts).map((post) => <PostTile key={post.key} post={post} />)}
            </ul>
          )}
          {rest && <p className="flow-card-quiet">{rest}</p>}
        </Section>
        {groups.map((group) => <Section key={group.label} label={group.label}><Bullets items={group.items} /></Section>)}
        {more}
      </>
    );
  }

  const priorities = groups.find(({ label }) => label === "Priorities")?.items ?? [];
  return (
    <>
      <Section label="Positioning">
        <p className="flow-card-lead flow-card-strong">{finding.title}</p>
        {finding.summary && <p className="flow-card-lead">{finding.summary}</p>}
      </Section>
      {priorities.length > 0 && (
        <Section label="Priorities">
          <ol className="flow-priorities">
            {priorities.slice(0, 3).map((item, index) => <li key={item}><span>{number(index)}</span>{item}</li>)}
          </ol>
        </Section>
      )}
      {more}
    </>
  );
}

function Section({ label, children }: { label: string; children: ReactNode }) {
  return <section className="flow-card-section"><h3>{label}</h3>{children}</section>;
}

/** At most two points per list, so every card carries about the same amount of text; the full report has the rest. */
function Bullets({ items }: { items: string[] }) {
  return <ul className="flow-bullets">{items.slice(0, 2).map((item) => <li key={item}>{item}</li>)}</ul>;
}

/** Headline numbers as three small tiles, each with what it counts. */
function Stats({ stats }: { stats: MarketStat[] }) {
  return (
    <ul className="flow-stats">
      {stats.slice(0, 3).map((stat) => <li key={stat.label}><strong>{stat.value}</strong><span title={stat.label}>{stat.label}</span></li>)}
    </ul>
  );
}

/** Channel chips, the first few and a count of the rest. */
function Channels({ names }: { names: string[] }) {
  const shown = names.length > shownChannels ? names.slice(0, shownChannels - 1) : names;
  return (
    <ul className="flow-channels">
      {shown.map((name) => <li key={name}><span className="flow-channel-mark"><ChannelMark name={name} size={11} /></span>{name}</li>)}
      {names.length > shown.length && <li><span className="flow-channel-mark" data-more="" />+{names.length - shown.length} more</li>}
    </ul>
  );
}

/** Every campaign of the plan: it has six at most, and the card grows with them. */
function CampaignRows({ campaigns }: { campaigns: CampaignPreview[] }) {
  return (
    <Section label="Campaigns">
      <p className="flow-card-lead">{campaignCount(campaigns.length)} from your playbook. You’ll pick which to draft next.</p>
      <ol className="flow-campaigns">
        {campaigns.map((campaign) => (
          <li key={campaign.id}>
            <span className="flow-campaign-top">
              <strong>{campaign.name}</strong>
              {campaign.team.length > 0 && (
                <CrewStack size={20} roles={campaign.team.slice(0, 3).map(({ role, lead }) => lead ? "Team lead" : role)}
                  label={`${campaign.team.length} ${campaign.team.length === 1 ? "agent" : "agents"}`} />
              )}
            </span>
            {campaign.tools.length > 0 && (
              <span className="flow-channels">
                {campaign.tools.slice(0, 3).map((tool) => <span key={tool}><span className="flow-channel-mark"><ChannelMark name={tool} size={11} /></span>{tool}</span>)}
              </span>
            )}
          </li>
        ))}
      </ol>
    </Section>
  );
}

function PostTile({ post }: { post: PostPreview }) {
  const [broken, setBroken] = useState(false);
  // A post without a picture, such as one on X, shows its words instead.
  const pictured = Boolean(post.media) && !broken;
  const body = (
    <>
      <span className="flow-post-media">
        {pictured
          // Same-origin images from the agent's research folder; next/image would add nothing here.
          // eslint-disable-next-line @next/next/no-img-element
          ? <img src={post.media!} alt="" loading="lazy" onError={() => setBroken(true)} />
          : post.title ? <span className="flow-post-words">{post.title}</span> : <ImageIcon size={18} aria-hidden="true" />}
        {post.winner && <span className="flow-post-top">Top post</span>}
      </span>
      <span className="flow-post-title" title={post.title}>{!pictured ? platformName(post.platform) : post.title || "Untitled post"}</span>
      <span className="flow-post-metrics">
        {post.likes !== null && <span><Heart size={10} aria-hidden="true" />{post.likes}<span className="sr-only"> likes</span></span>}
        {post.comments !== null && <span><MessageCircle size={10} aria-hidden="true" />{post.comments}<span className="sr-only"> comments</span></span>}
      </span>
    </>
  );
  return (
    <li className="flow-post" data-winner={post.winner || undefined}>
      {post.url ? <a href={post.url} target="_blank" rel="noreferrer">{body}</a> : <div>{body}</div>}
    </li>
  );
}

/** What scrolls in a dialog, with how far it is read as a line along the dialog's top edge, in the step's colour. */
function DialogScroll({ className, tone, children }: { className: string; tone?: HarborTone; children: ReactNode }) {
  const [read, setRead] = useState(0);
  return (
    <>
      <span className="flow-read" data-tint={tone} aria-hidden="true" style={{ "--read": read } as CSSProperties} />
      <div className={className} onScroll={({ currentTarget: { scrollTop, scrollHeight, clientHeight } }) =>
        setRead(Math.min(1, Math.max(0, scrollTop / Math.max(1, scrollHeight - clientHeight))))}>{children}</div>
    </>
  );
}

/** A step's whole report, loaded when it opens. */
function ReportText({ step }: { step: FindingStep }) {
  const [report, setReport] = useState<{ markdown?: string; error?: string } | null>(null);
  useEffect(() => {
    let current = true;
    fetch(`/api/onboarding/report/${step}`, { cache: "no-store" })
      .then(async (response) => {
        const body = await response.json() as { markdown?: string; error?: string };
        return response.ok && body.markdown ? { markdown: body.markdown } : { error: body.error ?? "This report couldn’t be opened." };
      })
      .catch(() => ({ error: "This report couldn’t be opened. Try again in a moment." }))
      .then((result) => { if (current) setReport(result); });
    return () => { current = false; };
  }, [step]);
  return (
    <DialogScroll className="flow-report" tone={looks[step].tone}>
      {report === null ? <p className="flow-card-quiet"><span className="ds-ring" style={{ "--ring-size": "13px" } as CSSProperties} aria-hidden="true" /> Opening…</p>
        : report.error ? <p className="flow-card-quiet">{report.error}</p>
          : <MarkdownContent text={report.markdown!} />}
    </DialogScroll>
  );
}

/** The finished reports in one dialog, a step at a time. */
function FullReport({ step, reports, onStep, onClose }: {
  step: FindingStep; reports: FindingStep[]; onStep: (step: FindingStep) => void; onClose: () => void;
}) {
  const at = reports.indexOf(step);
  const [previous, next] = [reports[at - 1], at < 0 ? undefined : reports[at + 1]];
  // Kept focusable at either end, so the keyboard doesn't lose its place on the last report.
  const turn = (to: FindingStep | undefined, children: ReactNode) => (
    <Cushion size="control" aria-disabled={!to} onClick={() => { if (to) onStep(to); }}>{children}</Cushion>
  );
  return (
    <HarborDialog title={reportTitle[step]} onClose={onClose} width="wide">
      <ReportText key={step} step={step} />
      {reports.length > 1 && (
        <div className="ds-dialog-foot">
          <span role="status" className="flow-report-at">{at + 1} of {reports.length}</span>
          {turn(previous, <><ArrowLeft size={15} strokeWidth={2} aria-hidden="true" />Previous</>)}
          {turn(next, <>Next<ArrowRight size={15} strokeWidth={2} aria-hidden="true" /></>)}
        </div>
      )}
    </HarborDialog>
  );
}

/**
 * Every milestone and action, newest first, once the research is done: a quiet link beside the stream's heading that
 * opens them in a dialog, so the stream keeps the design's place above the boat.
 */
function ActivityLog({ items, showTimes }: { items: FeedItem[]; showTimes: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="flow-log-open" onClick={() => setOpen(true)}>See everything OMA did</button>
      {open && (
        <HarborDialog title="Everything OMA did" onClose={() => setOpen(false)}>
          <DialogScroll className="flow-log-scroll">
            <ol className="flow-log">
              {[...items].reverse().map((item) => (
                <li key={item.id}>
                  <time dateTime={new Date(item.at).toISOString()}>{showTimes ? clock.format(item.at) : ""}</time>
                  <span>{item.text}</span>
                </li>
              ))}
            </ol>
          </DialogScroll>
        </HarborDialog>
      )}
    </>
  );
}

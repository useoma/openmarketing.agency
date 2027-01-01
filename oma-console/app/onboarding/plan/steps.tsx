/**
 * OMA's messages in the setup chat: the campaigns to pick from, how the picked one works, who works on it, and that it
 * runs, with the row under them that leads back and on. The instructions and the tools have files of their own.
 */

"use client";

import { Check, ChevronLeft, Crown, Info, Plus } from "lucide-react";
import Link from "next/link";
import { useId, useSyncExternalStore, type CSSProperties } from "react";

import { agents as mascots, Cushion, HarborWord, type AgentName } from "@/components/design-system";
import { PlanWindow, type PlanDrawing } from "@/components/campaigns/plan/plan-graph";
import { ToolLogo } from "@/components/campaigns/tool-logo";
import { useCampaignFeed } from "@/components/campaigns/use-campaign-feed";
import { agentLabel } from "@/lib/campaigns/campaign-agents";
import { flowAgents } from "@/lib/campaigns/campaign-plan";
import { campaignTone } from "@/lib/campaigns/campaign-tone";
import { campaignBasics } from "@/lib/onboarding/campaign-basics";
import { guideSteps, type GuidedCampaign, type GuideStep, type Idea } from "@/lib/onboarding/first-campaign";
import { runningTurns } from "@/lib/onboarding/running-turns";
import type { CampaignProgressSnapshot } from "@/lib/server/campaigns/campaign-progress";
import { approvalPath, approvalsPath } from "@/lib/shared/console-links";

import { campaignWord } from "../campaign-look";

type NumberedStep = (typeof guideSteps)[number];
const stepNames: Record<NumberedStep, string> = { plan: "Plan", agents: "Agents", instructions: "Instructions", connect: "Connect" };

/** Where the person is in the four steps. */
export function Stepper({ step }: { step: NumberedStep }) {
  const at = guideSteps.indexOf(step);
  return (
    <ol className="fc-steps" aria-label={`Step ${at + 1} of ${guideSteps.length}: ${stepNames[step]}`}>
      {guideSteps.map((name, index) => (
        <li key={name} data-state={index < at ? "done" : index === at ? "now" : undefined} aria-current={index === at ? "step" : undefined}>
          <span aria-hidden="true">{index < at ? <Check size={10} strokeWidth={3.2} /> : index + 1}</span>{stepNames[name]}
        </li>
      ))}
    </ol>
  );
}

/**
 * A button of the row under a step. `busy` turns a ring in it; both keep it from being pressed. A `quiet` one is grey, as
 * it leaves a step that isn't done yet, and can still be pressed.
 */
export type StepMove = { label: string; busy?: boolean; disabled?: boolean; quiet?: boolean; press?: () => void };

/** The row under a step: the way back, or a campaign of the owner's own to ask for, then where they are and the way on. */
export function StepFoot({ step, asked, back, custom, next }: {
  /** None while the owner picks a campaign, and once it runs. */
  step?: GuideStep;
  /** The campaign had questions, so the plan leads back to them. */
  asked?: boolean;
  back?: Omit<StepMove, "label">;
  custom?: Omit<StepMove, "label">;
  next?: StepMove;
}) {
  const at = guideSteps.findIndex((name) => name === step);
  const before = at > 0 ? guideSteps[at - 1] : at === 0 && asked ? "questions" : undefined;
  return (
    <div className="fc-foot">
      {before && back && (
        <button type="button" className="fc-foot-link" disabled={back.disabled} onClick={back.press}>
          <ChevronLeft size={16} strokeWidth={2.1} aria-hidden="true" />Back to {before}
        </button>
      )}
      {custom && (
        <button type="button" className="fc-foot-link" disabled={custom.disabled} onClick={custom.press}>
          <Plus size={16} strokeWidth={1.9} aria-hidden="true" />Custom campaign
        </button>
      )}
      {at >= 0 && <span className="fc-foot-count">Step {at + 1} of {guideSteps.length}</span>}
      {next && (
        <Cushion type="button" tone={next.quiet ? "white" : "navy"} size="sm" disabled={next.disabled || next.busy} aria-busy={next.busy || undefined} onClick={next.press}>
          {next.busy && <span className="ds-ring" style={{ "--ring-size": "14px" } as CSSProperties} aria-hidden="true" />}<span>{next.label}</span>
        </Cushion>
      )}
    </div>
  );
}

/** Something OMA is busy with, or that went wrong, inside a message. */
export function Working({ children }: { children: React.ReactNode }) {
  return <p className="fc-working" role="status"><span className="flow-spinner" aria-hidden="true" /><span>{children}</span></p>;
}

function Notice({ children }: { children: React.ReactNode }) {
  return <p className="fc-notice"><Info size={14} strokeWidth={2.2} aria-hidden="true" />{children}</p>;
}

const never = () => () => {};
/** When the first drafts come: a campaign started late in the evening has them by the next day. */
function useDraftsBy() {
  return useSyncExternalStore(never, () => new Date().getHours() < 18, () => true) ? "today" : "by tomorrow";
}

/** The plan's campaigns: OMA suggests the first one to pick, and the ones not picked stay for later. */
export function PickStep({ ideas, pick, chosen, done, later, revising, onChoose }: {
  ideas: Idea[];
  /** OMA's own pick. */
  pick?: Idea;
  chosen?: string;
  /** One was picked in this chat already, so this message only shows which. */
  done: boolean;
  /** Another campaign was picked before this one, so the owner knows what they came for and OMA suggests none. */
  later: boolean;
  revising: boolean;
  onChoose: (id: string) => void;
}) {
  const name = useId();
  const draftsBy = useDraftsBy();
  const notice = ideas.find(({ id }) => id === chosen)?.notice;
  if (!pick) {
    return revising ? <Working>I’m changing your plan now. Your campaigns show up here in a few minutes.</Working>
      : <p>Tell me what campaign you want, and I’ll add it to your plan.</p>;
  }
  return (
    <>
      <p>Which one do you want {later ? "next?" : `first? My pick is ${pick.name}.`} You’ll see the first drafts {draftsBy}.</p>
      <fieldset className="fc-ideas" disabled={done || revising}>
        <legend className="sr-only">Your campaigns</legend>
        {ideas.map((idea) => <IdeaCard key={idea.id} idea={idea} name={name} mine={!later && idea.id === pick.id}
          chosen={idea.id === chosen} onChoose={() => onChoose(idea.id)} />)}
      </fieldset>
      {notice && !done && <Notice>{notice}</Notice>}
      {revising && !done && <Working>I’m changing your plan now. It takes a few minutes, and these campaigns update by themselves.</Working>}
    </>
  );
}

/** How many of its apps a card names; the rest are counted. */
const appsNamed = 3;

/** A campaign to pick: what it does and the apps it works with, so nobody has to know its play to choose. */
function IdeaCard({ idea, name, mine, chosen, onChoose }: {
  idea: Idea; name: string; mine: boolean; chosen: boolean; onChoose: () => void;
}) {
  const word = campaignWord(idea.name, idea.description);
  const tone = campaignTone(idea);
  const { does, apps } = campaignBasics(idea);
  return (
    <label className="fc-idea" data-tint={tone}>
      <input type="radio" name={name} checked={chosen} onChange={onChoose} />
      <span className="fc-idea-band">
        <HarborWord word={word} tone={tone} />
        {mine && <span className="fc-idea-mine">My pick</span>}
        <span className="fc-idea-tick" aria-hidden="true"><Check size={11} strokeWidth={3.2} /></span>
      </span>
      <span className="fc-idea-body">
        <strong>{idea.name}</strong>
        {does && <span className="fc-idea-does">{does}</span>}
        {apps.length > 0 && (
          <span className="fc-idea-apps">
            <span className="sr-only">Works with</span>
            {apps.slice(0, appsNamed).map((each) => <span key={each.id}><ToolLogo row={each} letterClass="fc-idea-letter" />{each.name}</span>)}
            {apps.length > appsNamed && <span>+{apps.length - appsNamed} more</span>}
          </span>
        )}
      </span>
    </label>
  );
}

const sentence = (text: string) => /[.!?…]$/.test(text) ? text : `${text}.`;

export function PlanStep({ campaign, drawing }: { campaign: GuidedCampaign; drawing?: PlanDrawing }) {
  const { plan, setup, approves } = campaign;
  const writing = setup === "planning" || setup === "installing";
  return (
    <>
      <Stepper step="plan" />
      <p>This is how the campaign works. {sentence(plan?.flow.goal ?? campaign.description)}{approves && " Nothing goes out until you approve it."}</p>
      {drawing && <PlanWindow name={campaign.name} plan={drawing} />}
      {campaign.notice && <Notice>{campaign.notice}</Notice>}
      {writing && !plan?.own && (
        <Working>
          {plan ? "This is the short version. I’m writing the full plan for your brand now, and you’ll see it before anything starts."
            : "I’m writing the plan now, and you’ll see it before anything starts. You can go on meanwhile."}
        </Working>
      )}
    </>
  );
}

/** What an agent does when the short plan gives it no step of its own. */
function usualWork(id: string, orchestrator: string) {
  return id === orchestrator ? "Owns the plan and hands out the work." : "Helps when the plan needs it.";
}

/** The mascot an agent has all over the Console, by its id or by the role name the plan uses. */
const mascotOf = (agent: string, agents: ReturnType<typeof flowAgents>) => agents[agent.split("__").at(-1)!]?.mascot ?? "stone";

function Mascot({ name, style }: { name: AgentName; style?: CSSProperties }) {
  // eslint-disable-next-line @next/next/no-img-element -- the agent's mascot from public/
  return <img src={mascots[name].src ?? undefined} alt="" style={style} />;
}

/** The campaign's agents, the lead marked, and the owner after them unless what the agents make goes out on its own (Yolo). */
export function TeamStep({ campaign }: { campaign: GuidedCampaign }) {
  const { team, agentIds, orchestrator, approves } = campaign;
  const faces = flowAgents(agentIds, orchestrator);
  const count = team.length;
  return (
    <>
      <Stepper step="agents" />
      <p>{count === 1 ? "This agent does the work." : `These ${count} agents do the work. Each one has one job and uses the apps from your plan.`}</p>
      <ol className="fc-team">
        {team.map(({ id, role, does }, index) => (
          <li key={id} style={{ "--turn": index } as CSSProperties}>
            {count > 1 && id === orchestrator && <span className="fc-team-lead" title="Leads the team"><Crown size={16} strokeWidth={2.2} aria-hidden="true" /></span>}
            <Mascot name={mascotOf(id, faces)} />
            <strong>{role}</strong>
            <span>{does || usualWork(id, orchestrator)}</span>
          </li>
        ))}
        {approves && (
          <li data-you="" style={{ "--turn": count } as CSSProperties}>
            <span className="fc-team-you" aria-hidden="true">You</span>
            <strong>Your approval</strong>
            <span>Nothing goes out until you approve it.</span>
          </li>
        )}
      </ol>
    </>
  );
}

/** The campaign started: its team on its colour, who is on it now and who is next, and when the owner is needed. */
export function RunningStep({ campaign }: { campaign: GuidedCampaign }) {
  const feed = useCampaignFeed<CampaignProgressSnapshot>(`/api/campaigns/${encodeURIComponent(campaign.id)}/progress`, 0);
  const publications = feed?.data?.publications;
  // A look that failed keeps what the one before it saw; without any, nobody can tell who is at work.
  return <RunningCard campaign={campaign} board={feed?.data?.board ?? (feed?.error ? { state: "unavailable" } : undefined)}
    waiting={publications?.state === "ready" ? publications.waiting : undefined} />;
}

export function RunningCard({ campaign, board, waiting = [] }: {
  campaign: GuidedCampaign;
  /** The campaign's tasks as last read; none until the first look. */
  board?: CampaignProgressSnapshot["board"];
  /** The IDs of its drafts that wait for the owner's OK. */
  waiting?: string[];
}) {
  const { id, name, plan, team, agentIds, orchestrator, approves, control } = campaign;
  const draftsBy = useDraftsBy();
  // In Control mode its work is paused, and the owner goes through what it made in their own time.
  const drafts = approves && !control ? waiting.length : 0;
  const ready = drafts === 1 ? "1 draft is ready" : `${drafts} drafts are ready`;
  const word = campaignWord(name, campaign.description);
  const tone = campaignTone(campaign);
  const agents = flowAgents(agentIds, orchestrator);
  const short = (agent: string) => agent.split("__").at(-1)!;
  const same = (a: string, b: string) => short(a) === short(b) || (agents[short(a)] !== undefined && agents[short(a)] === agents[short(b)]);
  const turns = runningTurns(plan?.flow, team.map(({ id }) => id), board, same);
  const busy = (id: string) => turns.some(({ agent, state }) => state === "Now" && same(agent, id));
  return (
    <section className="fc-running">
      <div className="fc-running-band" data-tint={tone} style={{ "--letters": word.length, "--team": team.length } as CSSProperties}>
        <HarborWord word={word} tone={tone} />
        <span className="fc-running-team">
          {team.map(({ id }, index) => (
            <span key={id} data-busy={busy(id) || undefined} style={{ "--turn": index } as CSSProperties}><Mascot name={mascotOf(id, agents)} /></span>
          ))}
        </span>
      </div>
      <div className="fc-running-head">
        <strong>{name} is <span>running<i aria-hidden="true"><Check size={12} strokeWidth={3.2} /></i></span></strong>
        <p>{drafts ? `${ready} for you.` : approves ? `The first drafts come to Approvals ${draftsBy}.` : "Your team is on it now."}</p>
      </div>
      {(turns.length > 0 || drafts > 0) && (
        <ol className="fc-running-turns">
          {turns.map(({ agent, text, state }) => (
            <li key={agent} data-state={state.toLowerCase()}>
              <span className="fc-running-face"><Mascot name={mascotOf(agent, agents)} /></span>
              <b>{agents[short(agent)]?.label ?? agentLabel(agent, orchestrator)}</b>
              <small>{state}</small>
              <span>{text}</span>
            </li>
          ))}
          {drafts > 0 ? (
            <li data-you="">
              <span className="fc-running-face">You</span>
              <b>{ready}</b>
              <Cushion asChild size="xs" tone="white">
                <Link href={drafts === 1 ? approvalPath(id, waiting[0]) : approvalsPath(id)}>Review</Link>
              </Cushion>
              <span>Nothing goes out until you approve {drafts === 1 ? "it" : "them"}.</span>
            </li>
          ) : approves && (
            <li data-you="">
              <span className="fc-running-face">You</span>
              <b>Approve the drafts</b>
              <small>{draftsBy === "today" ? "Today" : "By tomorrow"}</small>
              <span>Nothing goes out until you do.</span>
            </li>
          )}
        </ol>
      )}
    </section>
  );
}

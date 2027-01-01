/**
 * The steps that take the owner from the finished plan to a running campaign, in one chat: pick a campaign, answer what its
 * play asks, look at its plan and its team, add instructions, connect its tools, start it. oma-agent knows how far the campaign is. The Console keeps,
 * for each person, only the chat and which steps they were shown (`lib/server/onboarding/first-campaign.ts`).
 */

import { z } from "zod";

import type { HarborTone } from "@/components/design-system";
import { agentLabel } from "@/lib/campaigns/campaign-agents";
import type { CampaignApp } from "./campaign-basics";
import type { CampaignSetup } from "./onboarding-progress";
import type { SetupAnswers, SetupQuestion } from "./setup-questions";
import { readSavedPlanFlow, type PlanFlow } from "@/lib/campaigns/plan-flow";

/** The numbered steps. The questions come before them, and only for a campaign whose play asks some. */
export const guideSteps = ["plan", "agents", "instructions", "connect"] as const;
export type GuideStep = "questions" | (typeof guideSteps)[number];

const guide = z.object({
  /** The chat the steps are shown in. */
  chat: z.uuid(),
  /** The campaign being set up; none while the person still picks one. */
  campaign: z.string().regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/).max(64).optional(),
  /** How many messages the person had sent when the questions were shown; none for a campaign that asks nothing. */
  asked: z.number().int().min(0).max(9999).optional(),
  /** How many messages the person had sent when each step was shown, and then when they started the campaign: that is where it stands in the chat. */
  shown: z.array(z.number().int().min(0).max(9999)).max(guideSteps.length + 1),
});
export type Guide = z.infer<typeof guide>;

/** A saved guide, or undefined when there is none to go on with. */
export function readGuide(value: string | undefined): Guide | undefined {
  if (!value) return undefined;
  try {
    const saved = guide.safeParse(JSON.parse(value));
    if (!saved.success) return undefined;
    const { campaign, asked, shown } = saved.data;
    return Boolean(campaign) === (shown.length > 0 || asked !== undefined) ? saved.data : undefined;
  } catch {
    return undefined;
  }
}

export function currentStep({ asked, shown }: Guide): GuideStep | undefined {
  if (!shown.length) return asked === undefined ? undefined : "questions";
  return guideSteps[Math.min(shown.length, guideSteps.length) - 1];
}

/** Where a campaign's steps begin once it was picked: with its questions, or with its plan when it asks nothing. */
export function openingSteps({ questions }: { questions?: SetupQuestion[] }, sent: number): Pick<Guide, "asked" | "shown"> {
  return questions?.length ? { asked: sent, shown: [] } : { shown: [sent] };
}

/**
 * The guide once the person finished `step`, having sent `sent` messages. Finishing a step twice changes nothing, and
 * finishing the last one is starting the campaign: one that was stopped and started again starts where they are now.
 */
export function afterStep(current: Guide, step: GuideStep, sent: number): Guide {
  if (currentStep(current) !== step) return current;
  const shown = current.shown.slice(0, guideSteps.length);
  return { ...current, shown: [...shown, Math.max(sent, shown.at(-1) ?? current.asked ?? 0)] };
}

/**
 * The guide once the person went back from `step`: the one before it is shown again, below what they said meanwhile.
 * Only the questions come before the plan, as picking its campaign has set it up already.
 */
export function beforeStep(current: Guide, step: GuideStep, sent: number): Guide {
  if (step === "questions" || currentStep(current) !== step) return current;
  const at = guideSteps.indexOf(step);
  if (at === 0) return current.asked === undefined ? current : { ...current, asked: Math.max(sent, current.asked), shown: [] };
  return { ...current, shown: [...current.shown.slice(0, at - 1), Math.max(sent, current.shown[at - 1])] };
}

/** Where each step stands in the chat: right before the message the person sent next, or after the last one. */
export function placeSteps<Step extends { after: number }>(steps: Step[], messages: { id: string; role: string }[]) {
  const sent = messages.filter(({ role }) => role === "user").map(({ id }) => id);
  return {
    sent: sent.length,
    before: (id: string) => steps.filter(({ after }) => sent[after] === id),
    /** Shown before a message that is on its way. */
    now: steps.filter(({ after }) => after === sent.length),
    /** Shown while a message was on its way, so below the reply to it. */
    last: steps.filter(({ after }) => after > sent.length),
  };
}

/** What the steps need to know of a campaign record. */
type Saved = {
  id: string; name: string; description: string; tone?: HarborTone; orchestrator: string; agentIds: string[]; flow?: unknown; playFlow?: unknown;
  requiredIntegrations?: { id: string; name: string; slug: string | null }[]; notice?: string; configuration?: { mode?: string };
  installationState?: string; lifecycleState?: string; questions?: SetupQuestion[]; answers?: SetupAnswers;
};

/** A campaign of the plan: one to pick, or one that was. `tools`: what its own plan names, once that is written. */
export type Idea = { id: string; name: string; description: string; tone?: HarborTone; notice?: string; tools?: CampaignApp[]; picked: boolean };

export type TeamMember = { id: string; role: string; does: string };

/** A campaign on its way from picked to running. */
export type GuidedCampaign = {
  id: string; name: string; description: string; tone?: HarborTone;
  /** What its owner should know before it starts, from its play. */
  notice?: string;
  setup: CampaignSetup["state"];
  /** Its plan as a short flow. Until the campaign's own is written (`own`), its play's stands in. */
  plan?: { flow: PlanFlow; own: boolean };
  team: TeamMember[];
  agentIds: string[]; orchestrator: string;
  tools: { id: string; name: string; slug: string | null }[];
  /** Nothing it makes goes out before the owner approves it, as every campaign starts out. */
  approves: boolean;
  /** In Control mode: nothing goes out without the owner either, and its scheduled work is paused. */
  control?: true;
  running: boolean;
  /** What its play asks before the plan, with the owner's answers once they went through them. */
  questions?: SetupQuestion[]; answers?: SetupAnswers;
};

/** The plan's campaigns in its order: the first one nobody picked yet is what OMA suggests. */
export function planIdeas(
  campaigns: Pick<Saved, "id" | "name" | "description" | "tone" | "notice" | "installationState" | "requiredIntegrations">[], campaignIds: string[],
  setup: CampaignSetup[],
): Idea[] {
  return campaignIds.flatMap((id) => {
    const campaign = campaigns.find((item) => item.id === id);
    if (!campaign) return [];
    const { name, description, tone, notice, installationState, requiredIntegrations = [] } = campaign;
    const tools = requiredIntegrations.map((tool) => ({ id: tool.id, name: tool.name, composio: tool.slug }));
    const picked = installationState === "installed" || setup.some(({ campaignId }) => campaignId === id);
    return [{ id, name, description, ...(tone ? { tone } : {}), ...(notice ? { notice } : {}), ...(tools.length ? { tools } : {}), picked }];
  });
}

/** Each agent with its first job in the plan, in the order they come in; one the plan leaves out comes last. */
function team({ agentIds, orchestrator }: Saved, flow: PlanFlow | undefined): TeamMember[] {
  const members = agentIds.filter((id) => !id.endsWith("__analyst"));
  const firstJob = (id: string) => flow?.steps.findIndex(({ agent }) => id === agent || id.endsWith("__" + agent)) ?? -1;
  return members.map((id) => ({ id, at: firstJob(id) }))
    .sort((a, b) => (a.at < 0 ? Infinity : a.at) - (b.at < 0 ? Infinity : b.at) || members.indexOf(a.id) - members.indexOf(b.id))
    .map(({ id, at }) => ({ id, role: agentLabel(id, orchestrator), does: flow?.steps[at]?.text ?? "" }));
}

export function guidedCampaign(saved: Saved, setup: CampaignSetup["state"]): GuidedCampaign {
  const own = saved.flow === undefined || saved.flow === null ? undefined : readSavedPlanFlow(saved.flow);
  const play = own?.ok || saved.playFlow === undefined ? undefined : readSavedPlanFlow(saved.playFlow);
  const plan = own?.ok ? { flow: own.flow, own: true } : play?.ok ? { flow: play.flow, own: false } : undefined;
  const installed = saved.installationState === "installed";
  return {
    id: saved.id, name: saved.name, description: saved.description, ...(saved.tone ? { tone: saved.tone } : {}),
    ...(saved.notice ? { notice: saved.notice } : {}), setup, plan,
    team: team(saved, plan?.flow), agentIds: saved.agentIds, orchestrator: saved.orchestrator,
    tools: (saved.requiredIntegrations ?? []).map(({ id, name, slug }) => ({ id, name, slug })),
    approves: saved.configuration?.mode !== "yolo", ...(saved.configuration?.mode === "control" ? { control: true as const } : {}),
    running: installed && (saved.lifecycleState ?? "resumed") === "resumed",
    ...(saved.questions?.length ? { questions: saved.questions, ...(saved.answers ? { answers: saved.answers } : {}) } : {}),
  };
}

const seen: Record<GuideStep, string> = {
  questions: "a few questions about what I use",
  plan: "its plan", agents: "its team", instructions: "the step for my instructions", connect: "the tools it needs",
};

/**
 * The words sent ahead of the person's own, so OMA knows what they are looking at. The chat leaves them out of the
 * message it shows (`lib/chat/chat-about.ts`), so the first words and the last line stay as they are.
 */
export function guidePrefix(step?: GuideStep, campaign?: Pick<GuidedCampaign, "id" | "setup">) {
  const now = !step || !campaign
    ? "I am choosing which campaign of the onboarding plan to start first. To change an idea or add one, revise the plan with "
      + "`board.py revise` of the `oma-onboarding` skill. Don’t set up or start a campaign from this chat: I pick it on the screen."
    : `I am setting up campaign \`${campaign.id}\` step by step and I see ${seen[step]} now. ${campaign.setup === "installed"
      ? "It is installed and not started. Change it the way the `oma-campaigns` skill says and leave it stopped"
      : "Its own plan is still being written. Pass on what I ask for with `board.py steer` of the `oma-onboarding` skill, so "
        + "the plan follows it, and don’t start it"}: I start it on the screen myself.`;
  return `[First campaign setup. ${now}\nWhat I say:]`;
}

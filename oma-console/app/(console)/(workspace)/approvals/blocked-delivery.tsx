/**
 * A delivery the publisher couldn't finish, and the owner's three answers: try the same approved copy again now, try
 * it again at a time they pick (in their own time zone), or drop it so the campaign can fill its place. Approvals and
 * the calendar both show it.
 */

"use client";

import { useId, useState, useSyncExternalStore, useTransition, type ReactNode } from "react";
import { CalendarClock, RotateCcw, SkipForward } from "lucide-react";

import { updateCampaignPublicationAction } from "@/app/actions/workspace";
import { confirmAction, DateField } from "@/components/design-system";
import type { DirectoryMail } from "@/lib/publications/directory-mail";
import { dropQuestion } from "./queue";

const subscribe = () => () => {};
const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

export type BlockedFacts = { error: string; nextStep: string | null; digest: string;
  /** The directory's mail OMA didn't open, when that is what stopped it. */
  mail?: DirectoryMail };

/** The form fields a retry or a drop sends: the exact revision and the error it answers, so a stale click is refused. */
export function blockedFields(revision: number, blocked: BlockedFacts, operation: "retry" | "drop", scheduledAt?: string) {
  return { operation, revision: String(revision), result_digest: blocked.digest, ...(scheduledAt && { scheduled_at: scheduledAt }) };
}

export function BlockedDelivery({ campaignId, id, revision, blocked, quiet, onDone, children }: {
  campaignId: string; id: string; revision: number; blocked: BlockedFacts; onDone: (message: string) => void;
  /** Something else on the page is the main action, such as a form that answers what stopped it. */
  quiet?: boolean;
  /** The delivery's other actions, such as Undo approval, in the same row. */
  children?: ReactNode;
}) {
  const zone = useSyncExternalStore(subscribe, browserZone, () => null);
  const field = useId();
  const [picking, setPicking] = useState(false);
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  const [busy, start] = useTransition();

  function send(operation: "retry" | "drop", scheduledAt?: string) {
    const form = new FormData();
    for (const [key, entry] of Object.entries(blockedFields(revision, blocked, operation, scheduledAt))) form.set(key, entry);
    setError("");
    start(async () => {
      const outcome = await updateCampaignPublicationAction(campaignId, id, {}, form)
        .catch(() => ({ error: "Couldn’t reach OMA. Try again.", message: undefined }));
      if (outcome.error) return setError(outcome.error);
      onDone(outcome.message ?? "Done.");
    });
  }

  return <div className="ap-blocked">
    <div className="ap-acts">
      <button type="button" className={quiet ? "cb wh q-cush" : "cb pri q-cush"} disabled={busy} onClick={() => send("retry")}>
        <RotateCcw size={16} strokeWidth={2.6} aria-hidden="true" />{busy ? "Working…" : "Try again now"}</button>
      <button type="button" className="cb wh q-cush" disabled={busy || !zone} aria-expanded={picking} onClick={() => setPicking(!picking)}>
        <CalendarClock size={16} aria-hidden="true" />Try again at…</button>
      {children}
      <button type="button" className="cb wh q-cush" disabled={busy} onClick={async () => {
        if (await confirmAction(dropQuestion)) send("drop");
      }}><SkipForward size={15} aria-hidden="true" />Drop it</button>
    </div>
    {picking && <form className="ap-time" onSubmit={(event) => {
      event.preventDefault();
      const date = new Date(value);
      if (!Number.isFinite(date.getTime()) || date.getTime() <= Date.now()) return setError("Choose a future date and time.");
      send("retry", date.toISOString());
    }}>
      <label htmlFor={field}>Try again at (your time{zone ? `, ${zone}` : ""})</label>
      <DateField className="ds-input" id={field} value={value} required disabled={busy} onChange={setValue} />
      <button type="submit" className="cb wh sm q-cush" disabled={busy || !value}>Save time</button>
    </form>}
    {error && <p role="alert" className="ds-problem">{error}</p>}
  </div>;
}

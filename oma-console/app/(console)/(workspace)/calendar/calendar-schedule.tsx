/**
 * Moves a publication's release time from the calendar, in the reviewer's browser time zone: the popover's date and
 * time field. Its form has an id, so the popover's "Save changes" button submits it from the actions row.
 */

"use client";

import { useActionState, useId, useState } from "react";
import { updateCampaignPublicationAction } from "@/app/actions/workspace";
import { DateField } from "@/components/design-system";
import { OmaIcon } from "@/components/shared/oma-icons";
import type { CalendarPublication } from "@/lib/server/publications/agent-publications";
import { answerFailures } from "@/lib/shared/action-failure";

/** A `datetime-local` value for an instant, in the browser's time zone. */
export function localInput(instant: Date) {
  const local = new Date(instant.getTime() - instant.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

/** The popover's date field: the time written the design's way ("Mar 7, Mon · 1:00 PM") over the field itself, unseen. */
export function WhenField({ value, onChange, format, label, disabled }: {
  value: string; onChange: (value: string) => void; format: (at: Date) => string; label: string; disabled?: boolean;
}) {
  const inputId = useId();
  const shown = value && Number.isFinite(new Date(value).getTime()) ? format(new Date(value)) : "Pick a date and time";
  return <label className="cal-field" data-editable="" htmlFor={inputId}>
    <OmaIcon name="calendar16" />
    <span aria-hidden="true">{shown}</span>
    <span className="sr-only">{label}</span>
    <DateField id={inputId} value={value} required disabled={disabled} onChange={onChange} />
  </label>;
}

export function CalendarSchedule({ publication, zone, formId, format, onChange }: {
  publication: CalendarPublication; zone: string; formId: string; format: (at: Date) => string;
  /** Whether the field now differs from the saved time. */
  onChange?: (changed: boolean) => void;
}) {
  const { campaignId, id, revision, status, scheduledAt, scheduleVersion, planned } = publication;
  const saved = scheduledAt ? localInput(new Date(scheduledAt)) : "";
  const [localTime, setLocalTime] = useState(saved);
  const [inputError, setInputError] = useState("");
  const [result, action, pending] = useActionState(answerFailures(updateCampaignPublicationAction.bind(null, campaignId, id)), {});
  return <form id={formId} className="cal-schedule" action={(form) => {
    const date = new Date(localTime);
    if (!Number.isFinite(date.getTime()) || date.getTime() <= Date.now()) {
      setInputError("Choose a future date and time.");
      return;
    }
    setInputError("");
    form.set("scheduled_at", date.toISOString());
    action(form);
  }}>
    <input type="hidden" name="operation" value="schedule" />
    <input type="hidden" name="revision" value={revision} />
    <input type="hidden" name="schedule_version" value={scheduleVersion} />
    <input type="hidden" name="status" value={planned ? "planned" : status} />
    <WhenField value={localTime} format={format} disabled={pending}
      label={`${scheduledAt ? "Move release time" : "Set release time"} (${zone})`}
      onChange={(value) => { setLocalTime(value); onChange?.(value !== saved); }} />
    {(inputError || result.error) && <p role="alert" className="ds-problem">{inputError || result.error}</p>}
    {pending && <p role="status" className="cal-pop-note">Saving…</p>}
    {result.message && <p role="status" className="cal-pop-note">{result.message}</p>}
  </form>;
}

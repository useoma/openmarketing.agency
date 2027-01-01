/**
 * The console's field for a day and a time, or for a time alone, in place of the browser's own pop-up: typed in the field
 * as ever, or picked from the calendar and the times that its button opens. Like `Select`, it takes its look from the
 * class its page gives the other fields, and what it opens stands over the page, where no card or dialog cuts it off.
 */

"use client";

import { CalendarDays, ChevronLeft, ChevronRight, Clock } from "lucide-react";
import { useEffectEvent, useId, useLayoutEffect, useRef, useState, type ComponentProps, type KeyboardEvent as KeyPress, type RefObject } from "react";

import { longDay, miniMonth, monthName } from "@/lib/shared/months";

import { dayFrom, picked, two } from "./date-values";

const HALF_HOURS = Array.from({ length: 48 }, (_, index) => `${two(Math.floor(index / 2))}:${index % 2 ? "30" : "00"}`);

type DateFieldProps = Omit<ComponentProps<"input">, "type" | "value" | "defaultValue" | "onChange"> & {
  /** As the browser's `datetime-local` has it, `2027-03-07T13:00`, or `13:00` for a time alone. */
  value: string;
  onChange: (value: string) => void;
  /** Asks for a time of day without a day. */
  timeOnly?: boolean;
};

export function DateField({ value, onChange, timeOnly = false, className, disabled, ...input }: DateFieldProps) {
  const field = useRef<HTMLSpanElement>(null), button = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const id = useId(), Sign = timeOnly ? Clock : CalendarDays;

  function press(event: KeyPress) {
    // The keys that open the browser's own.
    if (event.key !== "F4" && event.key !== " " && !(event.altKey && event.key === "ArrowDown")) return;
    event.preventDefault();
    setOpen(true);
  }

  return (
    <span ref={field} className="ds-date">
      <input {...input} type={timeOnly ? "time" : "datetime-local"} className={className} value={value} disabled={disabled} onKeyDown={press}
        onChange={(event) => onChange(event.target.value)} />
      <button ref={button} type="button" className="ds-date-open" aria-label={timeOnly ? "Pick a time" : "Pick a day and a time"}
        aria-haspopup="dialog" aria-expanded={open} popoverTarget={open ? id : undefined} disabled={disabled}
        onClick={(event) => { event.preventDefault(); setOpen(!open); }}>
        <Sign size={16} strokeWidth={2} aria-hidden="true" />
      </button>
      {open && <DatePanel id={id} field={field} value={value} timeOnly={timeOnly} onChange={onChange}
        onClose={(back) => { setOpen(false); if (back) button.current?.focus({ preventScroll: true }); }} />}
    </span>
  );
}

const GAP = 6, EDGE = 8;

/** Mounted while it is open, so the time it says it is now is the browser's. */
function DatePanel({ id, field, value, timeOnly, onChange, onClose }: {
  id: string;
  field: RefObject<HTMLSpanElement | null>;
  value: string;
  timeOnly: boolean;
  onChange: (value: string) => void;
  onClose: (focusBack?: boolean) => void;
}) {
  const box = useRef<HTMLSpanElement>(null), days = useRef<HTMLSpanElement>(null), times = useRef<HTMLSpanElement>(null);
  const [now] = useState(() => new Date());
  const today = picked("", {}, now).slice(0, 10);
  const day = timeOnly ? "" : value.slice(0, 10), time = (timeOnly ? value : value.slice(11)).slice(0, 5);
  /** The day the keyboard is on, which also says what month is shown. */
  const [at, setAt] = useState(day || today);
  const month = at.slice(0, 7);
  const clock = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", timeZone: "UTC" });

  const turn = (by: number) => setAt(dayFrom(at, by < 0 ? "PageUp" : "PageDown")!);
  const pick = (half: { day?: string; time?: string }) => onChange(timeOnly ? half.time! : picked(value, half, new Date()));

  function place() {
    if (!box.current || !field.current) return;
    const { clientWidth, clientHeight } = document.documentElement;
    const { left, right, top, bottom } = field.current.getBoundingClientRect();
    if (bottom < 0 || top > clientHeight) return onClose();
    const { offsetWidth: wide, offsetHeight: tall } = box.current;
    const up = bottom + GAP + tall > clientHeight - EDGE && top - GAP - tall >= EDGE;
    Object.assign(box.current.style, {
      left: `${Math.max(left + wide <= clientWidth - EDGE ? left : right - wide, EDGE)}px`,
      top: `${up ? top - GAP - tall : Math.max(Math.min(bottom + GAP, clientHeight - EDGE - tall), EDGE)}px`,
    });
  }

  const show = useEffectEvent(() => {
    if (box.current?.matches(":popover-open")) return;
    box.current?.showPopover();
    place();
    // The chosen time in the middle of the list, or the morning.
    const view = times.current, row = view?.querySelector<HTMLElement>("[aria-pressed=true]")
      ?? view?.children[HALF_HOURS.findLastIndex((entry) => entry <= (time || "09:00"))] as HTMLElement | undefined;
    if (view && row) view.scrollTop = row.offsetTop - (view.clientHeight - row.offsetHeight) / 2;
    (timeOnly ? row : days.current?.querySelector<HTMLElement>("[tabindex='0']"))?.focus({ preventScroll: true });
  });

  const press = useEffectEvent((event: KeyboardEvent) => {
    const inside = event.target instanceof Node && box.current?.contains(event.target);
    if (event.key === "Escape" && !event.isComposing) {
      // Only this closes, not the dialog or the card around it.
      event.preventDefault();
      event.stopImmediatePropagation();
      return onClose(true);
    }
    if (!inside) return;
    event.stopImmediatePropagation();
    const target = event.target as HTMLElement, to = days.current?.contains(target) ? dayFrom(at, event.key) : undefined;
    if (to) {
      event.preventDefault();
      setAt(to);
      requestAnimationFrame(() => days.current?.querySelector<HTMLElement>("[tabindex='0']")?.focus({ preventScroll: true }));
    } else if (times.current?.contains(target) && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      const next = event.key === "ArrowDown" ? target.nextElementSibling : target.previousElementSibling;
      if (next instanceof HTMLElement) next.focus();
    } else if (event.key === "Enter" && target.matches("input")) {
      // The form doesn't go out with it.
      event.preventDefault();
      onClose(true);
    }
  });

  const away = useEffectEvent((event: PointerEvent) => {
    const { target } = event;
    // The browser closes this. Nothing else, such as the dialog around it, takes that press for its own.
    if (!(target instanceof Node && (box.current?.contains(target) || field.current?.contains(target)))) event.stopImmediatePropagation();
  });
  const follow = useEffectEvent((target: EventTarget | null) => {
    if (!(target instanceof Node && box.current?.contains(target))) place();
  });

  useLayoutEffect(() => {
    show();
    const pressed = (event: KeyboardEvent) => press(event);
    const left = (event: PointerEvent) => away(event);
    const moved = (event: Event) => follow(event.target);
    window.addEventListener("keydown", pressed, true);
    window.addEventListener("pointerdown", left, true);
    window.addEventListener("scroll", moved, true);
    window.addEventListener("resize", moved);
    return () => {
      window.removeEventListener("keydown", pressed, true);
      window.removeEventListener("pointerdown", left, true);
      window.removeEventListener("scroll", moved, true);
      window.removeEventListener("resize", moved);
    };
  }, []);

  return (
    // Spans, so it may stand in a paragraph or a label, whose own press it keeps to itself.
    <span ref={box} id={id} popover="auto" role="dialog" aria-label={timeOnly ? "Pick a time" : "Pick a day and a time"} className="ds-date-panel"
      onClick={(event) => { event.stopPropagation(); if (!(event.target as Element).closest("button, input")) event.preventDefault(); }}
      onToggle={({ newState }) => { if (newState === "closed") onClose(); }}>
      {!timeOnly && <span className="ds-date-month">
        <span className="ds-date-head">
          <button type="button" aria-label="Previous month" onClick={() => turn(-1)}><ChevronLeft size={16} strokeWidth={2} aria-hidden="true" /></button>
          <strong aria-live="polite">{monthName(`${month}-01`)} {month.slice(0, 4)}</strong>
          <button type="button" aria-label="Next month" onClick={() => turn(1)}><ChevronRight size={16} strokeWidth={2} aria-hidden="true" /></button>
        </span>
        <span className="ds-date-names" aria-hidden="true">{["M", "T", "W", "T", "F", "S", "S"].map((name, index) => <span key={index}>{name}</span>)}</span>
        <span ref={days} className="ds-date-days">
          {miniMonth(month).flat().map((entry) => (
            <button key={entry} type="button" aria-label={`${longDay(entry)} ${entry.slice(0, 4)}`} aria-pressed={entry === day}
              aria-current={entry === today ? "date" : undefined} tabIndex={entry === at ? 0 : -1} data-outside={!entry.startsWith(month) || undefined}
              onClick={() => { setAt(entry); pick({ day: entry }); }}>{Number(entry.slice(8))}</button>
          ))}
        </span>
      </span>}
      <span className="ds-date-clock">
        <input type={"time"} className="ds-input" aria-label="Time" value={time}
          onChange={(event) => { if (event.target.value) pick({ time: event.target.value }); }} />
        <span ref={times} className="ds-date-times">
          {HALF_HOURS.map((entry) => (
            <button key={entry} type="button" aria-pressed={entry === time} tabIndex={entry === (HALF_HOURS.includes(time) ? time : "09:00") ? 0 : -1}
              onClick={() => { pick({ time: entry }); onClose(true); }}>{clock.format(Date.parse(`2027-01-01T${entry}Z`))}</button>
          ))}
        </span>
      </span>
    </span>
  );
}

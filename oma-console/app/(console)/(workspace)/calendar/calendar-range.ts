/** The days a calendar shows, a week's seven or a whole month's, and the range to read for them, independent of any time zone. */

import { DAY, isoDay, miniMonth, mondayOf, monthDay } from "@/lib/shared/months";

export { dayName, longDay, miniMonth, monthName, shiftMonth } from "@/lib/shared/months";

const monthPattern = /^(\d{4})-(0[1-9]|1[0-2])$/;

/** Seven days from a picked one, or a whole month (`?view=month`). */
export type CalendarMode = "week" | "month";
export const modeParam = (view: string | undefined): CalendarMode => view === "month" ? "month" : "week";

/** `YYYY-MM` from the query, or the month of `now` in UTC. */
export function monthParam(value: string | undefined, now: Date) {
  if (value && monthPattern.test(value)) return value;
  return now.toISOString().slice(0, 7);
}

const dayPattern = /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/;

/** What to read for a run of days: one extra day either side, so every time zone's view of them is covered. */
const rangeOf = (first: string, last: string) => ({
  start: new Date(Date.parse(`${first}T00:00:00Z`) - DAY).toISOString(),
  end: new Date(Date.parse(`${last}T00:00:00Z`) + 2 * DAY).toISOString(),
});

/**
 * The first of the seven days a calendar shows: `?week=` itself, so picking the 15th shows the 15th to the 21st, else
 * the 1st of `?month=`, else the Monday of `today`'s week (the reader's own day when the browser said it, else UTC's).
 */
export function weekParam(week: string | undefined, month: string | undefined, today: string) {
  // A day the calendar doesn't have, such as Feb 31, would roll over into March: it falls back to today's week.
  if (week && dayPattern.test(week) && isoDay(Date.parse(`${week}T00:00:00Z`)) === week) return week;
  if (month && monthPattern.test(month)) return `${month}-01`;
  return mondayOf(today);
}

/** The seven days before or after, by their first day. */
export const shiftWeek = (week: string, by: number) => isoDay(Date.parse(`${week}T00:00:00Z`) + by * 7 * DAY);

/** The seven days from a first day, and the range to read for them. */
export function weekGrid(week: string) {
  const start = Date.parse(`${week}T00:00:00Z`);
  const days = Array.from({ length: 7 }, (_, offset) => isoDay(start + offset * DAY));
  return { days, ...rangeOf(days[0], days[6]) };
}

/** The month board's weeks, and the range to read for them. */
export function monthGrid(month: string) {
  const weeks = miniMonth(month);
  return { weeks, ...rangeOf(weeks[0][0], weeks.at(-1)![6]) };
}

/** Every date it is somewhere on Earth at one moment. Until the browser says which one the reader is on, it is one of these. */
export const datesNow = (now: Date) => [...new Set([-12, 0, 14].map((hours) => isoDay(now.getTime() + hours * DAY / 24)))];

/**
 * The month a run of days is shown under: today's when today is one of the days, else the one the middle day is in.
 * `todays` holds every date it may be for the reader. While those don't agree on a month, such as on New Year's Eve, there
 * is no answer yet, so nothing shows one month and then turns to another.
 */
export function monthOfDays(days: string[], todays: string[]) {
  const middle = days[Math.floor(days.length / 2)];
  const months = new Set(todays.map((today) => (days.includes(today) ? today : middle).slice(0, 7)));
  return months.size === 1 ? [...months][0] : null;
}

/** The week to show when the month view turns into the week view: today's when the month holds today, else its first days. */
export const weekOfMonth = (month: string, today: string) =>
  today.startsWith(month) ? weekParam(undefined, undefined, today) : `${month}-01`;

/** The address of seven days, by the first of them, and of a month. */
export const weekHref = (day: string) => "/calendar?" + new URLSearchParams({ week: day });
export const monthHref = (month: string) => "/calendar?" + new URLSearchParams({ view: "month", month });

/** A run of days by its ends: "Jan 4 – 10", "Dec 28 – Jan 3". */
export function runName(days: string[]) {
  const last = days.at(-1)!;
  return `${monthDay(days[0])} – ${last.startsWith(days[0].slice(0, 7)) ? Number(last.slice(8)) : monthDay(last)}`;
}

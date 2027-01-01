/** What `DateField` makes of a press or a key. */

import { shiftDay, shiftMonth } from "@/lib/shared/months";

export const two = (number: number) => String(number).padStart(2, "0");

/** What the field holds after a day or a time was picked. The other half stays, or begins as the next full hour of today. */
export function picked(value: string, { day, time }: { day?: string; time?: string }, now: Date): string {
  const today = `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
  const next = now.getHours() === 23 ? "09:00" : `${two(now.getHours() + 1)}:00`;
  return `${day ?? (value.slice(0, 10) || today)}T${time ?? (value.slice(11) || next)}`;
}

/** The day an arrow key goes to from another, or undefined for any other key. */
export function dayFrom(day: string, key: string): string | undefined {
  const by: Record<string, number | undefined> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
  if (by[key]) return shiftDay(day, by[key]);
  if (key !== "PageUp" && key !== "PageDown") return;
  const month = shiftMonth(day.slice(0, 7), key === "PageUp" ? -1 : 1);
  // The 31st goes to the last day of a shorter month.
  const last = Number(shiftDay(`${shiftMonth(month, 1)}-01`, -1).slice(8));
  return `${month}-${two(Math.min(Number(day.slice(8)), last))}`;
}

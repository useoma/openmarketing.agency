/** Days as `YYYY-MM-DD` and months as `YYYY-MM`, independent of any time zone. */

export const DAY = 86_400_000;

export const isoDay = (time: number) => new Date(time).toISOString().slice(0, 10);
/** The day `by` days after one, or before it. */
export const shiftDay = (day: string, by: number) => isoDay(Date.parse(`${day}T00:00:00Z`) + by * DAY);

/** The month before or after, as `YYYY-MM`. */
export function shiftMonth(month: string, by: number) {
  const [year, index] = month.split("-").map(Number);
  return new Date(Date.UTC(year, index - 1 + by, 1)).toISOString().slice(0, 7);
}

/** The Monday on or before a day. */
export function mondayOf(day: string) {
  const time = Date.parse(`${day}T00:00:00Z`);
  return isoDay(time - ((new Date(time).getUTCDay() + 6) % 7) * DAY);
}

/** A month's Monday-first weeks: whole weeks, from the one holding the 1st to the one holding its last day. */
export function miniMonth(month: string) {
  const first = mondayOf(`${month}-01`);
  const [year, index] = month.split("-").map(Number);
  const last = Date.UTC(year, index, 0);
  const weeks: string[][] = [];
  for (let start = Date.parse(`${first}T00:00:00Z`); start <= last; start += 7 * DAY) {
    weeks.push(Array.from({ length: 7 }, (_, offset) => isoDay(start + offset * DAY)));
  }
  return weeks;
}

const written = (options: Intl.DateTimeFormatOptions) => {
  const format = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", ...options });
  return (day: string) => format.format(Date.parse(`${day}T12:00:00Z`));
};
/** "Mon", "March" and "Mar 7" for a day. */
export const dayName = written({ weekday: "short" });
export const monthName = written({ month: "long" });
export const monthDay = written({ month: "short", day: "numeric" });
/** "Mon 7 March" */
export const longDay = (day: string) => `${dayName(day)} ${Number(day.slice(8))} ${monthName(day)}`;

// Calendar layout math, kept free of React so `npm test` can check it.
// Days are "YYYY-MM-DD" strings in the board's local time; weeks run Sunday..Saturday.

const pad = (n) => String(n).padStart(2, "0");
export const isoDate = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const noon = (iso) => new Date(`${iso}T12:00`); // noon dodges daylight-saving edges

export function addDays(iso, n) {
  const d = noon(iso);
  d.setDate(d.getDate() + n);
  return isoDate(d);
}

export function addMonths(iso, n) {
  const d = noon(iso);
  d.setDate(1);
  d.setMonth(d.getMonth() + n);
  return isoDate(d);
}

export const weekStart = (iso) => addDays(iso, -noon(iso).getDay());
export const weekDays = (iso) => Array.from({ length: 7 }, (_, i) => addDays(weekStart(iso), i));

// 6 rows x 7 days covering the month of `iso`, starting the Sunday on or before the 1st.
export function monthGrid(iso) {
  const first = weekStart(`${iso.slice(0, 7)}-01`);
  return Array.from({ length: 42 }, (_, i) => addDays(first, i));
}

// The span of days a view shows: [first, last) for /api/events.
export function viewRange(view, iso) {
  if (view === "day") return [iso, addDays(iso, 1)];
  if (view === "week") return [weekStart(iso), addDays(weekStart(iso), 7)];
  const grid = monthGrid(iso);
  return [grid[0], addDays(grid[41], 1)];
}

// Minutes since local midnight of `day`, clamped to the day (0..1440).
function minutesInto(day, isoTime) {
  const ms = new Date(isoTime) - new Date(`${day}T00:00`);
  return Math.min(1440, Math.max(0, ms / 60000));
}

// Does this event touch `day`? All-day ends are exclusive dates; a timed event ending at midnight doesn't spill over.
export function onDay(e, day) {
  if (e.all_day) return e.start <= day && (day < e.end || e.start === e.end);
  const start = new Date(e.start);
  const end = new Date(e.end);
  const dayStart = new Date(`${day}T00:00`);
  const dayEnd = new Date(`${addDays(day, 1)}T00:00`);
  return start < dayEnd && (end > dayStart || (+end === +start && start >= dayStart));
}

// Week view: one day's timed events in start order, each with `units` = its height in hour-blocks.
// Clipped to the day; anything under an hour still gets one block, and long ones stop at MAX_UNITS.
const MAX_UNITS = 3;
export function dayStack(events, day) {
  return events
    .filter((e) => !e.all_day && onDay(e, day))
    .map((e) => {
      const top = minutesInto(day, e.start);
      const hours = (minutesInto(day, e.end) - top) / 60;
      return { ...e, top, units: Math.min(MAX_UNITS, Math.max(1, hours)) };
    })
    .sort((a, b) => a.top - b.top);
}

// Week rows: one row per clock hour that has an event starting in it, on any day of the week, earliest first.
// Each row holds, per day, the events starting in that hour, so 8 AM on Sunday sits above 2:30 PM on Wednesday.
export function weekRows(events, days) {
  const stacks = days.map((d) => dayStack(events, d));
  const hours = [...new Set(stacks.flat().map((e) => Math.floor(e.top / 60)))].sort((a, b) => a - b);
  return hours.map((hour) => ({ hour, cells: stacks.map((st) => st.filter((e) => Math.floor(e.top / 60) === hour)) }));
}

// What the countdown card says (step 6.4), for a target like "2026-12-25T00:00" (local).
// A day or more away: whole calendar days ("Dec 5 -> Dec 25" = 20). Under a day: hours and minutes, rounded up.
export function timeLeft(target, now = new Date()) {
  const ms = new Date(target) - now;
  if (ms <= 0) return { arrived: true };
  if (ms >= 864e5) return { days: Math.round((noon(target.slice(0, 10)) - noon(isoDate(now))) / 864e5) };
  const m = Math.ceil(ms / 6e4);
  return { hours: Math.floor(m / 60), minutes: m % 60 };
}

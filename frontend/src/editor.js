// The event editor's form state <-> what /api/events gives and takes. Pure, so it's unit-tested.
// Times are minutes from midnight of `day`; an end past midnight (> 1440) lands on a later day.
import { addDays, isoDate } from "./layout.js";

export const STEP = 15; // minutes per tap
const DAY = 24 * 60;
const pad = (n) => String(n).padStart(2, "0");
const minutes = (d) => d.getHours() * 60 + d.getMinutes();

// Form for a new event on `day`: the next whole hour if it's today, else 9 AM; one hour long.
export function blank(day, now = new Date()) {
  const start = day === isoDate(now) ? Math.min(23 * 60, (now.getHours() + 1) * 60) : 9 * 60;
  return { title: "", allDay: false, day, start, end: start + 60, days: 1 };
}

// Form for an existing event (as /api/events lists it).
export function fromEvent(e) {
  if (e.all_day) {
    const days = Math.round((new Date(`${e.end}T12:00`) - new Date(`${e.start}T12:00`)) / 864e5);
    return { title: e.title, allDay: true, day: e.start, start: 9 * 60, end: 10 * 60, days: Math.max(1, days) };
  }
  const s = new Date(e.start);
  const day = isoDate(s);
  const end = Math.round((new Date(e.end) - new Date(`${day}T00:00`)) / 6e4);
  return { title: e.title, allDay: false, day, start: minutes(s), end: Math.max(minutes(s) + STEP, end), days: 1 };
}

const at = (day, m) => `${addDays(day, Math.floor(m / DAY))}T${pad(Math.floor((m % DAY) / 60))}:${pad(m % 60)}`;

// {start, end, all_day} for the API: local wall times, or dates with an exclusive end.
export function toFields(f) {
  if (f.allDay) return { start: f.day, end: addDays(f.day, f.days), all_day: true };
  return { start: at(f.day, f.start), end: at(f.day, f.end), all_day: false };
}

// Moving the start keeps the length; the end can't go before start + one step. Start stays within the day.
export function moveStart(f, by) {
  const start = Math.min(DAY - STEP, Math.max(0, f.start + by));
  return { ...f, start, end: f.end + (start - f.start) };
}
export const moveEnd = (f, by) => ({ ...f, end: Math.max(f.start + STEP, f.end + by) });

export function clock(m) {
  const h = Math.floor((m % DAY) / 60);
  const text = `${h % 12 || 12}:${pad(m % 60)} ${h < 12 ? "AM" : "PM"}`;
  const later = Math.floor(m / DAY);
  return later ? `${text} +${later}d` : text;
}

// Typed on the number pad: "7" = 7:00, "630" = 6:30, "1015" = 10:15; with AM/PM. Minutes from midnight,
// or null while it isn't a real time yet (hour 1–12, minutes under 60).
export function padTime(digits, pm) {
  if (!digits) return null;
  const [h, m] = digits.length <= 2 ? [Number(digits), 0] : [Number(digits.slice(0, -2)), Number(digits.slice(-2))];
  if (h < 1 || h > 12 || m > 59) return null;
  return ((h % 12) + (pm ? 12 : 0)) * 60 + m;
}

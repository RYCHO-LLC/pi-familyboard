import { test } from "node:test";
import assert from "node:assert/strict";
import { blank, clock, fromEvent, moveEnd, moveStart, toFields } from "./editor.js";

test("new event: next hour today, 9 AM other days", () => {
  const now = new Date(2026, 11, 5, 14, 20);
  assert.deepEqual(toFields(blank("2026-12-05", now)), { start: "2026-12-05T15:00", end: "2026-12-05T16:00", all_day: false });
  assert.equal(blank("2026-12-06", now).start, 9 * 60);
});

test("round trip of a timed and an all-day event", () => {
  const timed = { title: "Dinner", all_day: false, start: new Date(2026, 11, 5, 18, 30).toISOString(), end: new Date(2026, 11, 5, 20, 0).toISOString() };
  assert.deepEqual(toFields(fromEvent(timed)), { start: "2026-12-05T18:30", end: "2026-12-05T20:00", all_day: false });
  const trip = { title: "Trip", all_day: true, start: "2026-12-05", end: "2026-12-08" };
  assert.equal(fromEvent(trip).days, 3);
  assert.deepEqual(toFields(fromEvent(trip)), { start: "2026-12-05", end: "2026-12-08", all_day: true });
});

test("times: start drags the end along, end past midnight goes to the next day", () => {
  let f = { allDay: false, day: "2026-12-31", start: 22 * 60, end: 23 * 60, days: 1 };
  f = moveStart(f, 60);
  assert.deepEqual([f.start, f.end], [23 * 60, 24 * 60]);
  assert.deepEqual(toFields(moveEnd(f, 30)), { start: "2026-12-31T23:00", end: "2027-01-01T00:30", all_day: false });
  assert.equal(moveEnd(f, -120).end, 23 * 60 + 15); // never before start + 15 min
  assert.equal(clock(24 * 60 + 30), "12:30 AM +1d");
  assert.equal(clock(13 * 60 + 5), "1:05 PM");
});

test("number pad times", async () => {
  const { padTime } = await import("./editor.js");
  assert.equal(padTime("7", false), 7 * 60);
  assert.equal(padTime("630", true), 18 * 60 + 30);
  assert.equal(padTime("1015", false), 10 * 60 + 15);
  assert.equal(padTime("12", false), 0); // 12 AM = midnight
  assert.equal(padTime("1230", true), 12 * 60 + 30); // 12:30 PM = half past noon
  for (const bad of ["", "0", "13", "675", "1260"]) assert.equal(padTime(bad, false), null);
});

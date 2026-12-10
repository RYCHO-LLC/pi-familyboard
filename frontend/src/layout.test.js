import { test } from "node:test";
import assert from "node:assert/strict";
import { addMonths, dayStack, weekRows, monthGrid, onDay, viewRange, weekDays } from "./layout.js";

process.env.TZ = "America/New_York"; // same as the Pi

const timed = (title, start, end) => ({ title, start: `2026-12-16T${start}:00-05:00`, end: `2026-12-16T${end}:00-05:00`, all_day: false });

test("weeks run Sunday to Saturday", () => {
  assert.deepEqual(weekDays("2026-12-16"), [
    "2026-12-13", "2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-19",
  ]);
});

test("month grid: 42 days from the Sunday on or before the 1st", () => {
  const grid = monthGrid("2026-12-16"); // Dec 1 2026 is a Tuesday
  assert.equal(grid.length, 42);
  assert.equal(grid[0], "2026-11-29");
  assert.equal(grid[2], "2026-12-01");
  assert.equal(grid[41], "2027-01-09");
  assert.deepEqual(viewRange("month", "2026-12-16"), ["2026-11-29", "2027-01-10"]);
});

test("month steps land on the 1st, even from the 31st", () => {
  assert.equal(addMonths("2026-01-31", 1), "2026-02-01");
  assert.equal(addMonths("2026-12-16", 1), "2027-01-01");
  assert.equal(addMonths("2026-03-16", -1), "2026-02-01");
});

test("which days an event touches", () => {
  const trip = { start: "2026-12-15", end: "2026-12-17", all_day: true };
  assert.deepEqual(["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"].map((d) => onDay(trip, d)), [false, true, true, false]);
  const late = { start: "2026-12-16T23:00:00-05:00", end: "2026-12-17T00:00:00-05:00", all_day: false };
  assert.equal(onDay(late, "2026-12-16"), true);
  assert.equal(onDay(late, "2026-12-17"), false); // ends exactly at midnight
  const utc = { start: "2026-12-17T03:00:00Z", end: "2026-12-17T04:00:00Z", all_day: false }; // 10 PM on the 16th locally
  assert.equal(onDay(utc, "2026-12-16"), true);
});

test("week stack: start order, 1 hour = 1 block, under an hour still 1, long ones capped at 3", () => {
  const got = dayStack([
    timed("Lunch", "12:00", "13:30"),
    timed("Call", "08:00", "08:05"),
    timed("Offsite", "09:00", "17:00"),
    { title: "Overnight", start: "2026-12-15T22:00:00-05:00", end: "2026-12-16T02:00:00-05:00", all_day: false }, // clipped: 2 h today
    { title: "All day", start: "2026-12-16", end: "2026-12-17", all_day: true }, // shown above the stack, not in it
  ], "2026-12-16");
  assert.deepEqual(got.map((e) => [e.title, e.units]), [["Overnight", 2], ["Call", 1], ["Offsite", 3], ["Lunch", 1.5]]);
});

test("week rows line up by hour across days; empty hours get no row", () => {
  const at = (title, day, start, end) => ({ title, start: `2026-12-${day}T${start}:00-05:00`, end: `2026-12-${day}T${end}:00-05:00`, all_day: false });
  const days = weekDays("2026-12-16"); // Sun 13 .. Sat 19
  const rows = weekRows([
    at("Wed late", "16", "14:30", "15:30"),
    at("Sun early", "13", "08:00", "09:00"),
    at("Sun also", "13", "08:30", "09:00"),
    at("Fri", "18", "14:00", "16:00"),
  ], days);
  assert.deepEqual(rows.map((r) => [r.hour, r.cells.map((c) => c.map((e) => e.title))]), [
    [8, [["Sun early", "Sun also"], [], [], [], [], [], []]],
    [14, [[], [], [], ["Wed late"], [], ["Fri"], []]],
  ]);
});

test("countdown: calendar days, then hours and minutes, then arrived", async () => {
  const { timeLeft } = await import("./layout.js");
  const now = new Date("2026-12-05T22:00");
  assert.deepEqual(timeLeft("2026-12-25T00:00", now), { days: 20 });
  assert.deepEqual(timeLeft("2026-12-07T08:00", now), { days: 2 }); // 34 h away, but two days on the calendar
  assert.deepEqual(timeLeft("2026-12-06T20:30", now), { hours: 22, minutes: 30 });
  assert.deepEqual(timeLeft("2026-12-05T22:00:30", now), { hours: 0, minutes: 1 });
  assert.deepEqual(timeLeft("2026-12-05T22:00", now), { arrived: true });
});

import { test } from "node:test";
import assert from "node:assert/strict";
import { weekRows } from "./week.js";

const day = (date, low_c, high_c) => ({ date, code: 3, precip: 0, low_c, high_c });
const DAYS = [
  day("2026-12-04", 4, 14), // Friday
  day("2026-12-05", 0, 10),
  day("2026-12-06", 10, 20),
  day("2026-12-07", 5, 5),
  day("2026-12-08", 2, 8),
  day("2026-12-09", 6, 12),
  day("2026-12-10", -5, 30), // 7th day: not shown, must not stretch the scale
];

test("six rows labeled Today then weekday names", () => {
  assert.deepEqual(weekRows(DAYS, 9).map((r) => r.label), ["Today", "Sat", "Sun", "Mon", "Tue", "Wed"]);
});

test("every bar shares one scale: week low 0 to week high 20", () => {
  const rows = weekRows(DAYS, 9);
  assert.deepEqual(rows.map((r) => [r.left, r.width]), [
    [0.2, 0.5], [0, 0.5], [0.5, 0.5], [0.25, 0], [0.1, 0.3], [0.3, 0.3],
  ]);
});

test("dot marks the current temperature on Today only", () => {
  const rows = weekRows(DAYS, 9);
  assert.equal(rows[0].dot, 0.45);
  assert.ok(rows.slice(1).every((r) => r.dot === null));
});

test("a current temperature outside the week widens the scale so the dot stays on the bar", () => {
  const rows = weekRows(DAYS, 25); // scale becomes 0..25
  assert.equal(rows[0].dot, 1);
  assert.equal(rows[2].left, 0.4);
});

test("no data means no rows", () => {
  assert.deepEqual(weekRows([], 9), []);
});

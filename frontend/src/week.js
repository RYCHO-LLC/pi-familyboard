// Weekly page math, kept free of React so `npm test` can check it.
// Positions are fractions 0..1 of the bar track; °C or °F gives the same fractions.

export const DAYS_SHOWN = 6; // today + 5

const clamp = (x) => Math.min(1, Math.max(0, x));

// days: [{date: "2026-12-04", code, precip, low_c, high_c}] from /api/weather; nowC: current temperature.
export function weekRows(days, nowC) {
  const shown = days.slice(0, DAYS_SHOWN);
  if (shown.length === 0) return [];
  // One scale for every row, like Apple Weather, so the bars line up. Today's temp may sit outside it.
  const min = Math.min(...shown.map((d) => d.low_c), nowC);
  const max = Math.max(...shown.map((d) => d.high_c), nowC);
  const span = max - min || 1;
  return shown.map((d, i) => ({
    ...d,
    label: i === 0 ? "Today" : new Date(`${d.date}T12:00`).toLocaleDateString("en-US", { weekday: "short" }),
    left: (d.low_c - min) / span,
    width: (d.high_c - d.low_c) / span,
    dot: i === 0 ? clamp((nowC - min) / span) : null,
  }));
}

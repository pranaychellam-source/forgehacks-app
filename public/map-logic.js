// The county map's decisions, kept apart from the page so they can be tested (tests/map-logic.test.mjs).

// Longest wait is darkest. `below` is the first number of hours that belongs to the next band.
export const BANDS = [
  { below: 6, label: "Under 6 hours", color: "#cce3fd" },
  { below: 12, label: "6 to 12 hours", color: "#84b9f3" },
  { below: 24, label: "12 to 24 hours", color: "#338ced" },
  { below: 48, label: "1 to 2 days", color: "#1b64be" },
  { below: Infinity, label: "2 days or more", color: "#0e3d7e" },
];
export const NO_DATA = { label: "No prediction", color: "#dddddd" };

export function bandFor(hours) {
  if (typeof hours !== "number" || !(hours >= 0)) return NO_DATA;
  return BANDS.find((b) => hours < b.below);
}

// Show the fake-numbers banner unless the file clearly says the numbers are real.
export const isSample = (data) => data?.is_sample !== false;

export function hoursText(hours) {
  const n = Math.round(hours * 10) / 10;
  return `${n.toLocaleString("en-US")} ${n === 1 ? "hour" : "hours"}`;
}

export function joinCounties(shapes, predictions) {
  const byFips = new Map(predictions.counties.map((p) => [p.fips, p]));
  return shapes.counties.map((c) => {
    const p = byFips.get(c.fips) || null;
    return { ...c, prediction: p, band: bandFor(p?.hours_typical) };
  });
}

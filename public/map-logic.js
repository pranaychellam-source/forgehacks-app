// The county map's decisions, kept apart from the page so they can be tested (tests/map-logic.test.mjs).

export const NO_DATA = { label: "No prediction", color: "#dddddd" };

// View 1. The same rule as LONG_OUTAGE_HOURS in src/runway.py: a high number over this many hours
// brings the "could last many days" warning.
export const WARNING_HOURS = 24;
export const WARNED = { label: "Warned: could last many days (high number over 24 hours)", color: "#c2410c" };
export const NOT_WARNED = { label: "No such warning (high number 24 hours or less)", color: "#5598e7" };

// View 2. Longest is darkest. `below` is the first number of hours that belongs to the next band.
const DAY = 24, WEEK = 7 * DAY;
export const ACTUAL_BANDS = [
  { below: DAY, label: "Under 1 day", color: "#84b9f3" },
  { below: 3 * DAY, label: "1 to 3 days", color: "#4f97e8" },
  { below: WEEK, label: "3 days to 1 week", color: "#2a74d0" },
  { below: 2 * WEEK, label: "1 to 2 weeks", color: "#1b55a3" },
  { below: Infinity, label: "2 weeks or more", color: "#0c3168" },
];

const isHours = (n) => typeof n === "number" && n >= 0;

export function warningBand(prediction) {
  const high = prediction?.hours_high;
  if (!isHours(high)) return NO_DATA;
  return high > WARNING_HOURS ? WARNED : NOT_WARNED;
}

export function actualBand(prediction) {
  const hours = prediction?.hours_actual;
  return isHours(hours) ? ACTUAL_BANDS.find((b) => hours < b.below) : NO_DATA;
}

// How the warning did, counted from the same rows the map colors.
export function warningSummary(rows) {
  const warned = (r) => warningBand(r) === WARNED;
  const long = rows.filter((r) => r.hours_actual > WEEK);
  return `Of the ${long.length} counties where power was out for over a week, ${long.filter(warned).length} got our ` +
    `\u201ccould last many days\u201d warning. Overall, ${rows.filter(warned).length} of ${rows.length} counties got it.`;
}

// Show the fake-numbers banner unless the file clearly says the numbers are real.
export const isSample = (data) => data?.is_sample !== false;

// When the numbers replay a past storm: its dates. Otherwise null.
export const pastStorm = (data) => (!isSample(data) && data.past_storm) || null;

// What the banner on both pages says, or null when the numbers are a live forecast.
export function banner(data) {
  if (isSample(data)) return { title: "FAKE NUMBERS.", note: data?.note || "These are placeholders for testing, not predictions." };
  if (pastStorm(data)) return { title: "PAST STORM, NOT A LIVE FORECAST.", note: data.note };
  return null;
}

// When the forecast was fetched, in the reader's own time zone.
export function fetchedText(iso, locale = "en-US", timeZone = undefined) {
  return new Date(iso).toLocaleString(locale, { month: "short", day: "numeric", year: "numeric",
    hour: "numeric", minute: "2-digit", timeZoneName: "short", timeZone });
}

export const noPredictionLabel = (data) => (pastStorm(data) ? "No major outage in this storm" : NO_DATA.label);

// How long the power was really out, with days when it is long.
export function actualText(hours) {
  return hoursText(hours) + (hours >= 48 ? ` (${hoursText(hours / 24).replace(/ hours?$/, "")} days)` : "");
}

// What a storm check-in would have said a day into the past storm, next to what happened.
export const dayInText = (d) => `One day in, with ${d.county_out.toLocaleString("en-US")} customers out in the county, our model would have ` +
  `said ${hoursText(d.hours_low).replace(/ hours?$/, "")} to ${actualText(d.hours_high)} more. It was really ${actualText(d.hours_actual)} more.`;

export function hoursText(hours) {
  const n = Math.round(hours * 10) / 10;
  return `${n.toLocaleString("en-US")} ${n === 1 ? "hour" : "hours"}`;
}

export function joinCounties(shapes, predictions) {
  const byFips = new Map(predictions.counties.map((p) => [p.fips, p]));
  return shapes.counties.map((c) => ({ ...c, prediction: byFips.get(c.fips) || null }));
}

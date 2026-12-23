import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ACTUAL_BANDS, NOT_WARNED, NO_DATA, WARNED, actualBand, actualText, banner, dayInText, fetchedText, hoursText, isSample, joinCounties, noPredictionLabel, pastStorm, warningBand, warningSummary } from "../public/map-logic.js";

test("each boundary falls in the longer band", () => {
  const cases = [[0, 0], [23.9, 0], [24, 1], [72, 2], [167.9, 2], [168, 3], [335.9, 3], [336, 4], [830, 4]];
  for (const [hours, i] of cases) assert.equal(actualBand({ hours_actual: hours }), ACTUAL_BANDS[i], `${hours} hours`);
});

test("only a high number over 24 hours is a many-days warning", () => {
  assert.equal(warningBand({ hours_high: 24 }), NOT_WARNED);
  assert.equal(warningBand({ hours_high: 24.1 }), WARNED);
});

test("missing or broken hours are never colored as a short outage", () => {
  for (const bad of [undefined, null, NaN, -1, "5"]) {
    assert.equal(actualBand({ hours_actual: bad }), NO_DATA);
    assert.equal(warningBand({ hours_high: bad }), NO_DATA);
  }
  assert.equal(actualBand(null), NO_DATA);
  assert.equal(warningBand(null), NO_DATA);
});

test("the summary counts long outages, how many were warned, and warnings overall", () => {
  const rows = [[30, 169], [20, 400], [30, 168], [10, 5]].map(([hours_high, hours_actual]) => ({ hours_high, hours_actual }));
  assert.equal(warningSummary(rows), "Of the 2 counties where power was out for over a week, 1 got our " +
    "“could last many days” warning. Overall, 2 of 4 counties got it.");
});

test("the published file gives the counts in docs/results.md", () => {
  const file = JSON.parse(readFileSync(new URL("../public/data/county_predictions.json", import.meta.url), "utf8"));
  const line = warningSummary(file.counties);
  assert.match(line, /Of the 12 counties .* 12 got our/);
  assert.match(line, /50 of 57 counties got it/);
});

test("the fake banner only goes away when the file says the numbers are real", () => {
  assert.equal(isSample({ is_sample: false }), false);
  for (const d of [{ is_sample: true }, {}, null, { is_sample: "false" }]) assert.equal(isSample(d), true);
});

test("a past storm is labeled as one, and fake numbers never are", () => {
  const replay = { is_sample: false, past_storm: "March 28 to 31, 2025", note: "n" };
  assert.deepEqual(banner(replay), { title: "PAST STORM, NOT A LIVE FORECAST.", note: "n" });
  assert.equal(noPredictionLabel(replay), "No major outage in this storm");
  assert.match(banner({ ...replay, is_sample: true }).title, /FAKE/);
  assert.equal(pastStorm({ ...replay, is_sample: true }), null);
  assert.match(banner(null).title, /FAKE/);
  assert.equal(banner({ is_sample: false, past_storm: null }), null);
});

test("the pages never call a prediction a typical outage", () => {
  for (const page of ["index.html", "check.html", "map.html"]) {
    const words = readFileSync(new URL(`../public/${page}`, import.meta.url), "utf8").replaceAll("hours_typical", "");
    assert.doesNotMatch(words, /typical/i, page);
  }
});

test("the backup screen says what the live estimate is not", () => {
  const page = readFileSync(new URL("../public/check.html", import.meta.url), "utf8");
  assert.ok(page.includes("This does not predict whether the power will go out. It estimates how long a major outage might last if one started now."));
  assert.ok(page.includes("How accurate it is with live forecasts has not been tested."));
});

test("the fetch time names its time zone", () => {
  const text = fetchedText("2026-12-22T20:05:00+00:00", "en-US", "America/Detroit").replaceAll("\u202f", " ");
  assert.equal(text, "Dec 22, 2026, 3:05 PM EST");
});

test("long real outages also show days", () => {
  assert.equal(actualText(565.75), "565.8 hours (23.6 days)");
  assert.equal(actualText(47.5), "47.5 hours");
});

test("a county without a prediction stays on the map", () => {
  const shapes = { counties: [{ fips: "26001", name: "A" }, { fips: "26003", name: "B" }] };
  const [a, b] = joinCounties(shapes, { counties: [{ fips: "26003", hours_typical: 30 }] });
  assert.equal(a.prediction, null);
  assert.equal(b.prediction.hours_typical, 30);
});

test("hours read naturally", () => {
  assert.equal(hoursText(1), "1 hour");
  assert.equal(hoursText(2.44), "2.4 hours");
});

test("one day in: the range, what really happened, and days when it is long", () => {
  assert.equal(dayInText({ hours_low: 65, hours_typical: 142.6, hours_high: 215.5, hours_actual: 541.75, county_out: 12204, state_out: 91182 }),
    "One day in, with 12,204 customers out in the county, our model would have said 65 to 215.5 hours (9 days) more. It was really 541.8 hours (22.6 days) more.");
});

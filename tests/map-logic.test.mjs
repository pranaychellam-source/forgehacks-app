import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { BANDS, NO_DATA, actualText, bandFor, banner, hoursText, isSample, joinCounties, noPredictionLabel, pastStorm } from "../public/map-logic.js";

test("each boundary falls in the longer band", () => {
  const cases = [[0, 0], [5.9, 0], [6, 1], [12, 2], [23.9, 2], [24, 3], [48, 4], [500, 4]];
  for (const [hours, i] of cases) assert.equal(bandFor(hours), BANDS[i], `${hours} hours`);
});

test("missing or broken hours are never colored as a short outage", () => {
  for (const bad of [undefined, null, NaN, -1, "5"]) assert.equal(bandFor(bad), NO_DATA);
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
  for (const page of ["index.html", "map.html"]) {
    const words = readFileSync(new URL(`../public/${page}`, import.meta.url), "utf8").replaceAll("hours_typical", "");
    assert.doesNotMatch(words, /typical/i, page);
  }
});

test("long real outages also show days", () => {
  assert.equal(actualText(565.75), "565.8 hours (23.6 days)");
  assert.equal(actualText(47.5), "47.5 hours");
});

test("a county without a prediction stays on the map", () => {
  const shapes = { counties: [{ fips: "26001", name: "A" }, { fips: "26003", name: "B" }] };
  const [a, b] = joinCounties(shapes, { counties: [{ fips: "26003", hours_typical: 30 }] });
  assert.equal(a.prediction, null);
  assert.equal(a.band, NO_DATA);
  assert.equal(b.band, BANDS[3]);
});

test("hours read naturally", () => {
  assert.equal(hoursText(1), "1 hour");
  assert.equal(hoursText(2.44), "2.4 hours");
});

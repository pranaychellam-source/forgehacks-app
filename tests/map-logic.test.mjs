import test from "node:test";
import assert from "node:assert/strict";
import { BANDS, NO_DATA, bandFor, hoursText, isSample, joinCounties } from "../public/map-logic.js";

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

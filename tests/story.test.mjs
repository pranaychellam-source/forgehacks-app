import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { LAST_DAY, countOut, light, scene } from "../public/story.js";

const rows = JSON.parse(readFileSync(new URL("../public/data/county_predictions.json", import.meta.url), "utf8")).counties;
const worst = { hours_high: 90, hours_actual: 565.75 };

test("scrolling only moves the story forward, from all lit to the end", () => {
  const all = Array.from({ length: 201 }, (_, i) => scene(i / 200));
  assert.deepEqual(all[0], { step: 0, dark: 0, day: 0 });
  assert.deepEqual(all[200], { step: 4, dark: 1, day: LAST_DAY });
  for (let i = 1; i < all.length; i++) for (const k of ["step", "dark", "day"]) assert.ok(all[i][k] >= all[i - 1][k]);
  assert.deepEqual([...new Set(all.map((s) => s.step))], [0, 1, 2, 3, 4]);
  assert.deepEqual([scene(-3), scene(9)], [all[0], all[200]]);
});

test("a county is lit until it loses power and again once it is really back", () => {
  assert.equal(light(worst, 0.5, { step: 1, dark: 0.4, day: 0 }), "lit");
  assert.equal(light(worst, 0.5, { step: 1, dark: 0.6, day: 0 }), "out");
  assert.equal(light(worst, 0.5, { step: 3, dark: 1, day: 23 }), "warned");
  assert.equal(light(worst, 0.5, { step: 3, dark: 1, day: 24 }), "lit");
  assert.equal(light({ hours_high: 20, hours_actual: 50 }, 0, { step: 3, dark: 1, day: 1 }), "out");
  assert.equal(light(undefined, -0.1, { step: 3, dark: 1, day: 1 }), "lit");
});

test("the counts match the real outages", () => {
  assert.equal(countOut(rows, 0), 57);
  assert.equal(countOut(rows, 7), 12);
  assert.equal(countOut(rows, LAST_DAY), 0);
});

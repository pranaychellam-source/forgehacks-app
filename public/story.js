// What the home page's map shows at each point of the scroll. Kept apart from the page so it can be
// tested (tests/story.test.mjs). Every number comes from county_predictions.json.
import { WARNED, warningBand } from "./map-logic.js";

export const LAST_DAY = 35;
// Where each part of the story ends, as a share of the scroll.
const LIT = 0.1, DARK = 0.3, WARN = 0.46, DAYS = 0.94;

const clamp = (n) => Math.min(1, Math.max(0, n));

// { step, dark, day }. step: 0 before, 1 power failing, 2 our warning, 3 the wait, 4 the end.
// dark: share of the affected counties that have lost power. day: whole days since each lost it.
export function scene(progress) {
  const p = clamp(progress);
  if (p < LIT) return { step: 0, dark: 0, day: 0 };
  if (p < DARK) return { step: 1, dark: clamp((p - LIT) / (DARK - LIT - 0.05)), day: 0 };
  if (p < WARN) return { step: 2, dark: 1, day: 0 };
  const day = Math.floor(clamp((p - WARN) / (DAYS - WARN)) * LAST_DAY);
  return { step: day < LAST_DAY ? 3 : 4, dark: 1, day };
}

// Still waiting for nearly every customer to have power back, this many days after losing it.
export const stillOut = (prediction, day) => Boolean(prediction) && prediction.hours_actual > day * 24;

export const countOut = (rows, day) => rows.filter((r) => stillOut(r, day)).length;

// "lit", "out", or "warned" (out, and our model gave the "could last many days" warning).
// rank: the county's place in the order the lights go out, from 0 up to 1.
export function light(prediction, rank, { step, dark, day }) {
  if (!prediction || rank >= dark || !stillOut(prediction, day)) return "lit";
  return step >= 2 && warningBand(prediction) === WARNED ? "warned" : "out";
}

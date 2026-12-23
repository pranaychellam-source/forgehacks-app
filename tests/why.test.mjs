import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { batteryWhy, outageWhy, planWhy, warningWhy } from "../public/why.js";

// A real result from the same Python code the server runs.
const result = (device_id, battery_id, outage_low, outage_high) => JSON.parse(execFileSync("python3",
  ["-m", "src.runway_screen", "result"], { input: JSON.stringify({ device_id, battery_id, outage_low, outage_high }), cwd: new URL("..", import.meta.url) }));
const cpap = (low, high) => result("cpap_airsense11", "jackery_explorer_1000", low, high);

test("the battery arithmetic on screen really gives the hours on screen", () => {
  const [sum] = batteryWhy(cpap(3, 116));
  assert.match(sum, /^1,002 watt-hours in the battery × 85% ÷ 73\.2 watts for the machine = about 11\.6 hours\.$/);
  const [wh, pct, watts, hours] = sum.match(/[\d,.]*\d/g).map((n) => Number(n.replace(",", "")));
  assert.ok(Math.abs(wh * pct / 100 / watts - hours) < 0.05);
});

test("a fridge uses average watts, so it is never called the highest", () => {
  const fridge = batteryWhy(result("insulin_fridge_compact", "jackery_explorer_1000", 1, 5)).join(" ");
  assert.match(fridge, /average/); assert.doesNotMatch(fridge, /highest/);
  assert.match(batteryWhy(cpap(1, 5)).join(" "), /highest/);
});

test("the reason for the message fits each result", () => {
  for (const [low, high, status, words] of [[20, 40, "runs_out", /shorter than even the low/], [3, 20, "at_risk", /falls between/], [1, 5, "covered", /24 hours or less/]]) {
    const r = cpap(low, high);
    assert.equal(r.status, status);
    assert.match(warningWhy(r)[0], words);
    assert.equal(warningWhy(r).length === 2, high > 24);
  }
  const long = result("insulin_fridge_compact", "jackery_explorer_1000", 1, 25);
  assert.equal(long.status, "many_days");
  assert.match(warningWhy(long)[0], /do not trust the high number/);
});

test("where the hours came from: a past storm, today's forecast, or what someone typed in", () => {
  const r = cpap(3, 116), at = { countyName: "Cheboygan" };
  assert.match(outageWhy(r, { ...at, storm: "March 28 to 31, 2025" })[0], /past storm.*March 28 to 31, 2025.*never saw this storm/);
  assert.match(outageWhy(r, at)[0], /today's weather forecast/);
  const typed = outageWhy(r, { ...at, outage: { hours_so_far: 24, county_out: 12206, state_out: 80000 } });
  assert.match(typed[0], /24 hours, with 12,206 customers out in Cheboygan County and 80,000 in Michigan/);
  assert.match(typed.at(-1), /3 to 116 hours more\. .*can last longer/);
  assert.deepEqual(outageWhy(r, { ...at, fake: true }), ["The outage hours are fake, for testing only."]);
});

test("the panel shows the server's checks for an AI plan, and how many plans were turned down", () => {
  const ai = { written_by: "ai", checks: ["a", "b"], leave_why: "rule", tries: { rejected: 0, no_answer: 1 } };
  assert.deepEqual(planWhy(ai).checks, ["a", "b"]);
  assert.doesNotMatch(planWhy(ai).lines.join(" "), /turned down/);
  assert.match(planWhy({ ...ai, tries: { rejected: 2, no_answer: 0 } }).lines.join(" "), /turned down its plan twice before this one/);
  assert.match(planWhy(ai).after.join(" "), /can miss things.*rule/);
});

test("our own plan is never credited to the AI or to the checks", () => {
  const ours = (rejected, no_answer) => planWhy({ written_by: "us", leave_why: "rule", tries: { rejected, no_answer } });
  assert.deepEqual(ours(3, 0).checks, []);
  assert.match(ours(3, 0).lines[0], /^The AI did not write this plan/);
  assert.match(ours(2, 1).lines.join(" "), /turned down the AI's plan twice\. .*from the AI once\./);
  assert.match(ours(0, 0).lines.join(" "), /did not ask the AI/);
});

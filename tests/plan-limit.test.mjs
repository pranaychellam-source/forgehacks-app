import test from "node:test";
import assert from "node:assert/strict";
import { planLimit } from "../plan-limit.js";

test("one visitor is stopped at their limit, others are not, and it resets", () => {
  let t = 0;
  const allow = planLimit({ perVisitor: 2, total: 10, windowMs: 100, now: () => t });
  assert.deepEqual([allow("a"), allow("a"), allow("a"), allow("b")], [true, true, false, true]);
  t = 100;
  assert.equal(allow("a"), true);
});

test("many made-up addresses still hit the total", () => {
  const allow = planLimit({ perVisitor: 2, total: 5 });
  const got = Array.from({ length: 8 }, (_, i) => allow(`fake-${i}`));
  assert.equal(got.filter(Boolean).length, 5);
});

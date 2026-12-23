import test from "node:test";
import assert from "node:assert/strict";
import { modelChooser, writePlan } from "../plan-writer.js";

const fallback = { steps: ["ours"], emergency_line: "911", written_by: "us" };
const busy = () => { throw Object.assign(new Error("overloaded"), { status: 503 }); };

// Each answer is one try: a function that throws, "bad" (rejected) or "good".
async function run(...answers) {
  const asked = [], logs = [];
  const out = await writePlan({ prompt: "p", status: "runs_out", fallback }, {
    models: ["main", "lite", "lite"], pause: 0, log: (l) => logs.push(l),
    ask: async (_, model) => { const a = answers[asked.push(model) - 1]; return typeof a === "function" ? a() : a; },
    check: async (text) => (text === "good" ? { steps: ["ai"], written_by: "ai" } : { error: 'said "stay home"' }),
  });
  return { out, asked, logs };
}

test("a good first plan is used with no retry", async () => {
  const { out, asked, logs } = await run("good");
  assert.equal(out.written_by, "ai");
  assert.deepEqual([asked, logs], [["main"], []]);
});

test("a rejected plan and a busy AI are both retried, and each reason is logged", async () => {
  const { out, asked, logs } = await run("bad", busy, "good");
  assert.equal(out.written_by, "ai");
  assert.deepEqual(asked, ["main", "lite", "lite"]);
  assert.match(logs[0], /try 1 of 3 \(main, runs_out\): rejected: said "stay home"/);
  assert.match(logs[1], /try 2 of 3 .*no answer: 503 overloaded/);
});

test("the next try is told why the last answer was rejected", async () => {
  const prompts = [];
  await writePlan({ prompt: "p", status: "covered", fallback }, {
    models: ["main", "lite"], pause: 0, log: () => {}, ask: async (p) => { prompts.push(p); return "x"; },
    check: async () => ({ error: "The plan contained numbers" }),
  });
  assert.equal(prompts[0], "p");
  assert.match(prompts[1], /^p\n\n.*rejected.*The plan contained numbers/);
});

test("after three failures we show our own plan, never the rejected one", async () => {
  for (const answers of [["bad", "bad", "bad"], [busy, busy, busy], [busy, "bad", busy]]) {
    const { out, asked } = await run(...answers, "good");
    const rejected = answers.filter((x) => x === "bad").length;
    assert.deepEqual(out, { ...fallback, tries: { rejected, no_answer: 3 - rejected } });
    assert.equal(asked.length, 3);
  }
});

test("the answer says how many tries failed, and a check that could not run is not called a rejection", async () => {
  assert.deepEqual((await run("good")).out.tries, { rejected: 0, no_answer: 0 });
  assert.deepEqual((await run("bad", busy, "good")).out.tries, { rejected: 1, no_answer: 1 });
  const prompts = [];
  const out = await writePlan({ prompt: "p", status: "covered", fallback }, {
    models: ["main"], pause: 0, log: () => {}, ask: async (p) => { prompts.push(p); return "x"; },
    check: async () => ({ error: "The server is busy.", not_run: true }),
  });
  assert.deepEqual(out.tries, { rejected: 0, no_answer: 1 });
});

test("with no tries allowed, we show our own plan and the AI was never asked", async () => {
  const out = await writePlan({ prompt: "p", status: "covered", fallback }, { models: [], log: () => {} });
  assert.deepEqual(out, { ...fallback, tries: { rejected: 0, no_answer: 0 } });
});

test("a main model that can't answer rests for 10 minutes, then gets another chance", () => {
  let time = 0;
  const c = modelChooser({ main: "main", backup: "lite", now: () => time });
  assert.deepEqual(c.models(), ["main", "lite", "lite"]);
  c.failed("lite", { status: 429 }); // the backup failing says nothing about the main model
  c.failed("main", new Error("GEMINI_API_KEY is missing")); // not from Google
  assert.deepEqual(c.models(), ["main", "lite", "lite"]);
  c.failed("main", { status: 429 });
  assert.deepEqual(c.models(), ["lite", "lite", "lite"]);
  time = 10 * 60_000;
  assert.deepEqual(c.models(), ["main", "lite", "lite"]);
});

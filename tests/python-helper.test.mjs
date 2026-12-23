// The one Python program behind the site: people wait in line, and a crash or a stuck question does not take it down.
import test from "node:test";
import assert from "node:assert/strict";
import { join } from "node:path";
import { existsSync } from "node:fs";
import { BUSY, pythonHelper } from "../python-helper.js";

const cwd = join(import.meta.dirname, "..");
const venv = join(cwd, ".venv", "bin", "python");
const python = process.env.PYTHON || (existsSync(venv) ? venv : "python3");
const quiet = { python, cwd, log: () => {} };
// Repeats each question's input; "crash" ends the program and "hang" never answers.
const FAKE = ["-c", `
import json, os, sys, time
for line in sys.stdin:
    ask = json.loads(line)
    if ask["input"] == "crash": os._exit(3)
    if ask["input"] == "hang": time.sleep(60)
    print(json.dumps({"got": ask["input"]}), flush=True)
`];

test("forty people at once each get their own answer, and nobody is told it is busy", async () => {
  const h = pythonHelper(quiet);
  const fips = Array.from({ length: 40 }, (_, i) => (i % 2 ? "26031" : "26137"));
  const out = await Promise.all(fips.map((f) => h.ask("live", "url", JSON.stringify({ fips: f }))));
  const [a, b] = [out[0].url, out[1].url];
  assert.ok(a && b && a !== b);
  out.forEach((o, i) => assert.equal(o.url, i % 2 ? b : a));
  h.stop();
});

test("bad questions get an error and the next one still works", async () => {
  const h = pythonHelper(quiet);
  assert.ok((await h.ask("live", "url", "not json")).error);
  assert.ok((await h.ask("os", "url", "{}")).error);
  assert.ok((await h.ask("live", "url", "[".repeat(15_000))).error);
  assert.ok((await h.ask("runway_screen", "options")).devices);
  h.stop();
});

test("a crash fails one question, then Python starts again", async () => {
  const h = pythonHelper({ ...quiet, args: FAKE });
  const out = await Promise.all(["a", "crash", "b"].map((x) => h.ask("m", "c", x)));
  assert.deepEqual([out[0].got, out[1].not_run, out[2].got], ["a", true, "b"]);
  h.stop();
});

test("a stuck question is stopped, and the people behind it are served", async () => {
  const h = pythonHelper({ ...quiet, args: FAKE, timeout: 1500 });
  const out = await Promise.all(["hang", "b"].map((x) => h.ask("m", "c", x)));
  assert.ok(out[0].error && out[0].not_run);
  assert.equal(out[1].got, "b");
  h.stop();
});

test("a very long line says busy, and a missing Python gives an error", async () => {
  const h = pythonHelper({ ...quiet, args: FAKE, maxWaiting: 1 });
  const out = await Promise.all(["a", "b", "c"].map((x) => h.ask("m", "c", x)));
  assert.deepEqual([out[0].got, out[1].got, out[2]], ["a", "b", BUSY]);
  h.stop();
  assert.ok((await pythonHelper({ ...quiet, python: "no-such-python" }).ask("live", "url", "{}")).error);
});

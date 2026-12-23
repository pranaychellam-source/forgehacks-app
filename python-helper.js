// Keeps one Python program open (src/helper.py) and gives it one question at a time. Visitors who ask at the
// same moment wait in line for a fraction of a second instead of being told the server is busy.
// Kept apart from server.js so it can be tested (tests/python-helper.test.mjs).
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";

// not_run: Python never answered, so nothing was wrong with the question itself (plan-writer.js needs to know).
const FAILED = { error: "Something went wrong on our side. Try again.", not_run: true };
export const BUSY = { error: "The server is busy. Try again in a moment.", not_run: true };

// timeout: the longest one question may take. Then Python is stopped, and started fresh for the next one.
// maxWaiting: past this many people in line, the rest are told the server is busy.
export function pythonHelper({ python, cwd, args = ["-m", "src.helper"], timeout = 20_000, maxWaiting = 200, log = console.error }) {
  const waiting = [];
  let child = null, current = null;

  function start() {
    const c = spawn(python, args, { cwd, stdio: ["pipe", "pipe", "inherit"], env: { ...process.env, PYTHONUTF8: "1" } });
    const gone = (why) => {
      if (child !== c) return; // an old one we already replaced
      child = null;
      log(`Python helper stopped: ${why}`);
      finish(FAILED);
    };
    c.on("error", (e) => gone(e.message));
    c.on("exit", (code, signal) => gone(signal || `code ${code}`));
    c.stdin.on("error", () => {}); // it closed while we were writing; "exit" deals with it
    createInterface({ input: c.stdout }).on("line", (line) => {
      if (child !== c) return;
      try { finish(JSON.parse(line)); } catch (e) { log(`Python helper sent something odd: ${e.message}`); finish(FAILED); }
    });
    return c;
  }

  function finish(out) {
    if (!current) return;
    const { resolve, timer } = current;
    clearTimeout(timer);
    current = null;
    resolve(out);
    next();
  }

  function next() {
    if (current || !waiting.length) return;
    current = waiting.shift();
    child ??= start();
    current.timer = setTimeout(() => {
      const stuck = child;
      child = null;
      stuck?.kill("SIGKILL");
      log(`Python helper took over ${timeout} ms on ${current.what}`);
      finish(FAILED);
    }, timeout);
    child.stdin.write(current.line);
  }

  return {
    // Starts Python before anyone asks, so the first visitor does not wait for it.
    warm() { child ??= start(); },
    ask(module, command, input = "") {
      if (waiting.length >= maxWaiting) return Promise.resolve(BUSY);
      return new Promise((resolve) => {
        waiting.push({ resolve, what: `${module} ${command}`, line: JSON.stringify({ module, command, input }) + "\n" });
        next();
      });
    },
    stop() { const c = child; child = null; c?.kill(); },
  };
}

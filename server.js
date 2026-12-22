// Serves public/, runs the Python helpers, and asks Gemini for plans so the API key never reaches the browser.
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { execFile } from "node:child_process";
import { extname, join, normalize } from "node:path";
import { writePlan } from "./plan-writer.js";
import { planLimit } from "./plan-limit.js";

const PORT = process.env.PORT || 3000;
const MODEL = process.env.GEMINI_MODEL || "gemini-flash-latest";
// Used for a plan's second and third tries. It is quicker, and has its own usage limit.
const FALLBACK_MODEL = process.env.GEMINI_FALLBACK_MODEL || "gemini-flash-lite-latest";
const KEY = process.env.GEMINI_API_KEY;
const PUBLIC = join(import.meta.dirname, "public");
const ROOT = import.meta.dirname;
// Use the project's virtual environment if it exists; the runway code needs only plain Python.
const VENV_PY = join(ROOT, ".venv", "bin", "python");
const PYTHON = process.env.PYTHON || (existsSync(VENV_PY) ? VENV_PY : "python3");
const TYPES = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".png": "image/png", ".svg": "image/svg+xml", ".woff2": "font/woff2" };
const mayUseAI = planLimit();

function send(res, status, body, type = "application/json") {
  res.writeHead(status, { "Content-Type": type });
  res.end(type === "application/json" ? JSON.stringify(body) : body);
}

async function ask(question, model = MODEL, timeout = 30_000) {
  if (!KEY) throw new Error("GEMINI_API_KEY is missing. Put it in the .env file and restart.");
  const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "x-goog-api-key": KEY },
    body: JSON.stringify({ contents: [{ parts: [{ text: question }] }] }),
    signal: AbortSignal.timeout(timeout),
  }).catch((e) => { throw Object.assign(new Error("Gemini took too long to answer"), { status: 503, cause: e }); });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(data.error?.message || `Gemini returned status ${r.status}`), { status: r.status });
  const text = data.candidates?.[0]?.content?.parts?.map((p) => p.text).join("");
  if (!text) throw new Error("Gemini sent back an empty answer");
  return text;
}

// All runway arithmetic lives in Python (src/runway_screen.py); this just passes JSON through.
function runway(command, input, module = "src.runway_screen") {
  return new Promise((resolve) => {
    const child = execFile(PYTHON, ["-m", module, command], { cwd: ROOT, timeout: 20_000 }, (err, stdout) => {
      try { resolve(JSON.parse(stdout)); } catch { resolve({ error: "The runway helper failed: " + (err?.message || "no output") }); }
    });
    child.stdin.end(input || "");
  });
}

async function readBody(req, limit = 20_000) {
  let raw = "";
  for await (const chunk of req) {
    raw += chunk;
    if (raw.length > limit) return null;
  }
  return raw;
}

createServer(async (req, res) => {
  if (req.method === "GET" && req.url === "/api/runway/options") {
    const out = await runway("options");
    return send(res, out.error ? 500 : 200, out);
  }
  if (req.method === "POST" && req.url === "/api/runway") {
    const raw = await readBody(req);
    if (raw === null) return send(res, 413, { error: "Request is too long" });
    const out = await runway("result", raw);
    return send(res, out.error ? 400 : 200, out);
  }

  // "If the power went out now" (src/live.py). The browser asks where to get the forecast, fetches it from
  // Open-Meteo itself, and sends it here to be checked and put through the exported model.
  if (req.method === "POST" && req.url === "/api/live/url") {
    const raw = await readBody(req);
    if (raw === null) return send(res, 413, { error: "Request is too long" });
    const out = await runway("url", raw, "src.live");
    return send(res, out.error ? 400 : 200, out);
  }
  if (req.method === "POST" && req.url === "/api/live") {
    const raw = await readBody(req);
    if (raw === null) return send(res, 413, { error: "Request is too long" });
    const out = await runway("estimate", raw, "src.live");
    if (!out.error) return send(res, 200, out);
    console.warn(`Live estimate failed: ${out.error}`);
    return send(res, 400, { error: out.error, no_forecast: out.no_forecast });
  }

  // The AI plan: Python builds the prompt (no numbers in it), Gemini writes words, Python checks them.
  // Up to 3 tries, then the plan we wrote ourselves, so a family always gets a plan. Someone who asks
  // too often goes straight to ours. On Render the visitor's address is first in x-forwarded-for.
  if (req.method === "POST" && req.url === "/api/plan") {
    const raw = await readBody(req);
    if (raw === null) return send(res, 413, { error: "Request is too long" });
    const p = await runway("prompt", raw, "src.plan");
    if (p.error) return send(res, 400, p);
    const who = (req.headers["x-forwarded-for"] || req.socket.remoteAddress || "").split(",")[0].trim();
    return send(res, 200, await writePlan(p, {
      models: mayUseAI(who) ? [MODEL, FALLBACK_MODEL, FALLBACK_MODEL] : [],
      ask: (prompt, model) => ask(prompt, model, model === MODEL ? 30_000 : 15_000),
      check: (text, status) => runway("check", JSON.stringify({ text, status }), "src.plan"),
    }));
  }

  // Static files; normalize + prefix check blocks ../ path tricks.
  const path = normalize(join(PUBLIC, req.url === "/" ? "index.html" : decodeURIComponent(req.url.split("?")[0])));
  if (!path.startsWith(PUBLIC)) return send(res, 403, "Forbidden", "text/plain");
  try {
    send(res, 200, await readFile(path), TYPES[extname(path)] || "application/octet-stream");
  } catch {
    send(res, 404, "Not found", "text/plain");
  }
}).listen(PORT, () => console.log(`App running at http://localhost:${PORT}`));

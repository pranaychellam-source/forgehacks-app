// Serves public/, runs the Python helpers, and asks Gemini for plans so the API key never reaches the browser.
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { createHash } from "node:crypto";
import { extname, join, normalize, sep } from "node:path";
import { writePlan } from "./plan-writer.js";
import { planLimit } from "./plan-limit.js";
import { pythonHelper } from "./python-helper.js";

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
const TYPES = { ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".json": "application/json", ".png": "image/png", ".svg": "image/svg+xml", ".woff2": "font/woff2" };
const mayUseAI = planLimit();
// Every /api call, per visitor, so nobody can flood the server (the AI plan has its own, tighter limit).
const mayCallApi = planLimit({ perVisitor: 60, total: 600, windowMs: 60_000 });
const helper = pythonHelper({ python: PYTHON, cwd: ROOT });
helper.warm();

// Sent with every response. The page's own inline script is allowed by its hash, nothing else.
const SECURITY = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "X-Frame-Options": "DENY",
  "Strict-Transport-Security": "max-age=31536000",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
  "Cross-Origin-Opener-Policy": "same-origin",
};
function csp(html) {
  const hashes = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)]
    .filter((m) => m[1].trim())
    .map((m) => `'sha256-${createHash("sha256").update(m[1]).digest("base64")}'`);
  return [`default-src 'self'`, `script-src 'self' ${hashes.join(" ")}`, `style-src 'self' 'unsafe-inline'`,
    `img-src 'self' data:`, `font-src 'self'`, `connect-src 'self' https://api.open-meteo.com`,
    `frame-ancestors 'none'`, `base-uri 'none'`, `form-action 'self'`, `object-src 'none'`].join("; ");
}

function send(res, status, body, type = "application/json") {
  const headers = { ...SECURITY, "Content-Type": type };
  if (type.startsWith("text/html")) headers["Content-Security-Policy"] = csp(String(body));
  res.writeHead(status, headers);
  res.end(typeof body === "object" && !Buffer.isBuffer(body) ? JSON.stringify(body) : body); // files go out as they are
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

// All the arithmetic lives in Python (src/); this just passes JSON through.
const runway = (command, input, module = "runway_screen") => helper.ask(module, command, input);
// All runway arithmetic lives in Python (src/runway_screen.py); this just passes JSON through.
function runway(command, input, module = "src.runway_screen") {
  if (helpers >= MAX_HELPERS) return Promise.resolve({ error: "The server is busy. Try again in a moment.", not_run: true });
  helpers++;
  return new Promise((resolve) => {
    const child = execFile(PYTHON, ["-m", module, command], { cwd: ROOT, timeout: 20_000 }, (err, stdout) => {
      helpers--;
      try { resolve(JSON.parse(stdout)); } catch {
        console.error(`${module} ${command} failed: ${err?.message || "no output"}`); // details stay in the log
        resolve({ error: "Something went wrong on our side. Try again.", not_run: true });
      }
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

// Only our own pages may call the API: a browser on another site sends its own Origin.
function sameSite(req) {
  const origin = req.headers.origin;
  if (!origin) return true;
  try { return new URL(origin).host === req.headers.host; } catch { return false; }
}

async function handle(req, res) {
  if (req.url.startsWith("/api/")) {
    if (!sameSite(req)) return send(res, 403, { error: "Not allowed" });
    const who = (req.headers["x-forwarded-for"] || req.socket.remoteAddress || "").split(",")[0].trim();
    if (!mayCallApi(who)) return send(res, 429, { error: "Too many requests. Wait a minute and try again." });
  }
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
    const out = await runway("url", raw, "live");
    return send(res, out.error ? 400 : 200, out);
  }
  if (req.method === "POST" && req.url === "/api/live") {
    const raw = await readBody(req);
    if (raw === null) return send(res, 413, { error: "Request is too long" });
    const out = await runway("estimate", raw, "live");
    if (!out.error) return send(res, 200, out);
    console.warn(`Live estimate failed: ${out.error}`);
    return send(res, 400, { error: out.error, no_forecast: out.no_forecast });
  }

  // The AI plan: Python builds the prompt (no numbers in it), Gemini writes words, Python checks
  // them and puts the real hospital, helpline and battery hours where Gemini left markers.
  // Up to 3 tries, then the plan we wrote ourselves, so a family always gets a plan. Someone who asks
  // too often goes straight to ours. On Render the visitor's address is first in x-forwarded-for.
  if (req.method === "POST" && req.url === "/api/plan") {
    const raw = await readBody(req);
    if (raw === null) return send(res, 413, { error: "Request is too long" });
    const p = await runway("prompt", raw, "plan");
    if (p.error) return send(res, 400, p);
    const who = (req.headers["x-forwarded-for"] || req.socket.remoteAddress || "").split(",")[0].trim();
    const plan = await writePlan(p, {
      models: mayUseAI(who) ? [MODEL, FALLBACK_MODEL, FALLBACK_MODEL] : [],
      ask: (prompt, model) => ask(prompt, model, model === MODEL ? 30_000 : 15_000),
      check: (text, status) => runway("check", JSON.stringify({ text, status, power_out: p.power_out, facts: p.facts, answers: p.answers }), "plan"),
    });
    return send(res, 200, { ...plan, places: p.places, leave_why: p.leave_why });
  }

  if (req.url.startsWith("/api/")) return send(res, 404, { error: "Not found" });
  if (req.method !== "GET" && req.method !== "HEAD") return send(res, 405, "Method not allowed", "text/plain");
  // Static files; normalize + prefix check blocks ../ path tricks. A malformed address must not crash the server.
  let file;
  try { file = decodeURIComponent(req.url.split("?")[0]); } catch { return send(res, 400, "Bad request", "text/plain"); }
  const path = normalize(join(PUBLIC, file === "/" ? "index.html" : file));
  if (!path.startsWith(PUBLIC + sep)) return send(res, 403, "Forbidden", "text/plain");
  try {
    send(res, 200, await readFile(path), TYPES[extname(path)] || "application/octet-stream");
  } catch {
    send(res, 404, "Not found", "text/plain");
  }
}

// Last line of defence: one bad request must never take the whole site down.
createServer((req, res) => handle(req, res).catch((e) => {
  console.error(`Error on ${req.method} ${req.url}:`, e);
  if (!res.headersSent) send(res, 500, { error: "Something went wrong on our side. Try again." });
  else res.end();
})).listen(PORT, () => console.log(`App running at http://localhost:${PORT}`));

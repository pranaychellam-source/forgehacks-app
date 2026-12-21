// Serves public/, runs the runway helper, and forwards questions to Gemini so the API key never reaches the browser.
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { execFile } from "node:child_process";
import { extname, join, normalize } from "node:path";

const PORT = process.env.PORT || 3000;
const MODEL = process.env.GEMINI_MODEL || "gemini-flash-latest";
const KEY = process.env.GEMINI_API_KEY;
const PUBLIC = join(import.meta.dirname, "public");
const ROOT = import.meta.dirname;
// Use the project's virtual environment if it exists; the runway code needs only plain Python.
const VENV_PY = join(ROOT, ".venv", "bin", "python");
const PYTHON = process.env.PYTHON || (existsSync(VENV_PY) ? VENV_PY : "python3");
const TYPES = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".png": "image/png", ".svg": "image/svg+xml" };

function send(res, status, body, type = "application/json") {
  res.writeHead(status, { "Content-Type": type });
  res.end(type === "application/json" ? JSON.stringify(body) : body);
}

async function ask(question) {
  const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${MODEL}:generateContent`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "x-goog-api-key": KEY },
    body: JSON.stringify({ contents: [{ parts: [{ text: question }] }] }),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error?.message || `Gemini returned status ${r.status}`);
  const text = data.candidates?.[0]?.content?.parts?.map((p) => p.text).join("");
  if (!text) throw new Error("Gemini sent back an empty answer");
  return text;
}

// All runway arithmetic lives in Python (src/runway_screen.py); this just passes JSON through.
function runway(command, input) {
  return new Promise((resolve) => {
    const child = execFile(PYTHON, ["-m", "src.runway_screen", command], { cwd: ROOT, timeout: 10_000 }, (err, stdout) => {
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

  if (req.method === "POST" && req.url === "/api/ask") {
    if (!KEY) return send(res, 500, { error: "GEMINI_API_KEY is missing. Put it in the .env file and restart." });
    let raw = "";
    for await (const chunk of req) {
      raw += chunk;
      if (raw.length > 20_000) return send(res, 413, { error: "Question is too long" });
    }
    let question;
    try { question = JSON.parse(raw).question; } catch { return send(res, 400, { error: "Bad request" }); }
    if (typeof question !== "string" || !question.trim()) return send(res, 400, { error: "Type a question first" });
    try {
      return send(res, 200, { answer: await ask(question.trim()) });
    } catch (e) {
      return send(res, 502, { error: e.message });
    }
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

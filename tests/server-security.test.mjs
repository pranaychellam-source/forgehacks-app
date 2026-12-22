// Starts the real server and attacks it the ways we fixed: these must keep passing.
import test from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";

const PORT = 3900 + Math.floor(Math.random() * 90);
const BASE = `http://127.0.0.1:${PORT}`;
let server;

test.before(async () => {
  server = spawn(process.execPath, ["server.js"], { env: { ...process.env, PORT: String(PORT), GEMINI_API_KEY: "" } });
  await new Promise((ok, fail) => {
    server.stdout.on("data", (d) => String(d).includes("App running") && ok());
    server.on("exit", () => fail(new Error("server exited")));
  });
});
test.after(() => server.kill());

const get = (path, opts) => fetch(BASE + path, opts);

test("a malformed address gets 400 and the server stays up", async () => {
  assert.equal((await get("/%E0%A4%A")).status, 400);
  assert.equal((await get("/")).status, 200);
});

test("files outside public/ cannot be read", async () => {
  for (const p of ["/.env", "/server.js", "/package.json", "/..%2f.env", "/%2e%2e/server.js"]) {
    assert.ok([403, 404].includes((await get(p)).status), p);
  }
});

test("pages carry security headers and a script policy", async () => {
  const r = await get("/check.html");
  assert.equal(r.headers.get("x-content-type-options"), "nosniff");
  assert.equal(r.headers.get("x-frame-options"), "DENY");
  const csp = r.headers.get("content-security-policy");
  assert.match(csp, /script-src 'self' 'sha256-/);
  assert.match(csp, /frame-ancestors 'none'/);
});

test("data files are sent unchanged", async () => {
  const shapes = await (await get("/data/county_shapes.json")).json();
  assert.ok(Array.isArray(shapes.counties));
});

test("another website cannot call the API", async () => {
  const r = await get("/api/runway", { method: "POST", headers: { Origin: "https://evil.example" }, body: "{}" });
  assert.equal(r.status, 403);
});

test("only GET reads pages, and unknown API paths are 404", async () => {
  assert.equal((await get("/index.html", { method: "POST" })).status, 405);
  assert.equal((await get("/api/nope")).status, 404);
});

test("flooding the API gets 429", async () => {
  const codes = [];
  for (let i = 0; i < 70; i++) codes.push((await get("/api/nope")).status);
  assert.ok(codes.includes(429));
});

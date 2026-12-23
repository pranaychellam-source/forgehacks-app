import test from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { liveEstimate } from "../public/live-forecast.js";

const URL_ = "https://api.open-meteo.com/x";
const reply = (body, status = 200) => ({ ok: status < 400, status, json: async () => body });

// A stand-in for fetch that answers from a list and remembers what was asked.
function fake(answers) {
  const asked = [];
  const fetch = async (url, options) => {
    asked.push({ url, options });
    const a = answers[url];
    if (a instanceof Error) throw a;
    return a;
  };
  return { fetch, asked };
}

test("the forecast goes from Open-Meteo to our server unchanged", async () => {
  const { fetch, asked } = fake({ "/api/live/url": reply({ url: URL_ }), [URL_]: reply({ hourly: 1 }), "/api/live": reply({ hours_low: 2 }) });
  assert.deepEqual(await liveEstimate("26031", undefined, fetch), { prediction: { hours_low: 2 }, forecast: { hourly: 1 } });
  assert.equal(asked[1].options.cache, "no-store");
  assert.deepEqual(JSON.parse(asked[2].options.body), { fips: "26031", forecast: { hourly: 1 } });
});

test("what someone typed about an outage goes to our server only, never to Open-Meteo", async () => {
  const { fetch, asked } = fake({ "/api/live/url": reply({ url: URL_ }), [URL_]: reply({}), "/api/live": reply({ hours_low: 2 }) });
  const outage = { hours_so_far: 24, county_out: 500, state_out: 9000 };
  await liveEstimate("26031", outage, fetch);
  assert.deepEqual(JSON.parse(asked[2].options.body).outage, outage);
  assert.equal(asked[1].options.body, undefined);
});

test("when Open-Meteo fails, there is an honest error and no estimate is asked for", async () => {
  const badJson = { ...reply(), json: async () => { throw new SyntaxError("bad JSON"); } };
  for (const answer of [new TypeError("offline"), reply({}, 429), badJson]) {
    const { fetch, asked } = fake({ "/api/live/url": reply({ url: URL_ }), [URL_]: answer });
    await assert.rejects(liveEstimate("26031", undefined, fetch), { noForecast: true, message: /could not get the weather forecast/ });
    assert.equal(asked.length, 2);
  }
});

test("a forecast our server refuses is the same honest error; other errors are not", async () => {
  const ask = (last) => liveEstimate("26031", undefined, fake({ "/api/live/url": reply({ url: URL_ }), [URL_]: reply({}), "/api/live": last }).fetch);
  await assert.rejects(ask(reply({ no_forecast: true, error: "x" }, 400)), { noForecast: true, message: /could not get/ });
  await assert.rejects(ask(reply({ error: "Unknown county" }, 400)), (e) => e.message === "Unknown county" && !e.noForecast);
});

test("the real server gives the address, checks the forecast, and has no open question route", async (t) => {
  const probe = createServer().listen(0);
  await new Promise((r) => probe.once("listening", r));
  const { port } = probe.address();
  await new Promise((r) => probe.close(r));
  const server = spawn(process.execPath, ["server.js"], { env: { ...process.env, PORT: port, GEMINI_API_KEY: "" } });
  t.after(() => server.kill());
  await new Promise((r) => server.stdout.once("data", r));
  const post = async (path, body) => {
    const r = await fetch(`http://localhost:${port}${path}`, { method: "POST", body: JSON.stringify(body) });
    return { status: r.status, body: await r.json().catch(() => null) };
  };

  assert.match((await post("/api/live/url", { fips: "26031" })).body.url, /^https:\/\/api\.open-meteo\.com\//);
  assert.equal((await post("/api/live/url", { fips: "39001" })).status, 400);

  const start = new Date(); start.setUTCHours(-24, 0, 0, 0);
  const all = (v) => Array(72).fill(v);
  const forecast = { latitude: 45.6, longitude: -84.5, utc_offset_seconds: 0,
    hourly_units: { temperature_2m: "°C", rain: "mm", snowfall: "cm", wind_gusts_10m: "km/h" },
    hourly: { time: all(0).map((_, i) => new Date(+start + i * 3_600_000).toISOString().slice(0, 16)),
      temperature_2m: all(-1), rain: all(0.5), snowfall: all(0), wind_gusts_10m: all(70) } };
  const good = await post("/api/live", { fips: "26031", forecast });
  assert.equal(good.status, 200, JSON.stringify(good.body));
  assert.ok(good.body.hours_high >= good.body.hours_low);

  const outage = { hours_so_far: 24, county_out: 12000, state_out: 90000 };
  const during = await post("/api/live", { fips: "26031", forecast, outage });
  assert.equal(during.status, 200, JSON.stringify(during.body));
  assert.ok(during.body.hours_high > good.body.hours_high);
  const typo = await post("/api/live", { fips: "26031", forecast, outage: { ...outage, state_out: 5 } });
  assert.deepEqual([typo.status, typo.body.no_forecast], [400, undefined]);
  assert.match(typo.body.error, /at least as big/);

  forecast.hourly.rain = all(9999);
  const bad = await post("/api/live", { fips: "26031", forecast });
  assert.deepEqual([bad.status, bad.body.no_forecast, bad.body.hours_high], [400, true, undefined]);
  assert.equal((await post("/api/live", { fips: "26031" })).body.no_forecast, true);

  assert.equal((await post("/api/ask", { question: "hi" })).status, 404);
});

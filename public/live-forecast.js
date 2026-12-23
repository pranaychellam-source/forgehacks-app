// "If the power went out now" and "The power is out now": this browser gets the forecast from Open-Meteo and our server checks it and
// makes the estimate. Kept apart from the page so it can be tested (tests/live-forecast.test.mjs).

const NO_FORECAST = "We could not get the weather forecast, so we cannot make an estimate for now.";
const FETCH_MS = 10_000;

const post = (url, body) => [url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }];

// outage: what someone typed in about an outage that has begun; then the hours are hours left.
// { prediction, forecast }, or an error. Its noForecast is true when the weather is what went wrong.
export async function liveEstimate(fips, outage, fetch = globalThis.fetch) {
  const where = await fetch(...post("/api/live/url", { fips }));
  const { url, error } = await where.json();
  if (!where.ok) throw new Error(error);

  let forecast;
  try {
    const r = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(FETCH_MS) });
    if (!r.ok) throw new Error(`Open-Meteo returned status ${r.status}`);
    forecast = await r.json();
  } catch (e) {
    throw Object.assign(new Error(NO_FORECAST, { cause: e }), { noForecast: true });
  }

  const r = await fetch(...post("/api/live", { fips, forecast, outage }));
  const prediction = await r.json();
  if (prediction.no_forecast) throw Object.assign(new Error(NO_FORECAST, { cause: prediction.error }), { noForecast: true });
  if (!r.ok) throw new Error(prediction.error);
  return { prediction, forecast };
}

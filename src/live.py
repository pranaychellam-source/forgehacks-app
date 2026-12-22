"""If the power went out now: how long a major outage might last in one Michigan county.

This does not predict whether the power will go out. It gives the trained model today's weather and
the current time, as if a major outage started this minute. Uses only the standard library, since
the web server may not have pandas or scikit-learn: the model comes from data/live_model.json,
written by src/export_model.py.

Weather: Open-Meteo's forecast API, hourly, in GMT, at the county point the model was trained on.
The features follow the rules in src/weather.py (the 12 hours up to now and the 12 hours after) and
src/model.py. tests/test_live.py checks both against the originals. Each county's weather is cached
for an hour in data/cache/forecast/. When it is older than that and cannot be fetched again, or any
hour is missing, there is no answer: never old or made-up numbers.

    echo '{"fips": "26031"}' | python3 -m src.live
"""
import json
import math
import os
import ssl
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).parent.parent
MODEL_FILE = ROOT / "data" / "live_model.json"
CACHE = ROOT / "data" / "cache" / "forecast"
API = "https://api.open-meteo.com/v1/forecast"
CACHE_FOR = timedelta(hours=1)
FETCH_SECONDS = 10
# The names and units the model was trained on.
UNITS = {"temperature_2m": "°C", "rain": "mm", "snowfall": "cm", "wind_gusts_10m": "km/h"}
HOURS_EACH_SIDE = 12
ICE_TEMP_LOW, ICE_TEMP_HIGH = -2.0, 1.0

# For describing today's weather to the AI in words. Our own cut-offs; the model does not use them.
HOT_C, STRONG_GUST_KMH = 30, 60

try:  # python.org builds on macOS ship without trusted certificates; certifi supplies them
    import certifi
    SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = ssl.create_default_context()


class ForecastError(Exception):
    """There is no usable forecast, so there is no estimate."""


@lru_cache(maxsize=1)
def load_model():
    return json.loads(MODEL_FILE.read_text())


def county(fips):
    try:
        return load_model()["counties"][fips]
    except (KeyError, TypeError):
        raise ValueError("Unknown county") from None


# ---------- weather ----------

def fetch_forecast(lat, lon):
    """Yesterday to tomorrow, hourly, in GMT."""
    query = urllib.parse.urlencode({
        "latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}", "hourly": ",".join(UNITS),
        "timezone": "GMT", "past_days": 1, "forecast_days": 2})
    req = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": "python-weather-client/1.0"})
    with urllib.request.urlopen(req, timeout=FETCH_SECONDS, context=SSL_CONTEXT) as r:
        return json.loads(r.read())


def block_features(rows, suffix):
    """The same features as weather_features in src/weather.py, for a list of hourly rows."""
    temps = [r["temperature_2m"] for r in rows]
    icy = [r["rain"] for r in rows
           if r["rain"] > 0 and ICE_TEMP_LOW <= r["temperature_2m"] <= ICE_TEMP_HIGH]
    f = {"temp_min_c": min(temps), "temp_mean_c": sum(temps) / len(temps),
         "rain_mm": sum(r["rain"] for r in rows), "snowfall_cm": sum(r["snowfall"] for r in rows),
         "gust_max_kmh": max(r["wind_gusts_10m"] for r in rows),
         "ice_hours": len(icy), "ice_rain_mm": sum(icy)}
    return {k + suffix: v for k, v in f.items()}


def weather_features(data, now):
    """Features for an outage starting now. Raises ForecastError unless every hour is there."""
    hour = now.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0, tzinfo=None)
    try:
        hourly = data["hourly"]
        if data["utc_offset_seconds"] != 0 or any(data["hourly_units"][v] != u for v, u in UNITS.items()):
            raise ForecastError("the forecast came in unexpected units")
        at = {t: i for i, t in enumerate(hourly["time"])}
        rows = []
        for step in range(1 - HOURS_EACH_SIDE, HOURS_EACH_SIDE + 1):
            i = at[(hour + timedelta(hours=step)).strftime("%Y-%m-%dT%H:%M")]
            row = {v: float(hourly[v][i]) for v in UNITS}
            if not all(map(math.isfinite, row.values())):
                raise ValueError("not a number")
            rows.append(row)
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise ForecastError(f"the forecast is missing hours we need ({e!r})") from e
    return {**block_features(rows[:HOURS_EACH_SIDE], "_before"),
            **block_features(rows[HOURS_EACH_SIDE:], "_after")}


def read_cache(path, now):
    """(data, fetched_at) if it was fetched within the last hour, else None."""
    try:
        saved = json.loads(path.read_text())
        fetched_at = datetime.fromisoformat(saved["fetched_at"])
        if timedelta(0) <= now - fetched_at < CACHE_FOR:
            return saved["data"], fetched_at
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def write_cache(path, data, fetched_at):
    """A server that cannot write files still works; it just fetches every time."""
    tmp = path.with_suffix(f".{os.getpid()}.tmp")       # never leave half-written cache files
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps({"fetched_at": fetched_at.isoformat(), "data": data}))
        tmp.replace(path)
    except OSError:
        pass


def weather_now(fips, now, fetch=fetch_forecast, cache=CACHE):
    """(weather features, when the forecast was fetched)."""
    place = county(fips)                                 # also stops odd text reaching the file name
    path = cache / f"{fips}.json"
    saved = read_cache(path, now)
    if saved:
        try:
            return weather_features(saved[0], now), saved[1]
        except ForecastError:
            pass                                         # damaged cache: fetch again
    try:
        data = fetch(place["lat"], place["lon"])
    except (OSError, ValueError) as e:                   # network, HTTP and bad-JSON errors
        raise ForecastError(f"could not fetch the forecast ({e})") from e
    features = weather_features(data, now)
    write_cache(path, data, now)
    return features, now


# ---------- model ----------

def tree_value(tree, x):
    feature, number, right = tree
    i = 0
    while feature[i] >= 0:
        i = i + 1 if x[feature[i]] <= number[i] else right[i]
    return number[i]


def predict_hours(features):
    """[low, middle, high] hours: the same steps as RangeModel.predict in src/model.py."""
    model = load_model()
    x = [float(features[name]) for name in model["features"]]
    low, middle, high = (m["start"] + sum(tree_value(t, x) for t in m["trees"]) for m in model["models"])
    edges = sorted([low - model["shifts"][0], middle, high + model["shifts"][1]])
    return [max(0.0, math.expm1(e)) for e in edges]


def estimate(fips, now=None, fetch=fetch_forecast, cache=CACHE):
    """How long a major outage might last if one started now."""
    now = now or datetime.now(timezone.utc)
    place = county(fips)
    weather, fetched_at = weather_now(fips, now, fetch, cache)
    gmt = now.astimezone(timezone.utc)
    low, middle, high = predict_hours({
        **weather, "customers": place["customers"], "usual_hours": place["usual_hours"],
        "state_code": int(fips[:2]), "month": gmt.month, "hour": gmt.hour, "weekday": gmt.weekday()})
    return {"fips": fips, "hours_low": round(low, 1), "hours_typical": round(middle, 1),
            "hours_high": round(high, 1), "fetched_at": fetched_at.isoformat(timespec="seconds")}


def weather_words(f):
    """The next 12 hours in plain words with no numbers, for the AI plan."""
    words = []
    if f["ice_hours_after"]:
        words.append("freezing rain or ice is possible")
    if f["snowfall_cm_after"] > 0:
        words.append("snow")
    if f["rain_mm_after"] > 0 and not f["ice_hours_after"]:
        words.append("rain")
    if f["gust_max_kmh_after"] >= STRONG_GUST_KMH:
        words.append("strong wind gusts")
    if f["temp_min_c_after"] <= 0:
        words.append("temperatures below freezing")
    elif f["temp_mean_c_after"] >= HOT_C:
        words.append("very hot")
    return ", ".join(words) or "no rain, snow, strong wind, freezing cold or great heat"


def main():
    try:
        out = estimate(json.load(sys.stdin)["fips"])
    except ForecastError as e:
        out = {"error": str(e), "no_forecast": True}
    except KeyError as e:
        out = {"error": f"Missing: {e.args[0]}"}
    except (ValueError, TypeError) as e:
        out = {"error": str(e)}
    print(json.dumps(out))
    return 1 if "error" in out else 0


if __name__ == "__main__":
    sys.exit(main())

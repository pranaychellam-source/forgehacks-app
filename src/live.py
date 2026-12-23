"""Live estimates for one Michigan county.

If the power went out now: how long a major outage might last if one started this minute, from
today's weather and the current time. It does not predict whether the power will go out.

The power is out now (a storm check-in): how many more hours it might last, when the request also
has "outage": how many hours the power has been out, and how many customers are out in the county
and in Michigan. People read those off an outage map and type them in. Nothing is stored.

Uses only the standard library, since the web server may not have pandas or scikit-learn: the models
come from data/live_model.json and data/checkin_model.json, written by src/export_model.py.

Weather: Open-Meteo's forecast API, hourly, in GMT, at the county point the model was trained on.
The visitor's browser fetches it from the address forecast_url gives and sends it back, because
Open-Meteo did not answer our web server. Anyone can send anything, so weather_features checks every
number it uses, and nothing sent is stored or shown to anyone else. If any hour is missing or looks
wrong, there is no answer: never old or made-up numbers. The features follow the rules in
src/weather.py (the 12 hours up to now and the 12 hours after) and src/model.py. tests/test_live.py
checks both against the originals.

    echo '{"fips": "26031"}' | python3 -m src.live url
    echo '{"fips": "26031", "forecast": {...}}' | python3 -m src.live estimate
    echo '{"fips": "26031", "forecast": {...}, "outage": {"hours_so_far": 24, "county_out": 12206,
           "state_out": 80000}}' | python3 -m src.live estimate
"""
import json
import math
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).parent.parent
MODEL_FILE = ROOT / "data" / "live_model.json"
CHECKIN_FILE = ROOT / "data" / "checkin_model.json"
API = "https://api.open-meteo.com/v1/forecast"
# The names and units the model was trained on.
UNITS = {"temperature_2m": "°C", "rain": "mm", "snowfall": "cm", "wind_gusts_10m": "km/h"}
# The lowest and highest value we accept for one hour, a little beyond anything recorded in the US.
LIMITS = {"temperature_2m": (-65, 60), "rain": (0, 310), "snowfall": (0, 40), "wind_gusts_10m": (0, 420)}
# Open-Meteo answers for the nearest point on its grid, which is at most 0.25 degrees wide.
MAX_DEGREES_AWAY = 0.25
HOURS_EACH_SIDE = 12
ICE_TEMP_LOW, ICE_TEMP_HIGH = -2.0, 1.0

# The same rule as end_level in src/events.py: with fewer customers out, an outage counts as over.
END_SHARE, END_MIN = 0.001, 25
MAX_HOURS_SO_FAR = 60 * 24
# Outage maps can show more customers out than our 2024 count (up to 1.2 times in the 2025 ice storm).
MOST_OUT = 1.5

# For describing today's weather to the AI in words. Our own cut-offs; the model does not use them.
HOT_C, STRONG_GUST_KMH = 30, 60

class ForecastError(Exception):
    """There is no usable forecast, so there is no estimate."""


@lru_cache(maxsize=1)
def load_model():
    return json.loads(MODEL_FILE.read_text())


@lru_cache(maxsize=1)
def load_checkin():
    return json.loads(CHECKIN_FILE.read_text())


def county(fips):
    try:
        return load_model()["counties"][fips]
    except (KeyError, TypeError):
        raise ValueError("Unknown county") from None


# ---------- weather ----------

def forecast_url(fips):
    """Where the browser gets the weather: yesterday to tomorrow, hourly, in GMT."""
    place = county(fips)
    return API + "?" + urllib.parse.urlencode({
        "latitude": f"{place['lat']:.4f}", "longitude": f"{place['lon']:.4f}", "hourly": ",".join(UNITS),
        "timezone": "GMT", "past_days": 1, "forecast_days": 2})


def number_between(value, low, high):
    """The value, if it is a real number in the range. Text, true/false, NaN and infinity are refused."""
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"not a number from {low} to {high}")
    return value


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


def weather_features(fips, data, now):
    """Features for an outage starting now, from a forecast a browser sent. Raises ForecastError unless
    it is for this county and every hour we need is there and believable."""
    place = county(fips)
    hour = now.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0, tzinfo=None)
    try:
        for name, ours in (("latitude", place["lat"]), ("longitude", place["lon"])):
            number_between(data[name], ours - MAX_DEGREES_AWAY, ours + MAX_DEGREES_AWAY)
        hourly = data["hourly"]
        if data["utc_offset_seconds"] != 0 or any(data["hourly_units"][v] != u for v, u in UNITS.items()):
            raise ValueError("unexpected units")
        if any(len(hourly[v]) != len(hourly["time"]) for v in UNITS):
            raise ValueError("the lists have different lengths")
        at = {t: i for i, t in enumerate(hourly["time"])}
        rows = []
        for step in range(1 - HOURS_EACH_SIDE, HOURS_EACH_SIDE + 1):
            i = at[(hour + timedelta(hours=step)).strftime("%Y-%m-%dT%H:%M")]
            rows.append({v: number_between(hourly[v][i], *LIMITS[v]) for v in UNITS})
    except (KeyError, TypeError, ValueError) as e:
        raise ForecastError(f"the forecast is incomplete or looks wrong ({e!r})") from e
    return {**block_features(rows[:HOURS_EACH_SIDE], "_before"),
            **block_features(rows[HOURS_EACH_SIDE:], "_after")}


# ---------- model ----------

def tree_value(tree, x):
    feature, number, right = tree
    i = 0
    while feature[i] >= 0:
        i = i + 1 if x[feature[i]] <= number[i] else right[i]
    return number[i]


def run_model(model, features, shifts):
    """[low, middle, high] hours: the same steps as RangeModel.predict in src/model.py."""
    x = [float(features[name]) for name in model["features"]]
    low, middle, high = (m["start"] + sum(tree_value(t, x) for t in m["trees"]) for m in model["models"])
    edges = sorted([low - shifts[0], middle, high + shifts[1]])
    return [max(0.0, math.expm1(e)) for e in edges]


def predict_hours(features):
    model = load_model()
    return run_model(model, features, model["shifts"])


def predict_hours_left(features):
    """The same steps as CheckinModel.predict in src/checkin_model.py."""
    model = load_checkin()
    stage = sum(features["hours_so_far"] >= s for s in model["stages"]) - 1
    return run_model(model, features, model["shifts"][stage])


def outage_features(fips, outage):
    """The three numbers someone typed in, checked. Raises ValueError with words for the visitor."""
    customers, everyone = county(fips)["customers"], load_checkin()["state_customers"]
    def typed(name, low, high, why):
        try:
            return number_between(outage[name], low, high)
        except (KeyError, TypeError, ValueError):
            raise ValueError(why) from None
    hours = typed("hours_so_far", 0, MAX_HOURS_SO_FAR, "Hours without power must be a number from 0 to "
                  f"{MAX_HOURS_SO_FAR:,}.")
    here = typed("county_out", 0, MOST_OUT * customers, "Customers out in your county must be a number, "
                 f"and the county has about {customers:,}.")
    state = typed("state_out", here, everyone, "Customers out in Michigan must be a number at least as "
                  "big as the number for your county.")
    if here < max(END_SHARE * customers, END_MIN):
        raise ValueError("So few customers are out in the county that we count its outage as over, so we "
                         "have no estimate. If your power is still out, call your power company.")
    return {"hours_so_far": hours, "out_now": here / customers, "state_out": state / everyone}


def estimate(fips, forecast, now=None, outage=None):
    """How long a major outage might last if one started now, with the forecast a browser just fetched.
    With `outage`, how many more hours one that has already begun might last."""
    now = now or datetime.now(timezone.utc)
    place = county(fips)
    typed = outage_features(fips, outage) if outage is not None else None
    weather = weather_features(fips, forecast, now)
    gmt = now.astimezone(timezone.utc)
    known = {**weather, "customers": place["customers"], "month": gmt.month, "hour": gmt.hour,
             "weekday": gmt.weekday()}
    if typed is None:
        low, middle, high = predict_hours({**known, "usual_hours": place["usual_hours"],
                                           "state_code": int(fips[:2])})
    else:
        low, middle, high = predict_hours_left({**known, **typed, "lat": place["lat"], "lon": place["lon"],
                                                "usual_hours": load_checkin()["usual_hours"][fips]})
    return {"fips": fips, "hours_low": round(low, 1), "hours_typical": round(middle, 1),
            "hours_high": round(high, 1), "fetched_at": gmt.isoformat(timespec="seconds")}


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


def main(argv):
    try:
        req = json.load(sys.stdin)
        if argv[1:] == ["url"]:
            out = {"url": forecast_url(req["fips"])}
        elif argv[1:] == ["estimate"]:
            out = estimate(req["fips"], req.get("forecast"), outage=req.get("outage"))
        else:
            raise ValueError("Use 'url' or 'estimate'")
    except ForecastError as e:
        out = {"error": str(e), "no_forecast": True}
    except KeyError as e:
        out = {"error": f"Missing: {e.args[0]}"}
    except (ValueError, TypeError) as e:
        out = {"error": str(e)}
    print(json.dumps(out))
    return 1 if "error" in out else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

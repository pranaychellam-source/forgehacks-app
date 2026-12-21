"""Weather in the 12 hours before and the 12 hours after each major outage event starts.

For each event in data/processed/major_events.parquet this gets hourly weather from the
Open-Meteo historical archive at the county's centre of population (Census 2020 file):
temperature, rain, snowfall and wind gusts. It writes one row of weather features per event
to data/processed/weather_<name>.parquet, one file per person, so teammates can fetch
different states at once without overwriting each other. src/merge_weather.py combines
everyone's files into data/processed/weather.parquet.

Requests: for each county, the days its events need that are not cached yet are grouped into
windows of up to 14 days, one request each (a request of up to 2 weeks counts as one call on
Open-Meteo's free tier). Every response is cached in data/cache/open-meteo/, so nothing is fetched twice. The free tier allows 10,000
calls a day; this stops cleanly before that (or if Open-Meteo says the daily limit is hit),
and running it again the next day carries on where it stopped.

Times: EAGLE-I timestamps and Open-Meteo (timezone=GMT) are both GMT.
Hour window: Open-Meteo labels each hour by its end (rain at 05:00 fell from 04:00 to 05:00),
so for an event starting at 04:20 the 12 hours before are those labelled 17:00 the day before
to 04:00, and the 12 hours after are those labelled 05:00 to 16:00. Features for the hours
before end in _before, those for the hours after in _after.

Ice signal: an hour with rain falling (> 0 mm) while the temperature is between -2 and 1 °C,
when freezing rain and ice on lines are likely.

Run:  python -m src.weather                         (Michigan, Ohio, Wisconsin, Indiana, Illinois)
      python -m src.weather --states OH IN          (postal codes or full names)
      python -m src.weather --all                   (the five above first, then every other state)
      python -m src.weather --name sam              (save as weather_sam.parquet; default is
                                                     your computer login name)
      python -m src.weather --budget 0              (fetch nothing, just rebuild your file)
"""

import argparse
import getpass
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

MAJOR = Path("data/processed/major_events.parquet")
PROCESSED = Path("data/processed")
CACHE = Path("data/cache/open-meteo")
CENSUS_URL = ("https://www2.census.gov/geo/docs/reference/cenpop2020/county/"
              "CenPop2020_Mean_CO.txt")
CENSUS_FILE = Path("data/cache/census/CenPop2020_Mean_CO.txt")
API = "https://archive-api.open-meteo.com/v1/archive"
VARIABLES = ["temperature_2m", "rain", "snowfall", "wind_gusts_10m"]
USER_AGENT = "lifeline-hours-weather/0.1"

try:  # python.org builds on macOS ship without trusted certificates; certifi supplies them
    import certifi
    SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = ssl.create_default_context()

DEFAULT_STATES = ["Michigan", "Ohio", "Wisconsin", "Indiana", "Illinois"]
STATE_CODES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "PR": "Puerto Rico", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "VI": "United States Virgin Islands", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}
HOURS_BEFORE = 12
HOURS_AFTER = 12
MAX_WINDOW_DAYS = 14          # one free-tier call covers up to 2 weeks
DAILY_BUDGET = 9_000          # stop before Open-Meteo's 10,000 calls a day
PAUSE_SECONDS = 0.8           # keeps under 5,000 calls an hour and 600 a minute
ICE_TEMP_LOW, ICE_TEMP_HIGH = -2.0, 1.0


class DailyLimit(Exception):
    """Open-Meteo's daily limit (or our own daily budget) is used up: resume tomorrow."""


# ---------- county centres ----------

def load_centres(path=CENSUS_FILE):
    """fips_code -> (latitude, longitude) of the county's 2020 centre of population."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(CENSUS_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=60, context=SSL_CONTEXT) as r:
            path.write_bytes(r.read())
    df = pd.read_csv(path, dtype={"STATEFP": str, "COUNTYFP": str}, encoding="utf-8-sig")
    fips = df["STATEFP"].str.zfill(2) + df["COUNTYFP"].str.zfill(3)
    return dict(zip(fips, zip(df["LATITUDE"].astype(float), df["LONGITUDE"].astype(float))))


# ---------- which hours each event needs, and which requests cover them ----------

def event_hours(start):
    """(before, after): the hourly labels (GMT) covering the 12 hours before the event starts
    and the 12 hours after."""
    hour = pd.Timestamp(start).floor("h")
    before = pd.date_range(hour - pd.Timedelta(hours=HOURS_BEFORE - 1), hour, freq="h")
    after = pd.date_range(hour + pd.Timedelta(hours=1), periods=HOURS_AFTER, freq="h")
    return before, after


def needed_days(starts):
    """The GMT dates whose hourly weather one county's events need."""
    days = set()
    for s in starts:
        before, after = event_hours(s)
        days.update(before.date)
        days.update(after.date)
    return days


def plan_windows(days, max_days=MAX_WINDOW_DAYS):
    """Group dates into windows of at most max_days days, one request each.
    Returns a list of (start_date, end_date), inclusive, in time order."""
    windows = []
    for d in sorted(days):
        if windows and (d - windows[-1][0]).days + 1 <= max_days:
            windows[-1] = (windows[-1][0], d)
        else:
            windows.append((d, d))
    return windows


# ---------- cache ----------

def cache_path(fips, start_date, end_date, cache=CACHE):
    return cache / f"{fips}_{start_date}_{end_date}.json"


def cached_ranges(cache=CACHE):
    """fips_code -> list of (start_date, end_date, path) already cached."""
    found = {}
    if cache.exists():
        for p in cache.glob("*_*_*.json"):
            fips, a, b = p.stem.split("_")
            found.setdefault(fips, []).append((date.fromisoformat(a), date.fromisoformat(b), p))
    return found


def covered_days(ranges):
    """All dates covered by a county's cached files."""
    days = set()
    for a, b, _ in ranges:
        days.update(a + timedelta(days=i) for i in range((b - a).days + 1))
    return days


def read_usage(cache=CACHE):
    """Calls made today (GMT) by this script, from the cache's usage file."""
    p = cache / "usage.json"
    today = datetime.now(timezone.utc).date().isoformat()
    if p.exists():
        u = json.loads(p.read_text())
        if u.get("date") == today:
            return today, u["calls"]
    return today, 0


def write_usage(day, calls, cache=CACHE):
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "usage.json").write_text(json.dumps({"date": day, "calls": calls}))


# ---------- fetching ----------

def fetch_open_meteo(lat, lon, start_date, end_date):
    """One archive request. Returns the parsed JSON. Raises DailyLimit when the daily limit
    is reached; waits and retries on the per-minute and per-hour limits and on network or
    server errors."""
    params = {
        "latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}",
        "start_date": str(start_date), "end_date": str(end_date),
        "hourly": ",".join(VARIABLES), "timezone": "GMT",
    }
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_error = None
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=60, context=SSL_CONTEXT) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            reason = ""
            try:
                reason = json.loads(e.read()).get("reason", "")
            except Exception:
                pass
            if e.code == 429 or "limit" in reason.lower():
                low = reason.lower()
                if "daily" in low or "monthly" in low:
                    raise DailyLimit(reason or "daily limit reached")
                wait = 60 if "minut" in low else 600
                print(f"    rate limited ({reason or e.code}); waiting {wait} s", flush=True)
                time.sleep(wait)
                continue
            if e.code >= 500:
                time.sleep(10 * (attempt + 1))
                continue
            raise RuntimeError(f"Open-Meteo error {e.code}: {reason}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if isinstance(getattr(e, "reason", None), ssl.SSLError):
                raise RuntimeError(f"secure connection to Open-Meteo failed: {e.reason}. "
                                   "Run: pip install -r requirements.txt") from e
            last_error = e
            print(f"    network error ({e}); retrying", flush=True)
            time.sleep(10 * (attempt + 1))
    raise DailyLimit(f"Open-Meteo unreachable after several tries ({last_error}); "
                     "stopping for now")


def fetch_windows(jobs, fetch=fetch_open_meteo, cache=CACHE, budget=DAILY_BUDGET,
                  pause=PAUSE_SECONDS):
    """jobs: list of (fips, lat, lon, start_date, end_date). Fetches the ones not cached.
    Returns (fetched, skipped_cached, stopped_reason or None)."""
    cache.mkdir(parents=True, exist_ok=True)
    have = cached_ranges(cache)
    day, calls = read_usage(cache)
    def cached(job):
        fips, _, _, a, b = job
        days = {a + timedelta(days=i) for i in range((b - a).days + 1)}
        return days <= covered_days(have.get(fips, []))

    todo = [j for j in jobs if not cached(j)]
    fetched = 0
    try:
        for i, (fips, lat, lon, a, b) in enumerate(todo):
            if calls >= budget:
                raise DailyLimit(f"daily budget of {budget:,} calls used")
            data = fetch(lat, lon, a, b)
            calls += 1
            write_usage(day, calls, cache)
            path = cache_path(fips, a, b, cache)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data))
            tmp.replace(path)                    # never leave half-written cache files
            fetched += 1
            if fetched % 250 == 0:
                print(f"    {fetched:,} of {len(todo):,} fetched ({calls:,} calls today)",
                      flush=True)
            if pause:
                time.sleep(pause)
    except DailyLimit as stop:
        return fetched, len(jobs) - len(todo), str(stop)
    return fetched, len(jobs) - len(todo), None


# ---------- features ----------

def hourly_frame(data):
    """Open-Meteo JSON -> DataFrame indexed by GMT hour."""
    h = data["hourly"]
    df = pd.DataFrame({v: h[v] for v in VARIABLES}, index=pd.to_datetime(h["time"]))
    return df.astype(float)


def weather_features(hourly, suffix=""):
    """Features for a block of hours. hourly: DataFrame of those hours."""
    t, rain = hourly["temperature_2m"], hourly["rain"]
    ice = (rain > 0) & (t >= ICE_TEMP_LOW) & (t <= ICE_TEMP_HIGH)
    f = {
        "hours_found": int(t.notna().sum()),
        "temp_min_c": t.min(),
        "temp_mean_c": t.mean(),
        "rain_mm": rain.sum(min_count=1),
        "snowfall_cm": hourly["snowfall"].sum(min_count=1),
        "gust_max_kmh": hourly["wind_gusts_10m"].max(),
        "ice_hours": int(ice.sum()),
        "ice_rain_mm": float(rain[ice].sum()),
    }
    return {k + suffix: v for k, v in f.items()}


FEATURE_NAMES = list(weather_features(pd.DataFrame(
    {v: [0.0] for v in VARIABLES})).keys())
FEATURE_COLUMNS = ([n + "_before" for n in FEATURE_NAMES]
                   + [n + "_after" for n in FEATURE_NAMES])


def county_hourly(ranges):
    """All cached hours for one county, as one DataFrame."""
    frames = [hourly_frame(json.loads(p.read_text())) for _, _, p in ranges]
    df = pd.concat(frames)
    return df[~df.index.duplicated()].sort_index()


def build_features(events, cache=CACHE):
    """One row of weather features per event whose 24 hours are all in the cache."""
    have = cached_ranges(cache)
    rows = []
    for fips, g in events.groupby("fips_code", sort=False):
        ranges = have.get(fips, [])
        if not ranges:
            continue
        days = covered_days(ranges)
        hourly = None
        for start in g["start"]:
            before, after = event_hours(start)
            if not (set(before.date) | set(after.date)) <= days:
                continue                  # some of its days are not fetched yet
            if hourly is None:
                hourly = county_hourly(ranges)
            rows.append({"fips_code": fips, "start": start,
                         **weather_features(hourly.reindex(before), "_before"),
                         **weather_features(hourly.reindex(after), "_after")})
    return pd.DataFrame(rows, columns=["fips_code", "start", *FEATURE_COLUMNS])


# ---------- main ----------

def make_jobs(events, centres, cache=CACHE):
    """(fips, lat, lon, start_date, end_date) for every window of days still to fetch."""
    have = cached_ranges(cache)
    jobs, missing = [], set()
    for fips, g in events.groupby("fips_code", sort=False):
        if fips not in centres:
            missing.add(fips)
            continue
        lat, lon = centres[fips]
        todo = needed_days(g["start"]) - covered_days(have.get(fips, []))
        for a, b in plan_windows(todo):
            jobs.append((fips, lat, lon, a, b))
    return jobs, missing


def resolve_states(given):
    """Postal codes or full names -> full state names as in the data. Raises ValueError
    naming any that are not recognised."""
    by_name = {n.lower(): n for n in STATE_CODES.values()}
    states, unknown = [], []
    for g in given:
        name = STATE_CODES.get(g.upper()) or by_name.get(g.lower())
        if name is None:
            unknown.append(g)
        elif name not in states:
            states.append(name)
    if unknown:
        raise ValueError(f"unknown state: {', '.join(unknown)}")
    return states


def person_file(name, processed=PROCESSED):
    """data/processed/weather_<name>.parquet, with the name cleaned for a file name."""
    clean = re.sub(r"[^a-z0-9_-]+", "-", name.strip().lower()).strip("-")
    if not clean:
        raise ValueError("name must contain letters or numbers")
    return processed / f"weather_{clean}.parquet"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--states", nargs="+", metavar="STATE",
                    help="states to fetch, as postal codes or full names, e.g. --states OH IN "
                         "(default: Michigan, Ohio, Wisconsin, Indiana, Illinois)")
    ap.add_argument("--all", action="store_true",
                    help="every state, the five Midwest states first")
    ap.add_argument("--name", default=getpass.getuser(),
                    help="your name, for weather_<name>.parquet (default: %(default)s)")
    ap.add_argument("--budget", type=int, default=DAILY_BUDGET,
                    help="most calls to make today (default %(default)s)")
    args = ap.parse_args(argv)
    if args.all and args.states:
        ap.error("use --states or --all, not both")
    try:
        out = person_file(args.name)
        states = resolve_states(args.states) if args.states else DEFAULT_STATES
    except ValueError as e:
        ap.error(str(e))

    major = pd.read_parquet(MAJOR)
    if args.all:
        # The five Midwest states first, then the rest alphabetically.
        states = DEFAULT_STATES + sorted(set(major["state"]) - set(DEFAULT_STATES))

    centres = load_centres()
    stopped = None
    for state in states:
        ev = major[major["state"] == state].sort_values(["fips_code", "start"])
        jobs, missing = make_jobs(ev, centres)
        if missing:
            print(f"  {state}: {len(missing)} counties have no Census centre, skipped")
        print(f"{state}: {len(ev):,} major events, {len(jobs):,} requests still to make",
              flush=True)
        fetched, cached, stopped = fetch_windows(jobs, budget=args.budget)
        print(f"  {fetched:,} fetched now, {cached:,} already cached", flush=True)
        if stopped:
            break

    # Features for every event whose weather is in your cache, in all states fetched so far.
    feats = build_features(major)
    out.parent.mkdir(parents=True, exist_ok=True)
    feats.to_parquet(out, index=False)
    done = feats.merge(major[["fips_code", "start", "state"]], on=["fips_code", "start"])
    print(f"\nWrote weather for {len(feats):,} of {len(major):,} major events to {out}")
    print(done.groupby("state").size().rename("events with weather").to_string())
    print(f"Events with ice hours before the start: {(feats['ice_hours_before'] > 0).sum():,}"
          f"; after: {(feats['ice_hours_after'] > 0).sum():,}")

    if stopped and args.budget == 0:
        print("\nNothing fetched (--budget 0); your file was rebuilt from your cache.")
    elif stopped:
        print(f"\nStopped: {stopped}. Everything fetched is cached; run the same command "
              f"tomorrow to carry on.")
    print("Commit your file, then run `python -m src.merge_weather` to update weather.parquet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

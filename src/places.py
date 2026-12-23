"""Real places for the plan: the nearest hospitals to each Michigan county, and the 211 helpline.

The AI never names a place or a phone number. It writes a marker such as [HOSPITAL], and src/plan.py puts
the real name and number in, from here. Uses only the standard library.

data/hospitals.csv has one row per hospital with an emergency room. Its columns say where each fact came
from and when we checked it. lat and lon are the middle of the hospital's ZIP code, so distances are rough.
A blank phone means we could not find a number we trust. We cannot know whether a hospital has power or room right now, so nothing here says that one is open.

To rebuild data/places.json after changing the list:

    python3 -m src.places
"""
import csv
import json
import math
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).parent.parent
HOSPITALS_CSV = ROOT / "data" / "hospitals.csv"
PLACES_JSON = ROOT / "data" / "places.json"
COUNTY_POINTS = ROOT / "data" / "live_model.json"  # where most people in each county live
COUNTY_NAMES = ROOT / "public" / "data" / "county_shapes.json"
MILES_PER_DEGREE = 69

# Michigan 211 says it answers day and night, across the whole state. The state's advice on power outages is
# to call it to find a warming center.
HELPLINE = {
    "name": "Michigan 211",
    "about": "Free helpline, day and night. Ask which warming centers or shelters with power are open near you.",
    "phone": "211",
    "text_line": "Or text your ZIP code to 898211.",
    "source_url": "https://mi211.org/about-2-1-1/disasters",
    "checked_on": "2026-12-23",
}


def load_hospitals(path=HOSPITALS_CSV):
    with open(path, newline="") as f:
        return [dict(r, lat=float(r["lat"]), lon=float(r["lon"])) for r in csv.DictReader(f)]


def miles(a, b):
    """Straight-line miles between two points: good enough to compare places inside one state."""
    return MILES_PER_DEGREE * math.hypot(a["lat"] - b["lat"], (a["lon"] - b["lon"]) * math.cos(math.radians(a["lat"])))


def two_nearest(name, point, hospitals):
    """The nearest hospital, one inside the county if there is any, then the nearest one in another town,
    in case the first has no power or no room."""
    near = sorted(hospitals, key=lambda h: miles(point, h))
    first = next((h for h in near if h["county"] == name), near[0])
    return [first, next(h for h in near if h["city"] != first["city"])]


def build():
    points = json.loads(COUNTY_POINTS.read_text())["counties"]
    hospitals = load_hospitals()
    keep = ("name", "address", "city", "zip", "phone", "source_url", "phone_source_url", "checked_on")
    return {c["fips"]: [{k: h[k] for k in keep} for h in two_nearest(c["name"], points[c["fips"]], hospitals)]
            for c in json.loads(COUNTY_NAMES.read_text())["counties"]}


@lru_cache(maxsize=1)
def _places():
    return json.loads(PLACES_JSON.read_text())


def hospitals_for(fips):
    try:
        return _places()[fips]
    except (KeyError, TypeError):
        raise ValueError("Unknown county") from None


if __name__ == "__main__":
    PLACES_JSON.write_text(json.dumps(build(), indent=1) + "\n")
    print(f"Wrote {PLACES_JSON}")

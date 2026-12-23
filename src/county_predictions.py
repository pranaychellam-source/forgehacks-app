"""The predictions file both web pages read. src/storm_replay.py writes the real one.

    python3 -m src.county_predictions        # REPLACES it with fake numbers, for testing the pages

The pages label the numbers from the file itself: "is_sample": true shows a fake-numbers banner, and
"past_storm" shows a banner saying this is a past storm, not a live forecast.
hours_actual, how long the power was really out, and day_in, the prediction one day later, are allowed
only with past_storm. The hours in day_in are hours left after that day.
Each row is one county: fips, hours_low, hours_typical, hours_high. A county with no prediction
is simply left out, and the map shows it in grey. Uses only the standard library.
"""
import json
import random
from pathlib import Path

ROOT = Path(__file__).parent.parent
SHAPES = ROOT / "public" / "data" / "county_shapes.json"
OUT = ROOT / "public" / "data" / "county_predictions.json"
SAMPLE_NOTE = "These hours were picked at random to test the map. They do not describe any real storm."


def check_rows(rows):
    """Stop bad rows from reaching the map."""
    seen = set()
    for r in rows:
        fips = r["fips"]
        if not (isinstance(fips, str) and len(fips) == 5 and fips.isdigit()):
            raise ValueError(f"fips must be 5 digits kept as text, got {fips!r}")
        if fips in seen:
            raise ValueError(f"County {fips} appears twice")
        seen.add(fips)
        if not 0 <= r["hours_low"] <= r["hours_typical"] <= r["hours_high"] < float("inf"):
            raise ValueError(f"County {fips}: hours must run low <= typical <= high")
        if not 0 <= r.get("hours_actual", 0) < float("inf"):
            raise ValueError(f"County {fips}: hours_actual must be zero or more")
        if "day_in" in r:
            check_rows([{**r["day_in"], "fips": fips}])


def write_predictions(rows, is_sample, note, out=OUT, past_storm=None):
    check_rows(rows)
    if not past_storm and any("hours_actual" in r or "day_in" in r for r in rows):
        raise ValueError("Rows with hours_actual or day_in are from a past storm: say which with past_storm")
    data = {"is_sample": is_sample, "past_storm": past_storm, "note": note, "counties": sorted(rows, key=lambda r: r["fips"])}
    out.write_text(json.dumps(data, indent=1) + "\n")
    return data


def sample_rows(fips_codes, seed=2026):
    """Random hours per county. The same seed always gives the same numbers."""
    rng = random.Random(seed)
    rows = []
    for fips in sorted(fips_codes):
        typical = rng.choice([3, 5, 8, 10, 15, 20, 30, 40, 60, 90])
        rows.append({"fips": fips, "hours_low": round(typical * 0.4, 1),
                     "hours_typical": typical, "hours_high": typical * 3})
    return rows


if __name__ == "__main__":
    codes = [c["fips"] for c in json.loads(SHAPES.read_text())["counties"]]
    write_predictions(sample_rows(codes), is_sample=True, note=SAMPLE_NOTE)
    print(f"Wrote FAKE numbers for {len(codes)} counties to {OUT}")

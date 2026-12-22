"""The predictions file the county map reads, and the FAKE numbers in it until the model is ready.

    python3 -m src.county_predictions        # writes fake numbers, marked "is_sample": true

When the model is ready, its export should call write_predictions(rows, is_sample=False, ...).
The map then drops its "fake numbers" banner by itself. Nothing in the web page has to change.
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


def write_predictions(rows, is_sample, note, out=OUT):
    check_rows(rows)
    data = {"is_sample": is_sample, "note": note, "counties": sorted(rows, key=lambda r: r["fips"])}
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

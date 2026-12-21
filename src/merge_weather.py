"""Combine everyone's weather files into one table.

Each person's run of src/weather.py writes data/processed/weather_<name>.parquet. This joins
them all into data/processed/weather.parquet, one row per event. If two people fetched the
same event, the first file (in name order) is kept; the values come from the same archive,
so they should match.

Run:  python -m src.merge_weather
"""

import sys
from pathlib import Path

import pandas as pd

PROCESSED = Path("data/processed")
KEY = ["fips_code", "start"]


def merge_weather(processed=PROCESSED):
    """Read every weather_<name>.parquet in processed/, write weather.parquet.
    Returns (merged table, {file name: rows}, duplicate rows dropped)."""
    files = sorted(processed.glob("weather_*.parquet"))
    if not files:
        raise FileNotFoundError(f"no weather_<name>.parquet files in {processed}")
    parts = {f.name: pd.read_parquet(f) for f in files}
    columns = list(next(iter(parts.values())).columns)
    for name, df in parts.items():
        if list(df.columns) != columns:
            raise ValueError(f"{name} has different columns from {files[0].name}; "
                             "rebuild it with: python -m src.weather --budget 0")
    both = pd.concat(parts.values(), ignore_index=True)
    merged = both.drop_duplicates(KEY, keep="first").sort_values(KEY).reset_index(drop=True)
    merged.to_parquet(processed / "weather.parquet", index=False)
    return merged, {n: len(d) for n, d in parts.items()}, len(both) - len(merged)


def main():
    try:
        merged, counts, dropped = merge_weather()
    except (FileNotFoundError, ValueError) as e:
        print(f"Cannot merge: {e}")
        return 1
    for name, n in counts.items():
        print(f"  {name}: {n:,} events")
    print(f"Wrote {len(merged):,} events to {PROCESSED / 'weather.parquet'}"
          f" ({dropped:,} fetched by more than one person, kept once)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

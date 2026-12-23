"""Replay a past storm: what the model would have said for each Michigan county in the March 2025
ice storm, next to how long the power was really out. Writes the file both web pages read.

The models are trained on 2014-2022 and their range adjusted on 2023, so they never saw this storm.
It covers each county with a major outage starting March 28 to 31, 2025 (GMT, like all our data),
using the county's longest one. Other counties are left out, so the map shows them in grey.

Counties still out a day later also get "day_in": what a storm check-in would have said after 24
hours, from how many customers were out then (src/checkin_model.py, through its exported copy).

Run:  python -m src.storm_replay     (after src.export_model)
"""
import pandas as pd

from src.checkins import OUT as CHECKINS
from src.county_predictions import OUT, write_predictions
from src.live import load_checkin, predict_hours_left
from src.model import RangeModel, load_events, split

FIRST_DAY, DAY_AFTER = "2025-03-28", "2025-04-01"
DAY = 24
PAST_STORM = "March 28 to 31, 2025"
NOTE = ("This replays outages that started March 28 to 31, 2025, during the northern Michigan ice storm. "
        "Most southern counties lost power a day or two later, with no ice in their weather data. "
        "The predictions are what our model would have said as each outage began; it never saw this storm "
        "while learning. In {over} of these {n} counties, the power was out longer than our high number. "
        "Do not use these hours to plan for today's weather.")


def storm_outages(events):
    """Each Michigan county's longest major outage starting in the storm's days."""
    d = events[(events["state"] == "Michigan") & (events["start"] >= FIRST_DAY)
               & (events["start"] < DAY_AFTER)]
    return d.loc[d.groupby("fips_code")["duration_hours"].idxmax()].reset_index(drop=True)


def replay_model(events):
    train, adjust_rows, _ = split(events)
    return RangeModel("duration_hours").fit(train).adjust_range(adjust_rows)


def replay_rows(outages, model):
    return [{"fips": fips, "hours_low": round(float(low), 1), "hours_typical": round(float(mid), 1),
             "hours_high": round(float(high), 1), "hours_actual": float(actual)}
            for fips, actual, (low, mid, high) in zip(
                outages["fips_code"], outages["duration_hours"], model.predict(outages))]


def day_in(moment):
    """One check-in from src/checkins.py: what the model says, and the two counts it was given."""
    model = load_checkin()
    low, mid, high = predict_hours_left({**moment, "usual_hours": model["usual_hours"][moment["fips_code"]]})
    return {"hours_low": round(low, 1), "hours_typical": round(mid, 1), "hours_high": round(high, 1),
            "hours_actual": float(moment["hours_left"]),
            "county_out": round(moment["out_now"] * moment["customers"]),
            "state_out": round(moment["state_out"] * model["state_customers"])}


def add_day_in(rows, outages, checkins):
    found = outages[["fips_code", "start"]].merge(checkins[checkins["hours_so_far"] == DAY], on=["fips_code", "start"])
    by_fips = {m["fips_code"]: day_in(m) for m in found.to_dict("records")}
    return [{**r, "day_in": by_fips[r["fips"]]} if r["fips"] in by_fips else r for r in rows]


def main():
    events = load_events()
    outages = storm_outages(events)
    rows = add_day_in(replay_rows(outages, replay_model(events)), outages, pd.read_parquet(CHECKINS))
    over = sum(r["hours_actual"] > r["hours_high"] for r in rows)
    write_predictions(rows, is_sample=False, note=NOTE.format(over=over, n=len(rows)),
                      past_storm=PAST_STORM)
    under = sum(r["hours_actual"] < r["hours_low"] for r in rows)
    print(f"Wrote {len(rows)} counties to {OUT}: {len(rows) - over - under} ended inside the range, "
          f"{over} lasted longer than the high number, {under} were shorter than the low number")


if __name__ == "__main__":
    main()

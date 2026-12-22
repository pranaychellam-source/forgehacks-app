"""Replay a past storm: what the model would have said for each Michigan county in the March 2025
ice storm, next to how long the power was really out. Writes the file both web pages read.

The model is trained on 2014-2021 and its range adjusted on 2022, so it never saw this storm.
It covers each county with a major outage starting March 28 to 31, 2025 (GMT, like all our data),
using the county's longest one. Other counties are left out, so the map shows them in grey.

Run:  python -m src.storm_replay
"""
from src.county_predictions import OUT, write_predictions
from src.model import RangeModel, load_events, split

FIRST_DAY, DAY_AFTER = "2025-03-28", "2025-04-01"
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


def main():
    events = load_events()
    rows = replay_rows(storm_outages(events), replay_model(events))
    over = sum(r["hours_actual"] > r["hours_high"] for r in rows)
    write_predictions(rows, is_sample=False, note=NOTE.format(over=over, n=len(rows)),
                      past_storm=PAST_STORM)
    under = sum(r["hours_actual"] < r["hours_low"] for r in rows)
    print(f"Wrote {len(rows)} counties to {OUT}: {len(rows) - over - under} ended inside the range, "
          f"{over} lasted longer than the high number, {under} were shorter than the low number")


if __name__ == "__main__":
    main()

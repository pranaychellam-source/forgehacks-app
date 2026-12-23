"""Predict the hours left during a storm, from how many customers are out right now.

src/model.py predicts a length when an outage starts, from the weather, county and date. This model
answers a storm check-in: someone types in how long the power has been out, and how many customers
are out in their county and in their state. Rows come from src/checkins.py.

  - trained on outages from 2014 to 2022 in 48 states and Washington, DC (not Alaska or Hawaii), because outages of
    a week or more are too rare in five states to learn from
  - range adjusted on 2023 in the five Midwest states, separately for each stage of an outage
  - tested on 2024 and 2025 in the five Midwest states, which nothing is fitted to or chosen on

It is compared, on the same moments, with the county's usual hours left and with a model that has
the same hours so far, weather, county and date but not the two customer counts.

Run:  python -m src.checkin_model           (train, test, print the tables in docs/results.md)
      python -m src.checkin_model --tune    (compare settings, using 2014-2022 only)
"""
import argparse
import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import roc_auc_score

from src.checkins import OUT as CHECKINS
from src.model import (AFTER, BEFORE, LEVELS, LONG_HOURS, STATES, UsualLength, adjust, ice_storm,
                       improvement, scores, shifts_from, usual, usual_for_training)

TRAIN_YEARS, ADJUST_YEARS, TEST_YEARS = range(2014, 2023), [2023], [2024, 2025]
STAGES = (0, 3, 12, 48)               # the range is adjusted separately from each of these on
SHOWN = (0, 1, 3, 6, 12, 24, 48)      # hours so far shown in the results

COUNTS = ["out_now", "state_out"]
WITHOUT_COUNTS = ["hours_so_far", "customers", "month", "hour", "weekday", "usual_hours", "lat",
                  "lon", *BEFORE, *AFTER]
FEATURES = COUNTS + WITHOUT_COUNTS
ALLOWED = set(FEATURES)
# Chosen with --tune, on 2014-2022 only. Twice as many leaves scored 0.6% better, but would double
# the file the web server loads.
SETTINGS = {"max_leaf_nodes": 31, "min_samples_leaf": 400, "learning_rate": 0.1, "max_iter": 200}


def stage(hours_so_far):
    """Which of STAGES each number of hours falls in, as a position."""
    return np.searchsorted(STAGES, np.asarray(hours_so_far), side="right") - 1


class CheckinModel:
    """Low, middle and high hours left, like RangeModel but for any moment of an outage."""

    def __init__(self, features=FEATURES, settings=SETTINGS):
        if not set(features) <= ALLOWED:
            raise ValueError(f"not known at a check-in: {sorted(set(features) - ALLOWED)}")
        self.features, self.settings = list(features), settings

    def fit(self, train, levels=LEVELS):
        starts = train[train["hours_so_far"] == 0]
        self.past = starts[["fips_code", "state", "year", "duration_hours"]]
        # From the other years only, so a row's own answer never leaks into its features.
        own = pd.Series(usual_for_training(self.past.reset_index(drop=True), "duration_hours"),
                        index=pd.MultiIndex.from_frame(starts[["fips_code", "year"]]))
        own = own[~own.index.duplicated()]
        rows = pd.MultiIndex.from_frame(train[["fips_code", "year"]])
        x = train.assign(usual_hours=own.reindex(rows).to_numpy())[self.features]
        y = np.log1p(train["hours_left"])
        self.models = [HistGradientBoostingRegressor(
            loss="quantile", quantile=q, random_state=0, early_stopping=False,
            **self.settings).fit(x, y) for q in levels]
        self.shifts = [(0.0, 0.0)] * len(STAGES)
        return self

    def edges(self, rows):
        x = rows.assign(usual_hours=usual(self.past, "duration_hours", rows))[self.features]
        return np.column_stack([m.predict(x) for m in self.models])

    def adjust_range(self, rows):
        edges, at = self.edges(rows), stage(rows["hours_so_far"])
        self.shifts = [shifts_from(edges[at == s], rows["hours_left"][at == s])
                       for s in range(len(STAGES))]
        return self

    def predict(self, rows):
        """(n, 3) array: low, middle, high hours left."""
        edges, at = self.edges(rows), stage(rows["hours_so_far"])
        out = np.empty_like(edges)
        for s, shift in enumerate(self.shifts):
            out[at == s] = adjust(edges[at == s], shift)
        return out


def load_checkins(path=CHECKINS):
    d = pd.read_parquet(path)
    home = d["state"].isin(STATES)
    return (d[d["year"].isin(list(TRAIN_YEARS))].reset_index(drop=True),
            d[home & d["year"].isin(ADJUST_YEARS)].reset_index(drop=True),
            d[home & d["year"].isin(TEST_YEARS)].reset_index(drop=True))


def usual_left(train, adjust_rows, rows):
    """The county's usual hours left at each moment, from past outages that got that far."""
    out = np.empty((len(rows), 3))
    train = train[train["state"].isin(STATES)]
    for h in rows["hours_so_far"].unique():
        at = (rows["hours_so_far"] == h).to_numpy()
        m = UsualLength("hours_left").fit(train[train["hours_so_far"] == h])
        out[at] = m.adjust_range(adjust_rows[adjust_rows["hours_so_far"] == h]).predict(rows[at])
    return out


def total_over(rows, pred, hours=LONG_HOURS):
    """'Many days' warning at a check-in: the high number puts the whole outage over `hours`."""
    return rows["hours_so_far"].to_numpy() + pred[:, 2] > hours


def tune(train):
    """Compare settings: learn on 2014-2020, score on the five states in 2021 and 2022."""
    fit = train[train["year"] <= 2020]
    fit = fit.sample(300_000, random_state=0).sort_index()
    check = train[(train["year"] > 2020) & train["state"].isin(STATES)].reset_index(drop=True)
    y, rows = np.log1p(check["hours_left"].to_numpy()), []
    # The county figures need the start rows, which the sample may miss, so keep them all.
    starts = train[(train["year"] <= 2020) & (train["hours_so_far"] == 0)]
    fit = pd.concat([fit[fit["hours_so_far"] > 0], starts.sample(100_000, random_state=0)])
    for leaves, leaf, n in itertools.product((15, 31, 63), (100, 400), (100, 200)):
        s = {"max_leaf_nodes": leaves, "min_samples_leaf": leaf, "learning_rate": 0.1, "max_iter": n}
        e = CheckinModel(settings=s).fit(fit).edges(check)
        rows.append({**s, "loss": np.mean([np.maximum(q * (y - e[:, i]), (q - 1) * (y - e[:, i])).mean()
                                           for i, q in enumerate(LEVELS)])})
        print(rows[-1], flush=True)
    return pd.DataFrame(rows).sort_values("loss")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tune", action="store_true", help="compare settings on 2014-2022 only")
    args = ap.parse_args(argv)
    pd.set_option("display.width", 220, "display.max_columns", 30)
    train, adjust_rows, test = load_checkins()
    if args.tune:
        print(tune(train).to_string(index=False))
        return 0
    print(f"Check-ins: {len(train):,} train, {len(adjust_rows):,} adjust, {len(test):,} test")
    preds = {"check-in": CheckinModel().fit(train).adjust_range(adjust_rows).predict(test),
             "no customer counts": CheckinModel(WITHOUT_COUNTS).fit(train)
             .adjust_range(adjust_rows).predict(test),
             "county's usual": usual_left(train, adjust_rows, test)}
    long = (test["duration_hours"] > LONG_HOURS).to_numpy()
    for h in SHOWN:
        at = (test["hours_so_far"] == h).to_numpy()
        table = []
        for group, keep in (("all", at), ("over 24 h", at & long)):
            for name, p in preds.items():
                s = scores(test["hours_left"].to_numpy()[keep], p[keep])
                warned = total_over(test, p)
                if h < LONG_HOURS and group == "all":
                    s["long ones warned"] = warned[at & long].mean()
                    s["warnings right"] = long[at & warned].mean()
                    s["ranking (AUC)"] = roc_auc_score(long[at], p[at, 2])
                table.append({"group": group, "method": name, **s})
        print(f"\n=== {h} hours in ===")
        print(pd.DataFrame(table).round(3).to_string(index=False))
        for other in ("no customer counts", "county's usual"):
            for group, keep in (("all", at), ("over 24 h", at & long)):
                g, low, high = improvement(test, "hours_left", preds["check-in"], preds[other],
                                           pd.Series(keep))
                print(f"average miss smaller than {other} by {g:.2f} h "
                      f"(95% interval {low:.2f} to {high:.2f}), {group}")
    storm = ice_storm(test)[["fips_code", "start"]]
    rows = test.merge(storm, on=["fips_code", "start"], how="left", indicator=True)
    keep = (rows["_merge"] == "both").to_numpy()
    show = test.loc[keep, ["county", "hours_so_far", "out_now", "state_out", "hours_left"]].copy()
    for name in ("check-in", "no customer counts"):
        show[[f"{name} {x}" for x in ("low", "middle", "high")]] = preds[name][keep]
    print("\n=== March 2025 ice storm: hours left ===")
    print(show.sort_values(["county", "hours_so_far"]).round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

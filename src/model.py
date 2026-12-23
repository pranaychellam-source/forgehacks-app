"""Predict a low, middle and high outage length for each major outage event.

Learns from data/processed/major_events.parquet joined to weather.parquet.
  - trained on events starting in 2014-2022
  - range adjusted on 2023, so that about 10% of outages fall under the low number and about
    10% over the high one (each side adjusted separately)
  - tested on 2024-2025, which nothing here is fitted to or chosen on

What the model may see: only what could be known when the outage starts. That is the county, its
size, the date and time, the weather in the 12 hours before, the weather in the 12 hours after
(live, this would have to be a forecast), and how long the county's outages usually last. Never
peak_customers_out, which nobody knows during an outage, nor anything about when it ended.

"Hours left" models do the same for outages that have already lasted 6, 12 or 24 hours. They
learn only from outages that got that far, and predict full duration minus the hours so far.
There is no hours-left model for hours_to_90, because during an outage nobody knows the peak,
so nobody knows whether 90% is back yet.

Every result is compared with the county's usual outage length in 2014-2022, given the same 2023
range adjustment, and shown separately for events over 24 hours.

Run:  python -m src.model           (train, test, print the tables used in docs/results.md)
      python -m src.model --tune    (compare settings, using 2014-2022 only)
"""

import argparse
import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.ensemble import HistGradientBoostingRegressor

MAJOR = Path("data/processed/major_events.parquet")
WEATHER = Path("data/processed/weather.parquet")
KEY = ["fips_code", "start"]

STATES = ["Michigan", "Ohio", "Indiana", "Wisconsin", "Illinois"]
TRAIN_YEARS = range(2014, 2023)
ADJUST_YEARS = [2023]
TEST_YEARS = [2024, 2025]

LEVELS = (0.1, 0.5, 0.9)              # low, middle, high
MISS_EACH_SIDE = 0.1                  # share meant to fall under low, and over high
HOURS_SO_FAR = (6, 12, 24)
LONG_HOURS = 24
WORKERS = 4                           # processes used at once; each gets its share of the cores
MIN_COUNTY_EVENTS = 10                # fewer than this: use the whole state's usual length

# Chosen with --tune, on 2014-2021 only.
SETTINGS = {"max_leaf_nodes": 15, "min_samples_leaf": 150, "learning_rate": 0.05, "max_iter": 200}

WEATHER_NAMES = ["temp_min_c", "temp_mean_c", "rain_mm", "snowfall_cm", "gust_max_kmh",
                 "ice_hours", "ice_rain_mm"]
BEFORE = [n + "_before" for n in WEATHER_NAMES]
AFTER = [n + "_after" for n in WEATHER_NAMES]
BASIC = ["customers", "state_code", "month", "hour", "weekday", "usual_hours"]
FEATURES = BASIC + BEFORE + AFTER
NEVER_FEATURES = {"peak_customers_out", "end", "duration_hours", "hours_to_90", "censored",
                  "start_censored"}


# ---------- data ----------

def load_events(major=MAJOR, weather=WEATHER):
    """The five states' major events, with weather and the calendar columns the model uses."""
    df = pd.read_parquet(major)
    df = df[df["state"].isin(STATES)].merge(pd.read_parquet(weather), on=KEY, validate="1:1")
    return add_calendar(df).sort_values(["start", "fips_code"]).reset_index(drop=True)


def add_calendar(df):
    df = df.copy()
    df["year"] = df["start"].dt.year
    df["month"] = df["start"].dt.month
    df["hour"] = df["start"].dt.hour            # GMT, like all times in the data
    df["weekday"] = df["start"].dt.day_of_week
    df["state_code"] = df["fips_code"].str[:2].astype(int)
    return df


def split(df):
    """(train, adjust, test) by the year the outage started."""
    return tuple(df[df["year"].isin(list(y))].reset_index(drop=True)
                 for y in (TRAIN_YEARS, ADJUST_YEARS, TEST_YEARS))


# ---------- the county's usual outage ----------

def usual(past, target, rows, level=0.5):
    """For each of `rows`, the `level` quantile of `target` over that county's `past` events.
    Counties with under MIN_COUNTY_EVENTS past events get their state's figure."""
    by_county = past.groupby("fips_code")[target].agg(
        value=lambda s: s.quantile(level), n="size")
    enough = by_county.loc[by_county["n"] >= MIN_COUNTY_EVENTS, "value"]
    by_state = past.groupby("state")[target].quantile(level)
    return (rows["fips_code"].map(enough).fillna(rows["state"].map(by_state))
            .fillna(past[target].quantile(level)).to_numpy(float))


def usual_for_training(train, target):
    """The same figure for training rows, always worked out from the *other* years, so a row's
    own answer never leaks into its features."""
    out = np.empty(len(train))
    for year in train["year"].unique():
        here = (train["year"] == year).to_numpy()
        out[here] = usual(train[~here], target, train[here])
    return out


# ---------- model ----------

def side_shift(scores, miss=MISS_EACH_SIDE):
    """How far to move one edge of the range so that about `miss` of the scores lie beyond it.
    Scores are how far each true value falls outside the edge (negative when inside)."""
    n = len(scores)
    rank = min(int(np.ceil((n + 1) * (1 - miss))), n)
    return float(np.sort(scores)[rank - 1])


def adjust(edges, shifts):
    """Apply the 2023 shifts to (n, 3) low/middle/high in log hours; return ordered hours."""
    edges = edges.copy()
    edges[:, 0] -= shifts[0]
    edges[:, 2] += shifts[1]
    return np.clip(np.expm1(np.sort(edges, axis=1)), 0, None)


def shifts_from(edges, hours):
    y = np.log1p(np.asarray(hours, float))
    return side_shift(edges[:, 0] - y), side_shift(y - edges[:, 2])


class RangeModel:
    """Three models (low, middle, high) in log hours, with the range adjusted on later data."""

    def __init__(self, target, features=FEATURES, settings=SETTINGS):
        bad = NEVER_FEATURES & set(features)
        if bad:
            raise ValueError(f"not known during an outage: {sorted(bad)}")
        self.target, self.features, self.settings = target, list(features), settings

    def fit(self, train):
        self.past = train[["fips_code", "state", "year", self.target]]
        x = train.assign(usual_hours=usual_for_training(train, self.target))[self.features]
        y = np.log1p(train[self.target])
        self.models = [HistGradientBoostingRegressor(
            loss="quantile", quantile=q, random_state=0, early_stopping=False,
            **self.settings).fit(x, y) for q in LEVELS]
        self.shifts = (0.0, 0.0)
        return self

    def edges(self, rows):
        x = rows.assign(usual_hours=usual(self.past, self.target, rows))[self.features]
        return np.column_stack([m.predict(x) for m in self.models])

    def adjust_range(self, rows):
        self.shifts = shifts_from(self.edges(rows), rows[self.target])
        return self

    def predict(self, rows):
        """(n, 3) array: low, middle, high hours."""
        return adjust(self.edges(rows), self.shifts)


class UsualLength:
    """The comparison: the county's own usual (10th, 50th, 90th percentile) hours."""

    def __init__(self, target):
        self.target = target

    def fit(self, train):
        self.past, self.shifts = train, (0.0, 0.0)
        return self

    def edges(self, rows):
        return np.log1p(np.column_stack([usual(self.past, self.target, rows, q)
                                         for q in LEVELS]))

    adjust_range = RangeModel.adjust_range
    predict = RangeModel.predict


def still_out(df, hours):
    """Outages still going after `hours`, with hours_left as the thing to predict."""
    d = df[df["duration_hours"] > hours].reset_index(drop=True)
    return d.assign(hours_left=d["duration_hours"] - hours)


# ---------- scoring ----------

def scores(actual, pred):
    a = np.asarray(actual, float)
    low, mid, high = pred.T
    err = np.abs(mid - a)
    return {"events": len(a), "typical miss (h)": np.median(err), "average miss (h)": err.mean(),
            "in range": np.mean((a >= low) & (a <= high)), "under low": np.mean(a < low),
            "over high": np.mean(a > high), "median range width (h)": np.median(high - low),
            "middle too short": np.mean(mid < a)}


def score_table(test, target, preds):
    """Scores for each method, for all events and for those over 24 hours in full."""
    long = (test["duration_hours"] > LONG_HOURS).to_numpy()
    rows = []
    for group, keep in (("all", np.ones(len(test), bool)), ("over 24 h", long)):
        for name, p in preds.items():
            rows.append({"group": group, "method": name,
                         **scores(test[target].to_numpy()[keep], p[keep])})
    return pd.DataFrame(rows)


def improvement(test, target, model, base, keep=None, reps=2000, seed=0):
    """How much smaller the model's average miss is than the comparison's, in hours, with a 95%
    interval. Counties hit by one storm are not independent, so whole days are resampled."""
    keep = np.ones(len(test), bool) if keep is None else keep
    a = test[target].to_numpy(float)
    gain = (np.abs(base[:, 1] - a) - np.abs(model[:, 1] - a))[keep]
    day = pd.factorize(test["start"].dt.date[keep])[0]
    total, count = np.bincount(day, gain), np.bincount(day)
    pick = np.random.default_rng(seed).integers(0, len(total), (reps, len(total)))
    low, high = np.percentile(total[pick].sum(1) / count[pick].sum(1), [2.5, 97.5])
    return gain.mean(), low, high


def long_warning(test, pred):
    """Treat 'high number over 24 h' as a long-outage warning: (share of long outages warned,
    share of warnings that were right, share of all outages warned)."""
    warned, long = pred[:, 2] > LONG_HOURS, (test["duration_hours"] > LONG_HOURS).to_numpy()
    return (warned & long).sum() / long.sum(), (warned & long).sum() / max(warned.sum(), 1), \
        warned.mean()


# ---------- runs ----------

def fit_adjusted(method, train, adjust_rows):
    return method.fit(train).adjust_range(adjust_rows)


def fit_all(train, adjust_rows, workers=WORKERS):
    """name -> (target, hours so far, {method: fitted})."""
    plan = []                                    # (name, target, hours so far, method name, method)
    for target in ("duration_hours", "hours_to_90"):
        plan += [(target, target, 0, "model", RangeModel(target)),
                 (target, target, 0, "model, weather before only",
                  RangeModel(target, BASIC + BEFORE)),
                 (target, target, 0, "county's usual", UsualLength(target))]
    for h in HOURS_SO_FAR:
        name = f"hours left after {h} h"
        plan += [(name, "hours_left", h, "model", RangeModel("hours_left")),
                 (name, "hours_left", h, "county's usual", UsualLength("hours_left"))]
    fitted = Parallel(n_jobs=workers)(
        delayed(fit_adjusted)(method, still_out(train, h) if h else train,
                              still_out(adjust_rows, h) if h else adjust_rows)
        for _, _, h, _, method in plan)
    out = {}
    for (name, target, h, label, _), f in zip(plan, fitted):
        out.setdefault(name, (target, h, {}))[2][label] = f
    return out


ICE_STORM = ["Cheboygan", "Otsego", "Montmorency"]


def ice_storm(df):
    """The March 2025 ice-storm event in each of the three counties (the longest that month)."""
    d = df[(df["state"] == "Michigan") & df["county"].isin(ICE_STORM)
           & (df["start"] >= "2025-03-01") & (df["start"] < "2025-04-01")]
    return d.loc[d.groupby("county")["duration_hours"].idxmax()].reset_index(drop=True)


def tune_loss(settings, fit, check):
    """Average quantile loss, in log hours, over the low, middle and high models."""
    y = np.log1p(check["duration_hours"].to_numpy())
    e = RangeModel("duration_hours", settings=settings).fit(fit).edges(check)
    return np.mean([np.maximum(q * (y - e[:, i]), (q - 1) * (y - e[:, i])).mean()
                    for i, q in enumerate(LEVELS)])


def tune(train, workers=WORKERS):
    """Compare settings: learn on 2014-2019, score on 2020-2021."""
    fit = train[train["year"] < 2020].reset_index(drop=True)
    check = train[train["year"] >= 2020].reset_index(drop=True)
    grid = [{"max_leaf_nodes": leaves, "min_samples_leaf": leaf, "learning_rate": 0.05,
             "max_iter": n}
            for leaves, leaf, n in itertools.product((7, 15, 31), (40, 150), (100, 200, 400))]
    losses = Parallel(n_jobs=workers)(delayed(tune_loss)(s, fit, check) for s in grid)
    return pd.DataFrame([{**s, "loss": x} for s, x in zip(grid, losses)]).sort_values("loss")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tune", action="store_true", help="compare settings on 2014-2021 only")
    args = ap.parse_args(argv)
    pd.set_option("display.width", 220, "display.max_columns", 30)

    df = load_events()
    train, adjust_rows, test = split(df)
    if args.tune:
        print(tune(train).to_string(index=False))
        return 0
    print(f"Events: {len(train):,} train, {len(adjust_rows):,} adjust, {len(test):,} test")

    storm = ice_storm(test)
    storm_rows = []
    for name, (target, h, methods) in fit_all(train, adjust_rows).items():
        t = still_out(test, h) if h else test
        preds = {m: f.predict(t) for m, f in methods.items()}
        print(f"\n=== {name} ===")
        print(score_table(t, target, preds).round(3).to_string(index=False))
        long = (t["duration_hours"] > LONG_HOURS).to_numpy()
        for group, keep in (("all", None), ("over 24 h", long)):
            g, low, high = improvement(t, target, preds["model"], preds["county's usual"], keep)
            print(f"average miss smaller than county's usual by {g:.2f} h "
                  f"(95% interval {low:.2f} to {high:.2f}), {group}")
        m = methods["model"]
        raw = adjust(m.edges(t), (0.0, 0.0))
        print(f"2023 adjustment (log hours): low {-m.shifts[0]:+.3f}, high {m.shifts[1]:+.3f}; "
              f"in range without it: {scores(t[target], raw)['in range']:.3f}")
        if name == "duration_hours":
            for method, p in preds.items():
                found, right, share = long_warning(t, p)
                print(f"high number over 24 h ({method}): given to {share:.1%} of outages, catches "
                      f"{found:.1%} of those over 24 h, right {right:.1%} of the time")
        s = still_out(storm, h) if h else storm
        for method in ("model", "county's usual"):
            for r, p in zip(s.itertuples(), methods[method].predict(s)):
                storm_rows.append({"county": r.county, "predicting": name, "method": method,
                                   "low": p[0], "middle": p[1], "high": p[2],
                                   "actual": getattr(r, target)})
    print("\n=== March 2025 ice storm (hours) ===")
    print(pd.DataFrame(storm_rows).sort_values(["county", "method"], kind="stable")
          .round(1).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

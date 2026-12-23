"""Export the trained models as plain numbers, so src/live.py can predict with plain Python.

data/live_model.json holds the model for when an outage starts, the one the storm replay uses
(src/model.py): every decision tree, the range shifts, and for each Michigan county its customer
count, its usual outage length in the training years, and its map point.
data/checkin_model.json holds the storm check-in model (src/checkin_model.py), which also needs how
many customers are out. Its range shifts depend on how long the power has been out.
tests/test_live.py checks that src/live.py gives the same answers as the real models.

Run:  python -m src.export_model      (after any change to the model or its data)
"""
import json
from pathlib import Path

import pandas as pd

from src.checkin_model import STAGES, CheckinModel, load_checkins
from src.live import CHECKIN_FILE, MODEL_FILE
from src.model import load_events, usual
from src.storm_replay import replay_model
from src.weather import load_centres

SHAPES = Path("public/data/county_shapes.json")
EVENTS = Path("data/processed/events.parquet")


def export_tree(nodes):
    """Three lists, one entry per node. A split goes to the next node when its feature is at or
    under the number, else to node right[i]. A leaf has feature -1, and the number is its value."""
    feature, number, right = [], [], []
    for i, n in enumerate(nodes):
        leaf = bool(n["is_leaf"])
        if n["is_categorical"] or not (leaf or n["left"] == i + 1):
            raise ValueError("this kind of tree cannot be exported")
        feature.append(-1 if leaf else int(n["feature_idx"]))
        number.append(float(n["value"] if leaf else n["num_threshold"]))
        right.append(0 if leaf else int(n["right"]))
    return [feature, number, right]


def export_trees(models):
    return [{"start": float(m._baseline_prediction.item()),
             "trees": [export_tree(p[0].nodes) for p in m._predictors]} for m in models]


def export(model, counties, customers, centres):
    """counties: table with fips_code and state."""
    lengths = usual(model.past, model.target, counties)
    return {
        "features": model.features,
        "shifts": list(model.shifts),
        "models": export_trees(model.models),
        "counties": {f: {"customers": int(customers[f]), "usual_hours": float(u),
                         "lat": centres[f][0], "lon": centres[f][1]}
                     for f, u in zip(counties["fips_code"], lengths)},
    }


def export_checkin(model, counties, customers):
    """customers: per county, for the whole country."""
    lengths = usual(model.past, "duration_hours", counties)
    return {
        "features": model.features,
        "stages": list(STAGES),
        "shifts": [list(s) for s in model.shifts],
        "models": export_trees(model.models),
        "state_customers": int(customers[customers.index.str[:2] == "26"].sum()),
        "usual_hours": {f: float(u) for f, u in zip(counties["fips_code"], lengths)},
    }


def write(data, path):
    path.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    print(f"Wrote {path} ({path.stat().st_size / 1024:.0f} KB)")


def main():
    fips = [c["fips"] for c in json.loads(SHAPES.read_text())["counties"]]
    counties = pd.DataFrame({"fips_code": fips, "state": "Michigan"})
    customers = pd.read_parquet(EVENTS).groupby("fips_code")["customers"].first()
    write(export(replay_model(load_events()), counties, customers, load_centres()), MODEL_FILE)
    train, adjust_rows, _ = load_checkins()
    checkin = CheckinModel().fit(train).adjust_range(adjust_rows)
    write(export_checkin(checkin, counties, customers), CHECKIN_FILE)


if __name__ == "__main__":
    main()

"""Export the trained model to data/live_model.json, so src/live.py can predict with plain Python.

The file holds the same model the storm replay uses (trained on 2014-2021, range adjusted on 2022):
every decision tree, the 2022 range shifts, and for each Michigan county its customer count, its
usual outage length in the training years, and the map point its training weather came from.
tests/test_live.py checks that src/live.py gives the same answers as the real model.

Run:  python -m src.export_model      (after any change to the model or its data)
"""
import json
from pathlib import Path

import pandas as pd

from src.live import MODEL_FILE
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


def export(model, counties, customers, centres):
    """counties: table with fips_code and state."""
    lengths = usual(model.past, model.target, counties)
    return {
        "features": model.features,
        "shifts": list(model.shifts),
        "models": [{"start": float(m._baseline_prediction.item()),
                    "trees": [export_tree(p[0].nodes) for p in m._predictors]} for m in model.models],
        "counties": {f: {"customers": int(customers[f]), "usual_hours": float(u),
                         "lat": centres[f][0], "lon": centres[f][1]}
                     for f, u in zip(counties["fips_code"], lengths)},
    }


def main():
    fips = [c["fips"] for c in json.loads(SHAPES.read_text())["counties"]]
    counties = pd.DataFrame({"fips_code": fips, "state": "Michigan"})
    customers = pd.read_parquet(EVENTS).groupby("fips_code")["customers"].first()
    data = export(replay_model(load_events()), counties, customers, load_centres())
    MODEL_FILE.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    print(f"Wrote {len(fips)} counties to {MODEL_FILE} ({MODEL_FILE.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()

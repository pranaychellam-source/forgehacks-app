import json
import shutil
import subprocess

import pytest

from src import county_predictions as cp
from src import county_shapes as cs
from src.runway import LONG_OUTAGE_HOURS


def tiny_topology():
    # Two square counties side by side sharing one border (arc 0), plus one in another state.
    return {
        "transform": {"scale": [1, 1], "translate": [-86, 42]},
        "arcs": [[[1, 0], [0, 1]], [[1, 1], [-1, 0], [0, -1], [1, 0]], [[1, 0], [1, 0], [0, 1], [-1, 0]]],
        "objects": {"counties": {"geometries": [
            {"type": "Polygon", "id": "26001", "properties": {"name": "West"}, "arcs": [[0, 1]]},
            {"type": "MultiPolygon", "id": "26003", "properties": {"name": "East"}, "arcs": [[[2, -1]]]},
            {"type": "Polygon", "id": "39001", "properties": {"name": "Other"}, "arcs": [[0, 1]]},
        ]}},
    }


def test_arcs_join_into_closed_outlines_even_backwards():
    t = tiny_topology()
    arcs = cs.decode_arcs(t)
    east = cs.rings_of(t["objects"]["counties"]["geometries"][1], arcs)[0]
    assert east == [(-85, 42), (-84, 42), (-84, 43), (-85, 43), (-85, 42)]


def test_build_keeps_one_state_and_fits_the_width():
    out = cs.build(tiny_topology(), "26", width=100)
    assert [c["name"] for c in out["counties"]] == ["West", "East"]
    xs = [float(p.split(",")[0]) for c in out["counties"]
          for p in c["path"].strip("MZ").split("L")]
    assert min(xs) == 0 and max(xs) == 100
    with pytest.raises(ValueError):
        cs.build(tiny_topology(), "99")


def test_north_is_up():
    project = cs.albers(-85, 42, 47)
    assert project(-85, 47)[1] < project(-85, 42)[1]
    assert project(-84, 45)[0] > project(-86, 45)[0]


def test_committed_files_cover_all_83_michigan_counties():
    shapes = json.loads(cs.OUT.read_text())["counties"]
    predictions = json.loads(cp.OUT.read_text())
    assert len(shapes) == 83
    names = {c["fips"]: c["name"] for c in shapes}
    assert (names["26031"], names["26163"]) == ("Cheboygan", "Wayne")
    cp.check_rows(predictions["counties"])
    assert {r["fips"] for r in predictions["counties"]} <= set(names)


def test_sample_numbers_are_marked_fake_and_repeatable(tmp_path):
    rows = cp.sample_rows(["26001", "26003"])
    assert rows == cp.sample_rows(["26003", "26001"])
    data = cp.write_predictions(rows, True, cp.SAMPLE_NOTE, tmp_path / "p.json")
    assert data["is_sample"] is True and "random" in data["note"]
    assert json.loads((tmp_path / "p.json").read_text()) == data


@pytest.mark.parametrize("change", [
    {"fips": 26001}, {"fips": "1001"}, {"hours_low": -1}, {"hours_low": 9},
    {"hours_actual": -1}, {"hours_high": 4}, {"hours_typical": float("nan")}, {"hours_high": float("inf")}])
def test_bad_rows_are_refused(change):
    good = {"fips": "26001", "hours_low": 2, "hours_typical": 5, "hours_high": 15}
    cp.check_rows([good])
    with pytest.raises(ValueError):
        cp.check_rows([{**good, **change}])
    with pytest.raises(ValueError):
        cp.check_rows([good, good])


def test_map_warns_at_the_same_hours_as_the_backup_screen():
    js = (cs.ROOT / "public" / "map-logic.js").read_text()
    assert f"WARNING_HOURS = {LONG_OUTAGE_HOURS};" in js


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
def test_map_page_logic():
    r = subprocess.run(["node", "--test", "tests/map-logic.test.mjs"], cwd=cs.ROOT,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr

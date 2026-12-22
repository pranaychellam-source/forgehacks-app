"""Checks on data/devices.csv, the device and battery table the runway screen reads."""
import csv
from pathlib import Path

from src.runway import runway_hours

ROWS = list(csv.DictReader(open(Path(__file__).parent.parent / "data" / "devices.csv")))


def cautious_watts(row):
    # Use the higher figure when both exist, so the runway is never overstated.
    return float(row["watts_max"] or row["watts_typical"])


def test_ids_unique_and_kinds_known():
    ids = [r["id"] for r in ROWS]
    assert len(ids) == len(set(ids))
    assert {r["kind"] for r in ROWS} == {"device", "battery"}


def test_every_row_has_a_source():
    assert all(r["source_url"].startswith("https://") for r in ROWS)


def test_devices_have_positive_watts_and_batteries_have_capacity():
    for r in ROWS:
        if r["kind"] == "device":
            assert cautious_watts(r) > 0, r["id"]
            assert not r["watt_hours"], r["id"]
        else:
            assert float(r["watt_hours"]) > 0, r["id"]


def test_every_pair_gives_a_runway():
    devices = [r for r in ROWS if r["kind"] == "device"]
    batteries = [r for r in ROWS if r["kind"] == "battery"]
    for d in devices:
        for b in batteries:
            assert runway_hours(float(b["watt_hours"]), cautious_watts(d)) > 0


def test_known_example():
    # Jackery Explorer 1000 running an EverFlo: 1002 x 0.85 / 350, about 2.4 hours.
    rows = {r["id"]: r for r in ROWS}
    hours = runway_hours(float(rows["jackery_explorer_1000"]["watt_hours"]),
                         cautious_watts(rows["home_o2_everflo"]))
    assert 2.3 < hours < 2.5


def test_works_with_names_real_devices():
    devices = {r["id"] for r in ROWS if r["kind"] == "device"}
    for r in ROWS:
        if r["kind"] == "device":
            assert not r["works_with"], r["id"]
        else:
            assert r["works_with"] == "any" or set(r["works_with"].split(";")) <= devices, r["id"]

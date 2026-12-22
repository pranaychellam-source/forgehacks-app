import io
import json

import pytest

from src import runway_screen as rs


def test_options_lists_every_row_with_source_and_note():
    opts = rs.options()
    assert len(opts["devices"]) == 8 and len(opts["batteries"]) == 6
    for item in opts["devices"] + opts["batteries"]:
        assert item["source_url"].startswith("https://")
        assert "notes" in item


def test_options_use_cautious_watts():
    # Inogen At Home lists 100 W typical and 275 W max: the screen must use 275.
    devices = {d["id"]: d for d in rs.options()["devices"]}
    assert devices["home_o2_inogen"]["watts"] == 275
    # DreamStation has only a max figure; G5 has only a typical figure.
    assert devices["bipap_dreamstation"]["watts"] == 80
    assert devices["poc_inogen_g5"]["watts"] == 14.5


def test_known_example_jackery_everflo():
    r = rs.result("home_o2_everflo", "jackery_explorer_1000", 10, 40)
    assert r["hours"] == pytest.approx(1002 * 0.85 / 350)
    assert round(r["hours"], 1) == 2.4
    assert r["status"] == "runs_out"
    assert "Our estimate" not in r["device"]["notes"]
    assert r["battery"]["source_url"].startswith("https://")


@pytest.mark.parametrize("low,high,status", [(10, 40, "runs_out"), (1, 40, "at_risk"), (0, 2, "covered")])
def test_status_follows_runs_out_first(low, high, status):
    assert rs.result("home_o2_everflo", "jackery_explorer_1000", low, high)["status"] == status


def test_every_result_ends_with_the_911_line_and_never_says_stay_home():
    for status, text in rs.STATUS_TEXT.items():
        if status != "covered":
            assert "stay home" not in text.lower()
            assert "move to a place with power" in text
    r = rs.result("home_o2_everflo", "jackery_explorer_1000", 10, 40)
    assert "911" in r["emergency_line"]


@pytest.mark.parametrize("args", [
    ("nope", "jackery_explorer_1000", 1, 2),
    ("home_o2_everflo", "nope", 1, 2),
    ("jackery_explorer_1000", "home_o2_everflo", 1, 2),  # swapped kinds
    ("home_o2_everflo", "inogen_g5_single", 1, 2),  # battery does not fit
    ("home_o2_everflo", "jackery_explorer_1000", 5, 2),  # low above high
    ("home_o2_everflo", "jackery_explorer_1000", -1, 2),
])
def test_bad_input_is_refused(args):
    with pytest.raises(ValueError):
        rs.result(*args)


def test_command_line(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(
        {"device_id": "home_o2_everflo", "battery_id": "jackery_explorer_1000",
         "outage_low": 10, "outage_high": 40})))
    assert rs.main(["x", "result"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "runs_out"
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    assert rs.main(["x", "result"]) == 1
    assert "error" in json.loads(capsys.readouterr().out)


def test_each_machine_is_only_offered_batteries_that_fit():
    stations = {"jackery_explorer_1000", "ecoflow_river2_pro"}
    extra = {"poc_inogen_g5": {"inogen_g5_single", "inogen_g5_double"},
             "cpap_airsense11": {"medistrom_pilot24_lite"},
             "vent_astral150": {"astral_internal"}}
    for d in rs.options()["devices"]:
        assert set(d["battery_ids"]) == stations | extra.get(d["id"], set()), d["id"]


def test_result_accepts_exactly_the_offered_pairs():
    opts = rs.options()
    for d in opts["devices"]:
        for b in opts["batteries"]:
            if b["id"] in d["battery_ids"]:
                assert rs.result(d["id"], b["id"], 1, 2)["hours"] > 0
            else:
                with pytest.raises(ValueError, match="cannot power"):
                    rs.result(d["id"], b["id"], 1, 2)


def test_battery_with_blank_works_with_fits_nothing():
    assert not rs.works_together({"id": "x"}, {"works_with": ""})


def test_short_backup_has_a_warning_title():
    assert set(rs.STATUS_TITLE) == set(rs.STATUS_TEXT)
    for status, title in rs.STATUS_TITLE.items():
        assert title.startswith("Warning") == (status != "covered")


def test_covered_never_sounds_like_an_all_clear():
    text = (rs.STATUS_TITLE["covered"] + " " + rs.STATUS_TEXT["covered"]).lower()
    assert "not every storm" in text and "where you" in text
    for word in ("safe", "long enough", "no need"):
        assert word not in text

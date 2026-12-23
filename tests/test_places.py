"""The hospital list and the places each county's plan names."""
import json
import re

import pytest

from src import places

HOSPITALS = places.load_hospitals()
COUNTIES = json.loads(places.COUNTY_NAMES.read_text())["counties"]


def test_the_saved_file_matches_the_list():
    assert json.loads(places.PLACES_JSON.read_text()) == places.build()


def test_every_county_has_two_hospitals_in_different_towns():
    for c in COUNTIES:
        first, second = places.hospitals_for(c["fips"])
        assert first["city"] != second["city"], c["name"]
        assert first["phone"] and second["phone"], c["name"]


def test_a_hospital_inside_the_county_comes_first():
    by_name = {h["name"]: h for h in HOSPITALS}
    have_one = {h["county"] for h in HOSPITALS}
    for c in COUNTIES:
        if c["name"] in have_one:
            assert by_name[places.hospitals_for(c["fips"])[0]["name"]]["county"] == c["name"]


def test_every_hospital_has_an_address_a_source_and_a_real_looking_phone():
    assert len({h["name"] for h in HOSPITALS}) == len(HOSPITALS) > 100
    names = {c["name"] for c in COUNTIES}
    for h in HOSPITALS:
        assert h["address"] and h["city"] and re.fullmatch(r"4[89]\d{3}", h["zip"]), h["name"]
        assert h["county"] in names and 41.6 < h["lat"] < 48 and -90.5 < h["lon"] < -82.3, h["name"]
        assert h["source_url"].startswith("https://") and h["checked_on"]
        assert re.fullmatch(r"(\d{3}-\d{3}-\d{4})?", h["phone"]), h["name"]
        assert bool(h["phone"]) == bool(h["phone_source_url"]), h["name"]


def test_unknown_county_is_refused():
    for bad in ("99999", None, ["26031"]):
        with pytest.raises(ValueError):
            places.hospitals_for(bad)

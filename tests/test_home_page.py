"""Every number written on the home page must match the data it came from."""
import json
import re

from src.county_shapes import ROOT
from src.model import TRAIN_YEARS
from src.runway import INVERTER_EFFICIENCY
from src.runway_screen import result

PUBLIC = ROOT / "public"
PAGE = " ".join(re.sub(r"<[^>]+>", " ", (PUBLIC / "index.html").read_text()).split())
ROWS = json.loads((PUBLIC / "data" / "county_predictions.json").read_text())["counties"]
WEEK = 7 * 24


def test_opening_line():
    days = int(next(r["hours_actual"] for r in ROWS if r["fips"] == "26031") // 24)
    assert f"{days} days of outage." in PAGE
    assert f"It was {days} days before nearly everyone had it back" in PAGE
    r = result("home_o2_everflo", "jackery_explorer_1000", 1, 2)
    assert f"{r['hours']:.1f} hours of battery." in PAGE
    assert f"A {r['battery']['name'].removesuffix(' power station')} battery runs a Philips EverFlo home oxygen machine for about {r['hours']:.1f} hours" in PAGE


def test_storm_counts():
    long = [r for r in ROWS if r["hours_actual"] > WEEK]
    warned = [r for r in ROWS if r["hours_high"] > 24]
    assert f"{len(ROWS)} counties lose power." in PAGE
    assert f"In {len(warned)} of the {len(ROWS)} counties it warned" in PAGE
    assert all(r in warned for r in long)
    assert f"All {len(long)} counties that were out for more than a week" in PAGE
    assert f"all {len(long)} counties that were out for more than a week got the warning" in PAGE
    over = sum(r["hours_actual"] > r["hours_high"] for r in ROWS)
    assert f"that happened in {over} of {len(ROWS)} counties" in PAGE


def test_people_on_powered_equipment():
    people = {r["fips"]: r["people"] for r in json.loads((PUBLIC / "data" / "empower_counts.json").read_text())["counties"]}
    long = [r["fips"] for r in ROWS if r["hours_actual"] > WEEK]
    assert f"{sum(people[f] for f in long):,} people in those {len(long)} counties" in PAGE


def test_model_numbers_match_the_results():
    results = (ROOT / "docs" / "results.md").read_text()
    for page, doc in [("26,824 past outages", "26,824 outages from 2014 to 2021"),
                      ("8,307 outages from 2024 and 2025", "8,307 from 2024 and 2025"),
                      ("58% of outages over 24 hours", "the other 58% lasted **longer than the high number**"),
                      ("31% of the time", "It was right 31% of the time"),
                      ("On average it missed by 8.3 hours. Guessing each county's usual outage length missed by 9.5",
                       "Its average miss is 8.3 hours, against 9.5"),
                      ("over 24 hours for 82% of the outages", "a high number over 24 hours caught 82% of the outages")]:
        assert page in PAGE
        assert doc in results
    assert list(TRAIN_YEARS) == list(range(2014, 2022))


def test_do_it_yourself_battery_sum_uses_our_own_assumption():
    assert f"Multiply the battery size by {INVERTER_EFFICIENCY}," in PAGE


def test_questions_never_give_an_all_clear():
    assert "no result here means you are safe" in PAGE
    assert "In an emergency, call 911." in PAGE

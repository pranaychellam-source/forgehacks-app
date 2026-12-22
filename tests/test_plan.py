import io
import json
import shutil
import subprocess

import pytest

from src import plan
from src.runway_screen import EMERGENCY_LINE, result


def test_prompt_has_no_numbers_and_names_the_county():
    r = result("home_o2_everflo", "jackery_explorer_1000", 10, 40)
    p = plan.build_prompt(r, plan.county_name("26031"))
    assert "Cheboygan County" in p and "oxygen concentrator" in p
    assert not plan.DIGIT.search(p)
    assert "Never suggest staying home" in p  # runs_out


def test_unknown_county_is_refused():
    with pytest.raises(ValueError):
        plan.county_name("99999")


def test_good_plan_is_split_into_steps_and_gets_our_911_line():
    out = plan.check_plan("- Charge everything now.\n- **Call** your supplier.\n\n* Pack your cables.", "runs_out")
    assert out["steps"] == ["Charge everything now.", "Call your supplier.", "Pack your cables."]
    assert out["emergency_line"] == EMERGENCY_LINE


@pytest.mark.parametrize("text", ["- Charge it for 2 hours.", "- Leave by ٣ pm.", "- Dial 911."])
def test_any_digit_is_rejected(text):
    with pytest.raises(ValueError, match="numbers"):
        plan.check_plan(text, "covered")


@pytest.mark.parametrize("status", ["runs_out", "at_risk", "many_days", "covered"])
@pytest.mark.parametrize("text", [
    "- Stay home and keep warm.", "- It is fine to stay at home.", "- Shelter in place.",
    "- Stay put until crews arrive.", "- Ride it out with blankets.", "- Remain in your house.",
    "- Staying at home is best.", "- You are safe at home.", "- You don't need to leave.",
    "- Your backup should be long enough.", "- Stay home, not at a friend's home.",
    "- They should stay in their home.", "- Stay at their home.", "- Hunker down.", "- Sit tight.",
    "- Ask if you can stay at their home, or just stay at home.", "- You can stay in your home.",
])
def test_stay_home_is_rejected_for_every_result(text, status):
    with pytest.raises(ValueError, match="staying home|they are safe"):
        plan.check_plan(text, status)


@pytest.mark.parametrize("text", [
    "- Go to a friend's home with power before the battery runs low.",
    "- Pick a shelter or a friend's home with power.", "- Ask to stay at a relative’s house.",
    "- Go to a hospital, a shelter, or the home of a friend who has electricity.",
    "- Your backup battery will not last long enough.",
    # Real plans from Gemini that the check used to reject.
    "- Contact friends, family, or neighbors outside the storm zone to ask if you can stay at their home with power.",
    "- Contact a friend, family member, or neighbor who has power and ask if you can stay at their home.",
])
def test_moving_somewhere_is_allowed(text):
    plan.check_plan(text, "many_days")


@pytest.mark.parametrize("low,high,status", [(10, 40, "runs_out"), (1, 40, "at_risk"),
                                             (0, 2, "covered"), (0, 91, "many_days")])
def test_every_prompt_forbids_staying_home_and_asks_for_a_place_with_power(low, high, status):
    r = dict(result("home_o2_everflo", "jackery_explorer_1000", low, high), status=status)
    p = plan.build_prompt(r, "Cheboygan")
    assert "Never suggest staying home" in p and "place with power" in p
    assert not plan.DIGIT.search(p)


@pytest.mark.parametrize("text", ["", "   ", "x" * 2000, None])
def test_empty_or_huge_plans_are_rejected(text):
    with pytest.raises(ValueError):
        plan.check_plan(text, "covered")


def test_every_device_and_battery_kind_has_a_plain_name():
    from src.runway_screen import load_rows
    assert {r["category"] for r in load_rows()} <= set(plan.KIND)


@pytest.mark.parametrize("text", ["- You are safe for now.", "- You'll be fine.", "- No need to leave.",
                                  "- You’re safe.", "- You’ll be okay.", "- You should be fine.",
                                  "- You are perfectly safe."])
def test_reassurance_is_rejected_even_when_covered(text):
    with pytest.raises(ValueError, match="safe"):
        plan.check_plan(text, "covered")


@pytest.mark.parametrize("status", list(plan.STATUS_TEXT))
def test_our_own_plan_passes_the_same_check_and_is_labelled_as_ours(status):
    ours = plan.our_plan(status)
    checked = plan.check_plan("\n".join(f"- {s}" for s in ours["steps"]), status)
    assert checked["steps"] == ours["steps"] and 4 <= len(ours["steps"]) <= 6
    assert "place with power" in ours["steps"][0]
    assert ours["emergency_line"] == EMERGENCY_LINE
    assert (ours["written_by"], checked["written_by"]) == ("us", "ai")


def test_prompt_command_also_returns_our_plan_for_that_result(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(
        {"device_id": "home_o2_everflo", "battery_id": "jackery_explorer_1000",
         "outage_low": 3.1, "outage_high": 90.5, "fips": "26031"})))
    assert plan.main(["x", "prompt"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "runs_out" and out["fallback"] == plan.our_plan("runs_out")


def test_rejection_says_which_words_caused_it():
    with pytest.raises(ValueError, match="staying home.*Then stay at home and rest"):
        plan.check_plan("- Charge up.\n- Then stay at home and rest.", "covered")


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
def test_plan_retries():
    r = subprocess.run(["node", "--test", "tests/plan-writer.test.mjs"], cwd=plan.SHAPES.parents[2],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr

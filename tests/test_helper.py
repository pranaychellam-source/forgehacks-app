"""The Python program the web server keeps open must answer just as running each file by itself does."""
import json
import subprocess
import sys

import pytest

from src import helper

BATTERY = {"device_id": "cpap_airsense11", "battery_id": "jackery_explorer_1000", "outage_low": 10, "outage_high": 40}
QUESTIONS = [("runway_screen", "options", ""), ("runway_screen", "result", json.dumps(BATTERY)),
             ("live", "url", '{"fips": "26031"}'), ("live", "estimate", '{"fips": "26031"}'),
             ("plan", "prompt", json.dumps({**BATTERY, "fips": "26031"})), ("live", "url", '{"fips": "1"}')]


@pytest.mark.parametrize("module, command, text", QUESTIONS)
def test_same_answer_as_running_the_file(module, command, text):
    alone = subprocess.run([sys.executable, "-m", f"src.{module}", command], input=text, capture_output=True, text=True)
    line = json.dumps({"module": module, "command": command, "input": text})
    assert json.loads(helper.answer(line)) == json.loads(alone.stdout)


@pytest.mark.parametrize("line", ["not json", "{}", '{"module": "os", "command": "url", "input": ""}'])
def test_a_bad_question_gets_an_error_and_shows_no_details(line):
    assert helper.answer(line) == helper.FAILED

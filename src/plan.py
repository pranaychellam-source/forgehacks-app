"""The AI-written plan: the prompt we send to Gemini, and the safety check on what comes back.

The model only writes words. We give it no numbers, and any digit in its answer is rejected,
so every number on screen still comes from our code. The 911 line is added by us, never by the
model. A plan that tells someone to stay home, or that their backup is long enough, is always
rejected, because an outage can outlast the predicted range.

With "live": true in the request, the plan is for today: the prompt says the power may still be on
and describes in words the county's forecast, which the browser sends as "forecast" (see src/live.py).

When the AI cannot give a plan that passes, the page shows OUR_PLAN, which we wrote ourselves.

The web server (server.js) runs this as a helper, around its call to Gemini:

    echo '{"device_id": "...", "battery_id": "...", "outage_low": 10, "outage_high": 40, "fips": "26031"}' \
        | python3 -m src.plan prompt
    echo '{"text": "...", "status": "runs_out"}' | python3 -m src.plan check
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from src import live
from src.runway_screen import EMERGENCY_LINE, STATUS_TEXT, result

SHAPES = Path(__file__).parent.parent / "public" / "data" / "county_shapes.json"
MAX_CHARS = 1500
# Any digit in any script (\d is Unicode-aware in Python, so Arabic-Indic digits count too).
DIGIT = re.compile(r"\d")
# Never reassure: the predicted range can be badly wrong in a big storm.
ALL_CLEAR = re.compile(
    r"\byou(?:['’]re| are|['’]ll be| (?:will|should|can|may) (?:be|feel)) "
    r"(?:(?:perfectly|completely|totally|very|quite|all|probably) )?(?:safe|fine|ok(?:ay)?)\b"
    r"|\bno need to (?:worry|leave|go)\b",
    re.IGNORECASE,
)
STAY_HOME = re.compile(
    r"\b(stay|remain|wait|shelter)(ing)?\b[^.!?\n]{0,25}\b(home|house|in place|put|where you are|inside|indoors)\b"
    r"|\brid(e|ing) (it|this) out\b"
    r"|\b(safe|fine|okay) (at|in your) home\b"
    r"|(\bno|\bnot|n['’]t) (need|have) to (leave|move|go|evacuate)\b"
    r"|\blong enough\b"
    r"|\bhunker(ing)? down\b|\bsit(ting)? tight\b",
    re.IGNORECASE,
)
# When the power is already out, a step to take "before the storm hits" is too late to follow.
TOO_LATE = re.compile(
    r"\b(before|until|ahead of|when|if)\b (the |this |an? |any |your |you )?"
    r"((ice |winter |next )?(storm|weather|outage|power outage) (even |actually |first )?"
    r"(hits?|arrives?|comes?|starts?|begins?|strikes?|reaches)\b"
    r"|(power|electricity|lights) (goes|go|fails?|cuts?|is lost|shuts?)\b"
    r"|los(e|es|ing) (your )?(power|electricity)\b)",
    re.IGNORECASE,
)
# Good advice that looks like staying home, taken out before the check: going to someone else's home,
# and warning that the backup will "not last long enough". "Their home" is only allowed after "you can"
# or "ask to", where it must be someone else's: "they should stay in their home" is still rejected.
ALLOWED = re.compile(
    r"\b(friend|relative|neighbou?r|family member|loved one)s?['’]s? (home|house)\b"
    r"|\bhome of an? (friend|relative|neighbou?r|family member|loved one)\b"
    r"|\b(you (can|could|may|might)|ask(ing)? to) (stay|wait) (with them )?(at|in) their (home|house|place)\b"
    r"|(\bnot|n['’]t) (last |be )?long enough\b",
    re.IGNORECASE,
)

# Product names carry model numbers ("Explorer 1000"), so the prompt names the kind of machine.
KIND = {
    "oxygen": "an oxygen concentrator", "cpap": "a CPAP machine", "bipap": "a BiPAP machine",
    "ventilator": "a home ventilator", "wheelchair": "a power wheelchair", "fridge": "a fridge that keeps insulin cold",
    "power_station": "a portable power station", "cpap_battery": "a CPAP backup battery",
    "device_battery": "the machine's own battery",
}
SITUATION = {
    "runs_out": "Their backup battery will most likely run out before the power comes back.",
    "at_risk": "Their backup battery may run out before the power comes back.",
    "many_days": "The outage could last many days, longer than their backup battery.",
    "covered": "Their backup battery covers the likely outage, but outages can last longer than predicted.",
}
MUST = {
    "runs_out": "The plan must tell them to move early to a place with power, such as a hospital, "
                "a warming centre or shelter, or a friend's home with power, before the battery runs low.",
    "at_risk": "The plan must tell them to get ready to move to a place with power, such as a hospital, "
               "a warming centre or shelter, or a friend's home with power, and to go before the battery runs low.",
    "many_days": "The plan must warn that the outage could last many days, and tell them to arrange a place "
                 "with power now, such as a hospital, a warming centre or shelter, or a friend's home with "
                 "power, and to go before the battery runs low.",
    "covered": "The plan must tell them to keep the backup charged, to choose a place with power they can go "
               "to, such as a hospital, a warming centre or shelter, or a friend's home with power, and to go "
               "there before the battery runs low.",
}

# Written by us, not AI. Shown, and labelled that way, when the AI gives no usable plan.
_CALL = ("Call your doctor or your equipment supplier. Ask what to do if the machine loses power, and "
         "whether they can lend you more backup.")
_PACK = ("Pack the machine, its cords and chargers, the backup battery, medicines, and a list of your "
         "doctors and supplies.")
_CHARGE = "Charge the backup battery, the machine and your phones wherever there is power."
_TELL = "Tell a friend or neighbor where you are going, and ask them to check on you."
_PLACE = "such as a hospital, a shelter with power, or a friend's home that has power"
OUR_PLAN = {
    "runs_out": [f"Choose a place with power to go to now, {_PLACE}. Call first to check they have power.",
                 _CALL, _PACK, _TELL,
                 "Leave early, well before the battery runs low. Do not wait for the power to come back."],
    "at_risk": [f"Choose a place with power to go to, {_PLACE}. Call now to check they have power.",
                _CALL, _CHARGE, _PACK, _TELL,
                "Go before the battery runs low. Do not wait for the power to come back."],
    "many_days": [f"This outage could last many days. Arrange a place with power now, {_PLACE}.",
                  _CALL, _CHARGE, _PACK, _TELL,
                  "Go before the battery runs low. Do not count on the backup to last until the power is back."],
    "covered": [f"Outages can last longer than predicted. Choose a place with power to go to, {_PLACE}.",
                _CALL, _CHARGE, _PACK, _TELL,
                "Go before the battery runs low, even if you expect the power back soon."],
}


def county_name(fips, path=SHAPES):
    """The county's name from our own map file, so nothing the visitor types reaches the prompt."""
    for c in json.loads(Path(path).read_text())["counties"]:
        if c["fips"] == fips:
            return c["name"]
    raise ValueError("Unknown county")


def today_words(fips, forecast):
    """The forecast in words, or None: a plan without the weather is better than no plan."""
    try:
        return live.weather_words(live.weather_features(fips, forecast, datetime.now(timezone.utc)))
    except live.ForecastError:
        return None


def build_prompt(r, county, today=False, weather=None):
    """The words we send to Gemini for one runway result. Contains no numbers on purpose.
    today: the family is planning for an outage that has not happened, with this weather."""
    now = ("The storm has already hit and the power in their home is already out. Every step must be something "
           "they can do now, during the outage. Do not write about getting ready before the storm or before "
           "the power goes out.\n\n")
    if today:
        now = ("This is a plan for today, in case a major power outage starts now. The power may still be on, "
               "and nobody knows whether it will go out, so do not say that it is out or that an outage is "
               "coming. Say what to get ready today while the power is on, and what to do if it goes out. "
               + (f"The weather there in the coming hours: {weather}. Make the steps fit this weather. "
                  if weather else "") + "\n\n")
    return (
        "You are helping a family in the United States prepare for a storm power outage. "
        f"Someone in their home uses {KIND[r['device']['category']]}, with {KIND[r['battery']['category']]} as backup. "
        f"They live in {county} County, Michigan. {'If a major outage started now: ' if today else ''}{SITUATION[r['status']]}\n\n"
        f"{now}"
        "Write a short, calm plan of four to six steps they can follow now, while phones still work. "
        f"{MUST[r['status']]}\n\n"
        "Never suggest staying home or waiting it out, and never say the backup is long enough "
        "or that they are safe. "
        "When you mention someone else's home, write \"a friend's home\", never \"their home\". "
        "Do not mention staying or waiting at home at all, not even to warn against it.\n\n"
        "Rules: one step per line, each line starting with \"- \". Plain words a worried person can "
        "follow. Do not write any numbers, digits, times, phone numbers or amounts. Do not give medical "
        "advice or change any medical settings; say to ask their doctor or equipment supplier instead. "
        "Do not mention emergency numbers; we add that line ourselves. No heading, no greeting."
    )


def _found(match, text):
    """The rejected words with a little around them, for the server's log."""
    return " ".join(text[max(0, match.start() - 40):match.end() + 40].split())


def our_plan(status):
    return {"steps": OUR_PLAN[status], "emergency_line": EMERGENCY_LINE, "written_by": "us"}


def check_plan(text, status, power_out=False):
    """The plan's steps if the text is safe to show, else a ValueError saying why not.
    power_out: the plan is for an outage that has already begun."""
    if status not in STATUS_TEXT:
        raise ValueError("Unknown status")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The plan was empty")
    if len(text) > MAX_CHARS:
        raise ValueError("The plan was too long")
    for pattern, words, why in (
            (DIGIT, text, "The plan contained numbers"),
            (ALL_CLEAR, text, "The plan said they are safe"),
            (STAY_HOME, ALLOWED.sub("", text), "The plan suggested staying home or relying on the backup"),
            *([(TOO_LATE, text, "The plan talked as if the power was still on")] if power_out else [])):
        if match := pattern.search(words):
            raise ValueError(f'{why}: "...{_found(match, words)}..."')
    steps = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip() for line in text.splitlines()]
    steps = [s.replace("**", "") for s in steps if s]
    return {"steps": steps, "emergency_line": EMERGENCY_LINE, "written_by": "ai"}


def main(argv):
    try:
        req = json.load(sys.stdin)
        if argv[1:] == ["prompt"]:
            r = result(req["device_id"], req["battery_id"], req["outage_low"], req["outage_high"])
            name, today = county_name(req["fips"]), req.get("live") is True
            words = today_words(req["fips"], req.get("forecast")) if today else None
            out = {"prompt": build_prompt(r, name, today, words), "status": r["status"], "power_out": not today,
                   "fallback": our_plan(r["status"])}
        elif argv[1:] == ["check"]:
            out = check_plan(req["text"], req["status"], req.get("power_out") is True)
        else:
            raise ValueError("Use 'prompt' or 'check'")
    except KeyError as e:
        print(json.dumps({"error": f"Missing: {e.args[0]}"}))
        return 1
    except (ValueError, TypeError, AttributeError, json.JSONDecodeError) as e:
        print(json.dumps({"error": str(e)}))
        return 1
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

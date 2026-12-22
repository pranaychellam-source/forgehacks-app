"""The AI-written plan: the prompt we send to Gemini, and the safety check on what comes back.

The model only writes words. We give it no numbers, and any digit in its answer is rejected,
so every number on screen still comes from our code. The 911 line is added by us, never by the
model. A plan that tells someone to stay home, or that their backup is long enough, is always
rejected, because an outage can outlast the predicted range.

The web server (server.js) runs this as a helper, around its call to Gemini:

    echo '{"device_id": "...", "battery_id": "...", "outage_low": 10, "outage_high": 40, "fips": "26031"}' \
        | python3 -m src.plan prompt
    echo '{"text": "...", "status": "runs_out"}' | python3 -m src.plan check
"""
import json
import re
import sys
from pathlib import Path

from src.runway_screen import EMERGENCY_LINE, STATUS_TEXT, result

SHAPES = Path(__file__).parent.parent / "public" / "data" / "county_shapes.json"
MAX_CHARS = 1500
# Any digit in any script (\d is Unicode-aware in Python, so Arabic-Indic digits count too).
DIGIT = re.compile(r"\d")
# Never reassure: the predicted range can be badly wrong in a big storm.
ALL_CLEAR = re.compile(r"\byou(?:'re| are| will be|'ll be) (?:safe|fine|ok(?:ay)?)\b|\bno need to (?:worry|leave|go)\b", re.IGNORECASE)
STAY_HOME = re.compile(
    r"\b(stay|remain|wait|shelter)(ing)?\b[^.!?\n]{0,25}\b(home|house|in place|put|where you are|inside|indoors)\b"
    r"|\brid(e|ing) (it|this) out\b"
    r"|\b(safe|fine|okay) (at|in your) home\b"
    r"|(\bno|\bnot|n['’]t) (need|have) to (leave|move|go|evacuate)\b"
    r"|\blong enough\b",
    re.IGNORECASE,
)
# Good advice that looks like the above, taken out before the check: going to someone else's home,
# and warning that the backup will "not last long enough".
ALLOWED = re.compile(
    r"\b(friend|relative|neighbou?r|family member|loved one)s?['’]s? (home|house)\b"
    r"|\bhome of an? (friend|relative|neighbou?r|family member|loved one)\b"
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


def county_name(fips, path=SHAPES):
    """The county's name from our own map file, so nothing the visitor types reaches the prompt."""
    for c in json.loads(Path(path).read_text())["counties"]:
        if c["fips"] == fips:
            return c["name"]
    raise ValueError("Unknown county")


def build_prompt(r, county):
    """The words we send to Gemini for one runway result. Contains no numbers on purpose."""
    return (
        "You are helping a family in the United States prepare for a storm power outage. "
        f"Someone in their home uses {KIND[r['device']['category']]}, with {KIND[r['battery']['category']]} as backup. "
        f"They live in {county} County, Michigan. {SITUATION[r['status']]}\n\n"
        "Write a short, calm plan of four to six steps they can follow now, while phones still work. "
        f"{MUST[r['status']]}\n\n"
        "Never suggest staying home or waiting it out, and never say the backup is long enough "
        "or that they are safe. "
        "Do not mention staying or waiting at home at all, not even to warn against it.\n\n"
        "Rules: one step per line, each line starting with \"- \". Plain words a worried person can "
        "follow. Do not write any numbers, digits, times, phone numbers or amounts. Do not give medical "
        "advice or change any medical settings; say to ask their doctor or equipment supplier instead. "
        "Do not mention emergency numbers; we add that line ourselves. No heading, no greeting."
    )


def check_plan(text, status):
    """The plan's steps if the text is safe to show, else a ValueError saying why not."""
    if status not in STATUS_TEXT:
        raise ValueError("Unknown status")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The plan was empty")
    if len(text) > MAX_CHARS:
        raise ValueError("The plan was too long")
    if DIGIT.search(text):
        raise ValueError("The plan contained numbers")
    if ALL_CLEAR.search(text):
        raise ValueError("The plan said they are safe")
    if STAY_HOME.search(ALLOWED.sub("", text)):
        raise ValueError("The plan suggested staying home or relying on the backup")
    steps = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip() for line in text.splitlines()]
    steps = [s.replace("**", "") for s in steps if s]
    return {"steps": steps, "emergency_line": EMERGENCY_LINE}


def main(argv):
    try:
        req = json.load(sys.stdin)
        if argv[1:] == ["prompt"]:
            r = result(req["device_id"], req["battery_id"], req["outage_low"], req["outage_high"])
            out = {"prompt": build_prompt(r, county_name(req["fips"])), "status": r["status"]}
        elif argv[1:] == ["check"]:
            out = check_plan(req["text"], req["status"])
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

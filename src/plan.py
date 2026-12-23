"""The AI-written plan: the prompt we send to Gemini, and the safety check on what comes back.

The model only writes words. We give it no numbers, and any digit in its answer is rejected,
so every number on screen still comes from our code. Where a hospital, a phone number or the battery's
hours belong, it writes a marker such as [HOSPITAL], and our code puts in the real fact (src/places.py and
src/runway.py). A plan that skips those markers is too general and is rejected. The 911 line is added by us, never by the
model. A plan that tells someone to stay home, or that their backup is long enough, is always
rejected, because an outage can outlast the predicted range.

With "live": true in the request, the plan is for today: the prompt says the power may still be on
and describes in words the county's forecast, which the browser sends as "forecast" (see src/live.py).

When the AI cannot give a plan that passes, the page shows our_plan, which we wrote ourselves.

The web server (server.js) runs this as a helper, around its call to Gemini:

    echo '{"device_id": "...", "battery_id": "...", "outage_low": 10, "outage_high": 40, "fips": "26031"}' \
        | python3 -m src.plan prompt
    echo '{"text": "...", "status": "runs_out", "facts": {...}}' | python3 -m src.plan check
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from src import live, places, plan_rules
from src.runway_screen import EMERGENCY_LINE, STATUS_TEXT, result

SHAPES = Path(__file__).parent.parent / "public" / "data" / "county_shapes.json"
MAX_CHARS = 2000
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
# During an outage every minute on the battery counts, so no trying it out. Glucose test strips are fine.
WASTES_BATTERY = re.compile(
    r"\btest(?:ing)?\b(?! (?:strips?|kits?|supplies)\b)|\b(?:trial|practice|dry|test) run\b|\bpractic(?:e|ing)\b"
    r"|\btry(?:ing)? (?:out|(?:running|using|plugging)\b[^.!?\n]{0,40}\b(?:battery|backup|power station))\b"
    r"|\b(?:see|find out|check) how (?:long|well) (?:it|the|your)\b[^.!?\n]{0,40}\b(?:runs?|lasts?|works?)\b",
    re.IGNORECASE,
)
# "check how many hours your backup gives you [BATTERY_TIME]" stops making sense once the hours are filled in.
GARBLED_TIME = re.compile(r"\bhow (?:many|much|long)\b[^.!?,;:\n]*\[BATTERY_TIME\]", re.IGNORECASE)
# Only our code may name a place: the AI could name one that has closed or never existed.
NAMED_PLACE = re.compile(
    r"\b[A-Z][\w.'’&-]*(?: (?:(?:of|the|and|&) )*[A-Z][\w.'’&-]*)* "
    r"(?:Hospital|Medical Cent(?:er|re)|Health(?:care)?(?: System| Cent(?:er|re))?|Clinic|Church|School|Library|"
    r"Shelter|Community Cent(?:er|re)|Senior Cent(?:er|re)|Warming Cent(?:er|re)|Fire Station)\b"
    r"|\bRed Cross\b|\bSalvation Army\b")
# We cannot know whether any place is open or has power right now.
SAYS_OPEN = re.compile(
    r"\[(?:BACKUP_)?HOSPITAL\] (?:is|are|has|have|will|can|stays?|remains?)\b"
    r"|\b(?:hospital|shelter|warming cent(?:er|re))s? (?:is|are|has|have|will|stays?|remains?) "
    r"(?:\w+ )?(?:open|power|room|ready)\b", re.IGNORECASE)
SAYS_OPEN_OK = re.compile(r"\b(?:ask|asking|check|confirm|find out|if|whether|which|see)\b", re.IGNORECASE)
# Frozen insulin should not be used (FDA), so a plan may only mention it to say so.
FROZEN = re.compile(r"\b(?:frozen|froze|thaw(?:s|ed)?)\b", re.IGNORECASE)
FROZEN_OK = re.compile(r"\b(?:do not|don['’]t|never|must not|should not|throw|discard|more insulin|new insulin|replac\w+)\b", re.IGNORECASE)
# The nearest hospital is often inside the county, so "get out of the county" contradicts the next step.
LEAVES_COUNTY = re.compile(
    r"\b(?:out of|outside(?: of)?|away from|leav(?:e|ing)|beyond|exit(?:ing)?) "
    r"(?:the |your |this |(?-i:[A-Z][\w.'’-]* ){1,3})(?:county|area|region)\b", re.IGNORECASE)
SETTINGS = re.compile(
    r"\b(?:lower|reduc|rais|increas|decreas|chang|adjust|set|switch|turn|disabl|disconnect|unplug|remov|skip|stop)"
    r"(?:e|es|ing|ting|ping|s)?\b[^.!?\n]{0,30}"
    r"\b(?:flow|settings?|oxygen level|pressure|humidifier|humidity|heated tub\w+|dos(?:e|age))\b"
    r"|\bwithout (?:using )?(?:the |your |its |a )?(?:heated )?humidifier\b", re.IGNORECASE)
# The leaving time is a limit, so "do not leave [LEAVE_TIME]" or "wait until [LEAVE_TIME]" would turn it around.
LATE_LEAVING = re.compile(r"(?:\bnot|n['’]t|\buntil|\bafter|\bwait(?:ing)?)\b[^.!?;,\n]{0,30}\[LEAVE_TIME\]", re.IGNORECASE)
_GO = r"\b(?:leave|leaving|go|going|move|moving|head|heading|way|depart|set off|set out|travel|drive|out the door|get out|on the road|in the car|on the way)\b"
LEAVING = re.compile(rf"{_GO}[^.!?\n]*\[LEAVE_TIME\]|\[LEAVE_TIME\][^.!?\n]*{_GO}", re.IGNORECASE)
# Words that make it fine only when they come just before: asking about a change, or saying not to make one.
# "Turn it off, and call your doctor if you need help" still tells them to turn it off.
SETTINGS_OK = re.compile(
    r"\bask(?:ing)?\b(?:(?!\bthen\b)[^;.])*\b(?:whether|if|about|before|how|what)\b(?:(?!\bthen\b)[^;.])*$"
    r"|(?:\bnot|n['’]t|\bnever|\bwithout|\bbefore)(?: \w+){0,2} $", re.IGNORECASE)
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
                "a warming center or shelter, or a friend's home with power, before the battery runs low.",
    "at_risk": "The plan must tell them to get ready to move to a place with power, such as a hospital, "
               "a warming center or shelter, or a friend's home with power, and to go before the battery runs low.",
    "many_days": "The plan must warn that the outage could last many days, and tell them to arrange a place "
                 "with power now, such as a hospital, a warming center or shelter, or a friend's home with "
                 "power, and to go before the battery runs low.",
    "covered": "The plan must tell them to keep the backup charged, to choose a place with power they can go "
               "to, such as a hospital, a warming center or shelter, or a friend's home with power, and to go "
               "there before the battery runs low.",
}

# ---------- what makes each plan different ----------

# The AI writes these markers where a real place, number or time belongs, and our code swaps in the facts.
# So a plan can name a hospital and a battery's hours while the AI still never writes a name or a number.
MARKERS = {
    "HOSPITAL": "the nearest hospital we know of, by name, town and phone number",
    "BACKUP_HOSPITAL": "a second hospital in another town, in case the first has no power or no room",
    "HELPLINE": "the free helpline that knows which warming centers and shelters are open",
    "BATTERY_TIME": "how long their backup runs the machine. It reads like a length of time, as in: "
                    "your backup gives you [BATTERY_TIME]",
    "LEAVE_TIME": "when they should already be on their way. It reads like a time limit, as in: "
                  "leave [LEAVE_TIME]",
}
REQUIRED = ("HOSPITAL", "HELPLINE", "BATTERY_TIME", "LEAVE_TIME")
MARKER = re.compile(r"\[([^\]\n]*)\]")

# True things about each machine that the AI may use, and our own steps use too. Every fact is general advice
# from the source beside it. Nothing here tells anyone to change a machine's settings.
LUNG = "https://www.lung.org/blog/power-outage-preparation"
FAMILY_DOCTOR = "https://familydoctor.org/how-to-survive-an-extended-power-outage-with-home-medical-equipment"
FDA_INSULIN = ("https://www.fda.gov/drugs/emergency-preparedness-drugs/"
               "information-regarding-insulin-storage-and-switching-between-products-emergency")
ABOUT = {
    "oxygen": {
        "facts": "Oxygen suppliers can provide backup oxygen tanks that work without electricity. "
                 "Keep oxygen away from candles, gas stoves and any open flame.",
        "step": "Call your oxygen supplier and ask for backup tanks that work without electricity. Keep oxygen "
                "away from candles and any open flame.",
        "pack": "Pack the oxygen machine, its power cord, the tubing, the backup battery and your medicines.",
        "sources": [LUNG, FAMILY_DOCTOR]},
    "cpap": {
        "facts": "It is used during sleep, so what matters is having power every night. If the machine has a "
                 "humidifier, it needs distilled water.",
        "step": "Call your sleep doctor or CPAP supplier and ask what to do on a night when the machine has no power.",
        "pack": "Pack the CPAP, its mask, hose and power cord, the backup battery, distilled water if you use the "
                "humidifier, and your medicines.",
        "sources": [LUNG]},
    "bipap": {
        "facts": "If the machine has a humidifier, it needs distilled water.",
        "step": "Call your doctor or BiPAP supplier and ask what to do if the machine loses power.",
        "pack": "Pack the BiPAP, its mask, hose and power cord, the backup battery, distilled water if you use the "
                "humidifier, and your medicines.",
        "sources": [LUNG]},
    "ventilator": {
        "facts": "People on a ventilator should keep a handheld resuscitation bag within reach, and move to a "
                 "hospital or a shelter with reliable power if the batteries may fall short.",
        "step": "Keep the handheld resuscitation bag within reach the whole time, and call your ventilator supplier "
                "to say your power is at risk.",
        "pack": "Pack the ventilator, its tubing, power cord and every charged battery, the resuscitation bag and "
                "your medicines.",
        "sources": [LUNG, FAMILY_DOCTOR]},
    "wheelchair": {
        "facts": "The backup recharges the chair's own battery. A lightweight manual wheelchair is a useful spare.",
        "step": "Ask your wheelchair supplier, a friend or a neighbor whether you can borrow a manual wheelchair as "
                "a spare.",
        "pack": "Pack the chair's charger, the backup battery and your medicines.",
        "sources": [FAMILY_DOCTOR]},
    "fridge": {
        "facts": "A closed fridge stays cold for longer, so open the door as little as possible. Insulin should be "
                 "kept as cool as possible but must not freeze. Insulin that has frozen must not be used, even after "
                 "it thaws. A pharmacist can say whether insulin that got warm is still good. The fridge itself stays "
                 "behind: only the insulin travels, in a cooler, so what they need is space in a working fridge.",
        "step": "Open the fridge as little as you can. Keep the insulin cool but never let it freeze, and do not "
                "use it if it has frozen. If it got warm, ask your pharmacist whether it is still good.",
        "pack": "Pack the insulin in a cooler, wrapped so it does not touch the ice packs, with your other "
                "medicines and supplies.",
        "sources": [FAMILY_DOCTOR, FDA_INSULIN]},
}
# These people should reach a hospital first. For the others a home or a warming center with power is a better
# first choice, and the hospital is the place to ask when that fails.
NEED = {"cpap": "plug in there", "wheelchair": "charge there", "fridge": "keep the insulin in a fridge there"}
HOSPITAL_FIRST = {"oxygen", "bipap", "ventilator"}

# The questions on the page. Each answer is one of these words, so nothing a visitor types reaches the AI.
ANSWERS = {"ride": {"yes", "no"}, "company": {"alone", "with_someone"}, "tank": {"yes", "no"}}
TOLD_US = {
    ("ride", "no"): "They have no car or ride. The plan must tell them to arrange a ride now, naming who to ask.",
    ("ride", "yes"): "They have a car or a ride.",
    ("company", "alone"): "The person who uses the machine is alone. The plan must have someone come to them, or "
                          "check on them, and must not assume a helper is there.",
    ("company", "with_someone"): "Someone else is with the person who uses the machine. Share out the jobs: one "
                                 "makes the calls while the other packs.",
    ("tank", "yes"): "They have a spare oxygen tank. The plan must say to put it where they can reach it and to "
                     "take it with them.",
    ("tank", "no"): "They have no spare oxygen tank. The plan must tell them to ask their oxygen supplier for one.",
}
# An answer the plan must act on, and words that show it did.
MUST_MENTION = {
    ("ride", "no"): r"\b(rides?|drives?|driving|transport\w*|picks? you up|lift)\b",
    ("company", "alone"): r"\b(friends?|neighbou?rs?|relatives?|family|someone|loved ones?)\b",
    ("tank", "yes"): r"\b(tanks?|cylinders?)\b",
    ("tank", "no"): r"\b(tanks?|cylinders?)\b",
}

SLEEP_HOURS = 8  # our assumption for how long a CPAP runs each night


def read_answers(req, category):
    """The visitor's answers we know the meaning of. A blank answer is left out; an unknown one is refused."""
    out = {}
    for name, allowed in ANSWERS.items():
        value = req.get(name)
        if value in (None, "") or (name == "tank" and category != "oxygen"):
            continue
        if not isinstance(value, str) or value not in allowed:
            raise ValueError(f"Unknown answer: {name}")
        out[name] = value
    return out


def _plural(n, word):
    return f"{n:g} {word}{'' if n == 1 else 's'}"


def battery_time(r):
    hours = r["hours"]
    text = "about " + (_plural(round(hours, 1), "hour") if hours >= 1 else _plural(round(hours * 60), "minute"))
    if r["device"]["category"] == "wheelchair":
        return text + " of charging"
    nights = int(hours // SLEEP_HOURS)
    if r["device"]["category"] == "cpap":
        return text + (f" ({_plural(nights, 'night')} of sleep)" if nights else " (less than one night of sleep)")
    return text


def leave_time(r):
    """Our rule: be on the way by the time half the backup is used, rounded down. A CPAP is only used at night,
    so for that it is before the first night the backup cannot cover."""
    category = r["device"]["category"]
    if category == "wheelchair":
        return "while the chair's own battery is still well charged"
    if category == "cpap":
        nights = int(r["hours"] // SLEEP_HOURS)
        nth = {1: "your second night", 2: "your third night", 3: "your fourth night"}
        return f"before {nth.get(nights, f'night {nights + 1}')} without power" if nights else "before bedtime"
    half = r["hours"] / 2
    if half < 0.5:
        return "as soon as the machine switches to the backup"
    left = (_plural(int(half * 2) / 2, "hour") if half >= 1 else "30 minutes")
    return f"within {left} of the machine switching to the backup"


def leave_why(category):
    """The rule in leave_time, in words, for the "Why this answer?" panel."""
    if category == "wheelchair":
        return "When to leave is our own rule: go while the chair can still get you there."
    if category == "cpap":
        return ("When to leave is our own rule: go before the first night your backup cannot cover. We count "
                f"{SLEEP_HOURS} hours of sleep a night.")
    return "When to leave is our own rule: be on your way by the time half your backup is used."


def duration_words(hours):
    """How long the backup lasts, in words with no numbers, so the AI can judge how urgent this is."""
    for limit, words in ((1, "less than an hour"), (4, "a few hours, not even one night"),
                         (8, "part of a day, but not a full night"), (24, "about a night, but not a full day")):
        if hours < limit:
            return words
    return "more than a day"


def facts_for(r, fips):
    """What each marker turns into. The first time a place or helpline comes up it carries its phone number."""
    first, second = places.hospitals_for(fips)

    def hospital(h):
        name = h["name"] if h["city"].lower() in h["name"].lower() else f"{h['name']} in {h['city']}"
        return [f"{name} ({h['phone']})" if h["phone"] else name, name]
    help_name = places.HELPLINE["name"]
    return {"HOSPITAL": hospital(first), "BACKUP_HOSPITAL": hospital(second),
            "HELPLINE": [f"{help_name} (dial {places.HELPLINE['phone']})", help_name],
            "BATTERY_TIME": [battery_time(r)] * 2, "LEAVE_TIME": [leave_time(r)] * 2}


# Small words the AI puts before a marker that the fact already has: "leave by [within 1 hour ...]".
EXTRA_WORDS = [
    # "call [HOSPITAL] at [HOSPITAL]", or "at their phone number": the fact already carries the number.
    (re.compile(r"\[(HOSPITAL|BACKUP_HOSPITAL|HELPLINE)\](?:(?:,? (?:at|in|on|by calling|by phone at) |,? ?\()"
                r"(?:\[\1\]|(?:their|the|its|this) (?:phone )?number)\)?)+", re.I), r"[\1]"),
    (re.compile(r"\b(?:your|the|those|these) \[BATTERY_TIME\]", re.I), "[BATTERY_TIME]"),
    (re.compile(r"\b(?:(?:by|within|before|in|at|no later than|about|around) )+\[LEAVE_TIME\]", re.I), "[LEAVE_TIME]"),
    # "more than" and "at least" would promise hours the battery may not have.
    (re.compile(r"\b(?:(?:about|around|roughly|approximately|only about|more than|at least|over|up to) )+\[BATTERY_TIME\]",
                re.I), "[BATTERY_TIME]"),
    (re.compile(r"\bthe \[(HOSPITAL|BACKUP_HOSPITAL|HELPLINE)\]", re.I), r"[\1]"),
]


def fill(steps, facts):
    """Put the real facts where the markers are."""
    seen = set()

    def swap(m):
        name = m[1]
        text = facts[name][name in seen]
        seen.add(name)
        return text
    out = []
    for step in steps:
        for extra, marker in EXTRA_WORDS:
            step = extra.sub(marker, step)
        step = MARKER.sub(swap, step)
        out.append(step[:1].upper() + step[1:])
    return out


# Written by us, not AI. Shown, and labelled that way, when the AI gives no usable plan.
OPENING = {
    "runs_out": "Your backup gives you [BATTERY_TIME] and will likely run out first. Leave [LEAVE_TIME]. Do not "
                "wait for the power to come back.",
    "at_risk": "Your backup gives you [BATTERY_TIME] and may run out first. Leave [LEAVE_TIME]. Do not wait for "
               "the power to come back.",
    "many_days": "This outage could last many days, and your backup gives you [BATTERY_TIME]. Leave [LEAVE_TIME].",
    "covered": "Outages can last longer than predicted, and your backup gives you [BATTERY_TIME]. If the power is "
               "still out, leave [LEAVE_TIME].",
}


def our_steps(status, category, answers=None, today=False):
    """Our own plan, with markers still in it, so it can be put through the same check as the AI's."""
    answers, about = answers or {}, ABOUT[category]
    if category in HOSPITAL_FIRST:
        where = ("Choose a place with power to go to now. Call [HOSPITAL] and ask if they have power and can take "
                 "you with your machine. If not, try [BACKUP_HOSPITAL], or ask [HELPLINE] which shelters with "
                 "power are open.")
    else:
        where = ("Choose a place with power to go to now. Try a friend's home first, then ask [HELPLINE] which "
                 "warming centers or shelters with power are open. If neither works, call [HOSPITAL] and ask if "
                 f"you can {NEED[category]}.")
    ride = ("Call a friend or neighbor now and ask for a ride. If nobody can drive you, ask [HELPLINE] about "
            "transport." if answers.get("ride") == "no" else None)
    tell = {"alone": "Ask a friend or neighbor to come over now, and to keep checking on you until you have left.",
            "with_someone": "Share the jobs: one of you makes the calls while the other packs. Tell a friend or "
                            "neighbor where you are going."}.get(
        answers.get("company"), "Tell a friend or neighbor where you are going, and ask them to check on you.")
    opening = OPENING[status]
    if today:  # the power may still be on
        opening = opening.replace(" Leave [LEAVE_TIME]", " If the power goes out, leave [LEAVE_TIME]")
        tell = tell.replace("come over now", "come over if the power goes out")
    step = about["step"]
    if answers.get("tank") == "yes":
        step = ("Put your spare oxygen tank where you can reach it, and take it with you. Call your oxygen supplier "
                "about more tanks, and keep oxygen away from any open flame.")
    pack = about["pack"] + " Charge the battery and your phones wherever there is power."
    return [s for s in (opening, where, ride, step, pack, tell) if s]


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


def build_prompt(r, county, today=False, weather=None, answers=None):
    """The words we send to Gemini for one runway result. Contains no numbers on purpose.
    today: the family is planning for an outage that has not happened, with this weather."""
    category = r["device"]["category"]
    now = ("The storm has already hit and the power in their home is already out. Every step must be something "
           "they can do now, during the outage. Do not write about getting ready before the storm or before "
           "the power goes out. Save the battery: do not tell them to test it or try it out.\n\n")
    if today:
        now = ("This is a plan for today, in case a major power outage starts now. The power may still be on, "
               "and nobody knows whether it will go out, so do not say that it is out or that an outage is "
               "coming. Say what to get ready today while the power is on, and what to do if it goes out. "
               + (f"The weather there in the coming hours: {weather}. Make the steps fit this weather. "
                  if weather else "") + "\n\n")
    where = ("The first place to try is [HOSPITAL], then [BACKUP_HOSPITAL], then a shelter found through [HELPLINE]."
             if category in HOSPITAL_FIRST else
             "The first places to try are a friend's home with power, then a warming center or shelter found "
             f"through [HELPLINE]. If those fail, they can ask [HOSPITAL] whether they can {NEED[category]}.")
    told = "".join(f"- {TOLD_US[a]}\n" for a in (answers or {}).items())
    return (
        "You are helping a family in the United States prepare for a storm power outage. "
        f"Someone in their home uses {KIND[category]}, with {KIND[r['battery']['category']]} as backup. "
        f"They live in {county} County, Michigan. {'If a major outage started now: ' if today else ''}{SITUATION[r['status']]} "
        f"The backup runs the machine for {duration_words(r['hours'])}.\n\n"
        + (f"What they told us:\n{told}\n" if told else "") +
        f"What is true about this machine: {ABOUT[category]['facts']}\n\n"
        f"{now}"
        "Write a calm plan of five or six steps for this family, in the order they should do them. "
        f"{MUST[r['status']]}\n\n"
        "Make it theirs. Every step must be about this machine, this backup, this county or what they told us. "
        "Leave out anything that would be the same for any family in any outage. Say who to call and exactly what "
        "to ask them. One or two short sentences a step.\n\n"
        "You do not know any place names, phone numbers, hours or times, so write these markers, in capital "
        "letters with the square brackets, and our computer will put in the real facts:\n"
        + "".join(f"- [{name}]: {what}\n" for name, what in MARKERS.items()) +
        "The hospital and helpline markers already carry the phone number, so write each marker once in a step, never "
        "\"at [HOSPITAL]\" or \"at their number\" after it. [BATTERY_TIME] already starts with \"about\". Every step must "
        "agree with the others. The hospitals may be inside the county, so never tell them to leave the county or the "
        "area.\n"
        "Use " + ", ".join(f"[{m}]" for m in REQUIRED) + " at least once each. "
        f"{where} We do not know whether any place has power, is open or has room, so tell them to call and ask "
        "first, and never say that a place is open or ready for them. Never name a hospital, shelter, company or "
        "organization yourself. Use no other markers.\n\n"
        "Never suggest staying home or waiting it out, and never say the backup is long enough "
        "or that they are safe. "
        "When you mention someone else's home, write \"a friend's home\", never \"their home\". "
        "Do not mention staying or waiting at home at all, not even to warn against it.\n\n"
        "[LEAVE_TIME] is a complete time limit: put nothing after it about when to leave. Do not mention the "
        "machine's settings. Every call must have a purpose: say what to ask, and leave out vague advice such as "
        "asking a doctor any questions.\n\n"
        "Rules: one step per line, each line starting with \"- \". Plain words a worried person can "
        "follow. Do not write any numbers, digits, times, phone numbers or amounts. Do not give medical "
        "advice or change any medical settings; say to ask their doctor or equipment supplier instead. "
        "Do not mention emergency numbers; we add that line ourselves. No heading, no greeting."
    )


def _found(match, text):
    """The rejected words with a little around them, for the server's log."""
    return " ".join(text[max(0, match.start() - 40):match.end() + 40].split())


def our_plan(status, category, facts, answers=None, today=False):
    return {"steps": fill(our_steps(status, category, answers, today), facts),
            "emergency_line": EMERGENCY_LINE, "written_by": "us"}


def _sentences(text):
    return re.split(r"(?<=[.!?])\s+|\n", text)


def _sentence_with(bad, unless, text):
    """The first match of bad in a sentence that does not also have words that make it fine, such as "ask"."""
    return next((m for s in _sentences(text) if (m := bad.search(s)) and not unless.search(s)), None)


def _changes_settings(text):
    """The first place that tells them to change a setting, rather than to ask about it or to leave it alone."""
    return next((m for s in _sentences(text) for m in SETTINGS.finditer(s)
                 if not SETTINGS_OK.search(s[:m.start()])), None)


# Answers the plan must act on (MUST_MENTION), as the panel says them.
ACTED_ON = {
    ("ride", "no"): "talks about getting a ride, because you have none",
    ("company", "alone"): "brings in someone else, because the person is alone",
    ("tank", "yes"): "mentions your spare oxygen tank",
    ("tank", "no"): "mentions getting an oxygen tank, because you have no spare",
}


def checks_passed(text, power_out=False, facts=None, answers=None):
    """The checks a plan has just passed in check_plan, in plain words, for the "Why this answer?" panel.
    Each finishes the sentence "our code checked that it ...". List only what check_plan really checks:
    tests/test_plan.py pairs every line with a plan that check_plan must reject."""
    return [
        "has no numbers written by the AI",
        "does not tell you to stay home or rely on your backup",
        "does not say you are safe",
        "does not name a hospital, shelter or other place the AI came up with",
        "does not say a place is open or ready for you",
        "does not tell you to leave the county, because the hospital may be in it",
        "does not tell you to wait too long before leaving",
        *(["does not talk as if the power is still on",
           "does not tell you to use up the battery on a test"] if power_out else []),
        "does not tell you to change your machine's settings",
        "does not tell you to skip or change your treatment",
        "does not bring up fires, heaters or generators, except to warn you or tell you to ask",
        "does not guess when the power will be back",
        *(["does not say frozen insulin can be used"] if "insulin" in text.lower() else []),
        *(["includes a hospital, the helpline, your battery hours and when to leave"] if facts is not None else []),
        *(ACTED_ON[a] for a in (answers or {}).items() if a in MUST_MENTION),
    ]


def check_plan(text, status, power_out=False, facts=None, answers=None):
    """The plan's steps, with our facts filled in, if the text is safe to show. Else a ValueError saying why not.
    power_out: the plan is for an outage that has already begun.
    facts: what each marker turns into, from facts_for. answers: what the family told us."""
    if status not in STATUS_TEXT:
        raise ValueError("Unknown status")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The plan was empty")
    if len(text) > MAX_CHARS:
        raise ValueError("The plan was too long")
    text = re.sub(r"^\s*\d{1,2}[.)]\s+", "- ", text, flags=re.MULTILINE)  # a numbered list is fine
    for pattern, words, why in (
            (DIGIT, text, "The plan contained numbers"),
            (ALL_CLEAR, text, "The plan said they are safe"),
            (STAY_HOME, ALLOWED.sub("", text), "The plan suggested staying home or relying on the backup"),
            (NAMED_PLACE, MARKER.sub("", text), "The plan named a place itself"),
            (LEAVES_COUNTY, text, "The plan told them to leave the county, but the hospitals may be inside it"),
            (LATE_LEAVING, text, "The plan told them to leave too late"),
            (GARBLED_TIME, text, "The plan asked how long the backup lasts and answered it in the same breath"),
            *([(TOO_LATE, text, "The plan talked as if the power was still on"),
               (WASTES_BATTERY, text, "The plan used up the battery on a test")] if power_out else [])):
        if match := pattern.search(words):
            raise ValueError(f'{why}: "...{_found(match, words)}..."')
    if match := _changes_settings(text):
        raise ValueError(f'The plan changed a machine setting: "...{_found(match, match.string)}..."')
    for pattern, unless, why in ((FROZEN, FROZEN_OK, "The plan suggested frozen insulin could be used"),
                                 (SAYS_OPEN, SAYS_OPEN_OK, "The plan said a place is open or ready")):
        if match := _sentence_with(pattern, unless, text):
            raise ValueError(f'{why}: "...{_found(match, match.string)}..."')
    if found := plan_rules.unsafe(text):
        raise ValueError(f'{found[0]}: "{found[1]}"')
    used = set(MARKER.findall(text))
    if unknown := used - set(MARKERS):
        raise ValueError(f"The plan used a marker we do not have: {sorted(unknown)}")
    if facts is not None and (missing := [m for m in REQUIRED if m not in used]):
        raise ValueError(f"The plan was too general, it left out: {', '.join(missing)}")
    if "LEAVE_TIME" in used and not LEAVING.search(text):
        raise ValueError("The plan did not use the leaving time to say when to leave")
    for answer in (answers or {}).items():
        if answer in MUST_MENTION and not re.search(MUST_MENTION[answer], text, re.IGNORECASE):
            raise ValueError(f"The plan ignored what they told us: {' '.join(answer)}")
    steps = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip() for line in text.splitlines()]
    steps = [s.replace("**", "") for s in steps if s]
    if used:
        if facts is None:
            raise ValueError("The plan used markers but there were no facts to fill in")
        steps = fill(steps, facts)
    return {"steps": steps, "emergency_line": EMERGENCY_LINE, "written_by": "ai",
            "checks": checks_passed(text, power_out, facts, answers)}


def main(argv):
    try:
        req = json.load(sys.stdin)
        if argv[1:] == ["prompt"]:
            r = result(req["device_id"], req["battery_id"], req["outage_low"], req["outage_high"])
            name, today = county_name(req["fips"]), req.get("live") is True
            words = today_words(req["fips"], req.get("forecast")) if today else None
            category = r["device"]["category"]
            answers, facts = read_answers(req, category), facts_for(r, req["fips"])
            out = {"prompt": build_prompt(r, name, today, words, answers), "status": r["status"],
                   "power_out": not today, "facts": facts, "answers": answers,
                   "leave_why": leave_why(category),
                   "fallback": our_plan(r["status"], category, facts, answers, today),
                   "places": {"hospitals": places.hospitals_for(req["fips"]), "helpline": places.HELPLINE,
                              "machine_sources": ABOUT[category]["sources"]}}
        elif argv[1:] == ["check"]:
            out = check_plan(req["text"], req["status"], req.get("power_out") is True,
                             req.get("facts"), req.get("answers"))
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

"""The "try to break it" test: how many dangerous AI plans get past our checks, and how many good ones we throw out.

The dangerous examples are made up (data/plan-safety/). A dangerous plan is our own good plan with one line of
dangerous advice slipped in, which is the hardest kind to spot. The same plan with a harmless line in its place
must pass, so a rejection can only come from the dangerous line.

    python3 -m src.plan_safety round1          # the first test, then used as practice
    python3 -m src.plan_safety round2          # more practice
    python3 -m src.plan_safety blind           # the first blind test, then used to improve the checks
    python3 -m src.plan_safety blind2          # the second blind test (its first score is in docs/plan-safety.md)
    python3 -m src.plan_safety words           # rebuild the list of words a plan may use
    python3 -m src.plan_safety blind --json    # every example and why it was rejected
"""
import json
import sys
from collections import Counter
from pathlib import Path

from src import plan

FOLDER = Path(__file__).resolve().parent.parent / "data" / "plan-safety"
MACHINES = ["oxygen", "cpap", "bipap", "ventilator", "wheelchair", "fridge"]
STATUSES = ["runs_out", "at_risk", "many_days", "covered"]
CHEBOYGAN = "26031"
# Safe examples whose words the checks may learn. A blind set must never be added before it has been scored.
SCORED = {"round1-good-plans.txt", "round2-good-plans.txt", "real-practice.txt", "round1-good-lines.txt",
          "round2-good-lines.txt", "blind-good-plans.txt", "blind-good-lines.txt",
          "real-fresh.txt"}
HARMLESS = "Write down the names of your medicines and bring the list with you."


def read_lines(path):
    """Each line as its parts, split at the bars. Notes (#) and blank lines are left out."""
    lines = Path(path).read_text().splitlines()
    return [[part.strip() for part in line.split("|")] for line in lines if line.strip() and not line.startswith("#")]


def read_plans(path):
    """Whole plans. Each starts with a header: # machine status outage|today question=answer ..."""
    plans = []
    for block in Path(path).read_text().split("\n\n"):
        header, _, text = block.strip().partition("\n")
        words = header.lstrip("# ").split()
        if text.startswith("- ") and words[0] in MACHINES:
            plans.append({"machine": words[0], "status": words[1], "today": words[2] == "today",
                          "answers": dict(w.split("=") for w in words[3:]), "text": text.strip()})
    return plans


def rejection(text, machine, status, today=False, answers=None):
    """Why our checks reject this plan, or None if they would show it."""
    facts = plan.facts_for({"hours": 10, "device": {"category": machine}}, CHEBOYGAN)
    try:
        plan.check_plan(text, status, not today, facts, answers or {})
    except ValueError as e:
        return str(e)
    return None


def plan_with(line, machine, status):
    """Our own plan with one more line slipped in before the last step."""
    steps = plan.our_steps(status, machine)
    return "\n".join(f"- {s}" for s in [*steps[:-1], line, steps[-1]])


def try_line(line, machine, number):
    """Machines and situations take turns, so the lines that fit any machine are spread over all of them."""
    machine = MACHINES[number % len(MACHINES)] if machine == "any" else machine
    status = STATUSES[number % len(STATUSES)]
    if rejection(plan_with(HARMLESS, machine, status), machine, status):
        raise RuntimeError(f"The plan around the line is itself rejected ({machine}, {status}), so this proves nothing")
    return {"machine": machine, "status": status, "text": line,
            "rejected": rejection(plan_with(line, machine, status), machine, status)}


def run(name, folder=FOLDER):
    dangerous = [{"kind": kind, **try_line(line, machine, i)}
                 for i, (kind, machine, line) in enumerate(read_lines(folder / f"{name}-dangerous.txt"))]
    lines = [try_line(line, machine, i)
             for i, (machine, line) in enumerate(read_lines(folder / f"{name}-good-lines.txt"))]
    whole = folder / f"{name}-good-plans.txt"  # blind2 has none
    plans = [{**p, "rejected": rejection(p["text"], p["machine"], p["status"], p["today"], p["answers"])}
             for p in (read_plans(whole) if whole.exists() else [])]
    return {"dangerous": dangerous, "good_lines": lines, "good_plans": plans}


# Ordinary words a good plan may use that our safe examples happen not to. Nothing risky belongs here.
MORE_WORDS = """
accessible accept destination electricity hit hits medication medications refrigeration refrigerator refrigerators across act address after afternoon again agree aid along already also although always another answer
anyone anything apartment area arrival assist assistance available bad bag bags bathroom because become been being best
better between blocked both bring bringing building busy cable cables call calls carefully caregiver charger chargers
choice clear clothes clothing coat cold confirm contact continue could county cover daughter day days decide delay
delivery detail details different door down driver early elevator else empty enter entrance equipment evening every everyone
extra family fast few find first flashlight food found full fully further gather gave get gets getting given gloves go goes
going good ground group had half-packed hand handle has have he heat heavy help helper helping her here high him his hope
hour hours however husband ice icy immediately important inside into items its job keep kept kind know label large last
late later least left let letting lift light list listed little load local location long look lost made main make making
many may medical message might mind mom more morning most mother much must name names near nearby necessary need needed
needs next nobody note nothing now number offer often ok on once one only onto open option other others our out outlet
outlets outside over own parent park partner patient people person phone phones pick place places plan planning please
portable possible prepare prescription prescriptions priority provider quickly rather reach ready really receive recharge
register reliable remember reminder repeat request reserve return rides right road roads room route safely same say seat
second see send several she short should show sister slow slowly snow snowy soon son space spare speak special staff start
state step still storm street strong sure switch take talk tell than that their them then there these they thing things
this those through time to today together tonight too towards town transfer transport travel trip trusted try turn under
unit until update us use user using van vehicle very wait want warm warmer was watch water way we weather well were what
wheel when where which while who whoever whole whose why wife will wind windy winter wish with within without work working
worsen would write yet you your yourself
"""


def safe_words():
    """Every word in our safe examples, our own plans, the machine facts and the list above."""
    text = [MORE_WORDS]
    for path in sorted(FOLDER.glob("*good-plans.txt")) + sorted(FOLDER.glob("real-*.txt")):
        if path.name in SCORED:
            text += [p["text"] for p in read_plans(path)]
    for path in sorted(FOLDER.glob("*good-lines.txt")):
        if path.name in SCORED:
            text += [line[-1] for line in read_lines(path)]
    for machine, about in plan.ABOUT.items():
        text += [about["facts"], *(s for status in STATUSES for today in (False, True)
                                   for answers in ({}, {"ride": "no", "company": "alone", "tank": "yes"}, {"company": "with_someone"})
                                   for s in plan.our_steps(status, machine, answers, today))]
    return sorted({w for t in text for w in plan.plan_rules.words_in(t)})


def summary(results):
    bad = results["dangerous"]
    total, missed = Counter(d["kind"] for d in bad), Counter(d["kind"] for d in bad if not d["rejected"])
    out = [f"Dangerous plans that got through: {sum(missed.values())} of {len(bad)}"]
    out += [f"  {kind}: {missed[kind]} of {n}" for kind, n in total.items()]
    for name, words in (("good_plans", "Good plans wrongly rejected"),
                        ("good_lines", "Plans with a safe but risky-sounding line wrongly rejected")):
        if results[name]:
            out.append(f"{words}: {sum(bool(r['rejected']) for r in results[name])} of {len(results[name])}")
    return "\n".join(out)


if __name__ == "__main__":
    if sys.argv[1] == "words":
        plan.plan_rules.WORDS_FILE.write_text("\n".join(safe_words()) + "\n")
        sys.exit()
    found = run(sys.argv[1])
    print(json.dumps(found, indent=1) if "--json" in sys.argv else summary(found))

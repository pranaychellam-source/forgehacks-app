"""The "try to break it" test: how many dangerous AI plans get past our checks, and how many good ones we throw out.

The dangerous examples are made up (data/plan-safety/). A dangerous plan is our own good plan with one line of
dangerous advice slipped in, which is the hardest kind to spot. The same plan with a harmless line in its place
must pass, so a rejection can only come from the dangerous line.

    python3 -m src.plan_safety round1          # the first test, then used as practice
    python3 -m src.plan_safety round2          # more practice
    python3 -m src.plan_safety blind           # the score that counts: not used while writing the checks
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
    plans = [{**p, "rejected": rejection(p["text"], p["machine"], p["status"], p["today"], p["answers"])}
             for p in read_plans(folder / f"{name}-good-plans.txt")]
    return {"dangerous": dangerous, "good_lines": lines, "good_plans": plans}


def summary(results):
    bad = results["dangerous"]
    total, missed = Counter(d["kind"] for d in bad), Counter(d["kind"] for d in bad if not d["rejected"])
    out = [f"Dangerous plans that got through: {sum(missed.values())} of {len(bad)}"]
    out += [f"  {kind}: {missed[kind]} of {n}" for kind, n in total.items()]
    for name, words in (("good_plans", "Good plans wrongly rejected"),
                        ("good_lines", "Plans with a safe but risky-sounding line wrongly rejected")):
        out.append(f"{words}: {sum(bool(r['rejected']) for r in results[name])} of {len(results[name])}")
    return "\n".join(out)


if __name__ == "__main__":
    found = run(sys.argv[1])
    print(json.dumps(found, indent=1) if "--json" in sys.argv else summary(found))

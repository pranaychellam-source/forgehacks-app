"""Back end for the runway screen: the device and battery lists, and one runway result.

The web server (server.js) runs this as a small helper so all the arithmetic stays in Python,
in one place, with tests. Uses only the standard library.

    python3 -m src.runway_screen options
    echo '{"device_id": "...", "battery_id": "...", "outage_low": 10, "outage_high": 40}' \
        | python3 -m src.runway_screen result
"""
import csv
import json
import sys
from pathlib import Path

from src.runway import INVERTER_EFFICIENCY, LONG_OUTAGE_HOURS, runs_out_first, runway_hours

DEVICES_CSV = Path(__file__).parent.parent / "data" / "devices.csv"

# Fixed wording, written by us and never by the language model. Every plan and result ends
# with EMERGENCY_LINE. No message may say it is safe to stay home or that the backup is long enough:
# outages can outlast the high number.
EMERGENCY_LINE = "If someone has trouble breathing or their equipment stops working, call 911 now."
STATUS_TITLE = {
    "runs_out": "Warning: your backup is too short",
    "at_risk": "Warning: your backup may be too short",
    "many_days": "Warning: this outage could last many days",
    "covered": "Your backup covers the likely outage, but not every storm",
}
STATUS_TEXT = {
    "runs_out": ("Your backup is likely to run out before the power comes back. "
                 "Plan now to move to a place with power, such as a shelter, a hospital or a "
                 "friend's home, well before the battery runs low."),
    "at_risk": ("Your backup may run out before the power comes back. "
                "Plan now to move to a place with power, such as a shelter, a hospital or a "
                "friend's home, before the battery runs low."),
    # Our model's high number is not a safe limit: in tests, most outages over a day outlasted it,
    # and in the March 2025 ice storm power was out for weeks. So no result may sound like "all clear".
    "many_days": ("Do not count on your backup to last until the power comes back. "
                  "Arrange a place with power now, such as a shelter, a hospital or a friend's home, "
                  "and go before the battery runs low."),
    "covered": ("Your backup covers the likely outage, but outages can last longer than predicted: in the "
                "March 2025 ice storm, some northern Michigan counties were without power for over three "
                "weeks. Keep the battery charged, and decide now on a place with power where you would go, "
                "such as a shelter, a hospital or a friend's home. Go before the battery runs low."),
}
MANY_DAYS = "This outage could last many days. "


def load_rows(path=DEVICES_CSV):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def cautious_watts(row):
    """The device's highest listed draw, so the runway is never overstated."""
    return float(row["watts_max"] or row["watts_typical"])


def works_together(device, battery):
    """Whether this battery can power this machine, from the battery's works_with column.

    "any" is a power station with a wall-type outlet. Otherwise it lists the ids of the only
    machines the battery fits, separated by ";". A blank means none, so a battery added without
    this filled in is never offered.
    """
    allowed = battery["works_with"].split(";")
    return allowed == ["any"] or device["id"] in allowed


def _public(row):
    return {"id": row["id"], "name": row["name"], "category": row["category"],
            "source_url": row["source_url"], "notes": row["notes"]}


def options(rows=None):
    """Lists for the two dropdowns. Each device names the batteries that can power it."""
    rows = rows if rows is not None else load_rows()
    devices = [dict(_public(r), watts=cautious_watts(r),
                    battery_ids=[b["id"] for b in rows if b["kind"] == "battery" and works_together(r, b)])
               for r in rows if r["kind"] == "device"]
    batteries = [dict(_public(r), watt_hours=float(r["watt_hours"]))
                 for r in rows if r["kind"] == "battery"]
    return {"devices": devices, "batteries": batteries}


def result(device_id, battery_id, outage_low, outage_high, rows=None):
    """Runway hours for one device on one battery, compared with the outage range."""
    rows = rows if rows is not None else load_rows()
    by_id = {r["id"]: r for r in rows}
    device, battery = by_id.get(device_id), by_id.get(battery_id)
    if not device or device["kind"] != "device":
        raise ValueError("Unknown machine")
    if not battery or battery["kind"] != "battery":
        raise ValueError("Unknown battery")
    if not works_together(device, battery):
        raise ValueError(f"The {battery['name']} cannot power the {device['name']}")
    low, high = float(outage_low), float(outage_high)
    if low < 0:
        raise ValueError("Outage hours must be zero or more")

    watts = cautious_watts(device)
    wh = float(battery["watt_hours"])
    hours = runway_hours(wh, watts)
    status = runs_out_first(hours, low, high)
    message = (MANY_DAYS if high > LONG_OUTAGE_HOURS else "") + STATUS_TEXT[status]
    return {
        "hours": hours,
        "status": status,
        "title": STATUS_TITLE[status],
        "message": message,
        "emergency_line": EMERGENCY_LINE,
        "watts_used": watts,
        "watt_hours": wh,
        "efficiency": INVERTER_EFFICIENCY,
        "outage_low": low,
        "outage_high": high,
        "device": _public(device),
        "battery": _public(battery),
    }


def main(argv):
    try:
        if argv[1:] == ["options"]:
            out = options()
        elif argv[1:] == ["result"]:
            req = json.load(sys.stdin)
            missing = [k for k in ("device_id", "battery_id", "outage_low", "outage_high") if k not in req]
            if missing:
                raise ValueError("Missing: " + ", ".join(missing))
            out = result(req["device_id"], req["battery_id"], req["outage_low"], req["outage_high"])
        else:
            raise ValueError("Use 'options' or 'result'")
    except (ValueError, TypeError, AttributeError, json.JSONDecodeError) as e:
        print(json.dumps({"error": str(e)}))
        return 1
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

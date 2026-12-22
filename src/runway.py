"""Battery runway: how many hours a backup battery can power a device.

Plain arithmetic, no AI. Every assumption is a named constant so it can be shown on screen.
"""

# Share of a battery's stored energy that reaches the device after inverter losses.
# This is an assumption; state it in the app and README, and replace it with a sourced
# figure for the specific battery when one is available.
INVERTER_EFFICIENCY = 0.85

# Above this, the high number is least trustworthy: most outages that passed 24 hours outlasted
# the model's high number in testing (docs/results.md).
LONG_OUTAGE_HOURS = 24


def runway_hours(battery_wh: float, device_watts: float,
                 efficiency: float = INVERTER_EFFICIENCY) -> float:
    """Hours of backup power for one device running continuously."""
    if battery_wh < 0:
        raise ValueError("battery_wh must be zero or more")
    if device_watts <= 0:
        raise ValueError("device_watts must be more than zero")
    if not 0 < efficiency <= 1:
        raise ValueError("efficiency must be between 0 and 1")
    return battery_wh * efficiency / device_watts


def runs_out_first(runway: float, outage_low: float, outage_high: float) -> str:
    """Compare backup hours with the predicted outage range (in hours).

    Returns one of:
      "runs_out"  backup ends before even the shortest likely outage ends
      "at_risk"   backup ends somewhere inside the likely range
      "many_days" backup outlasts the high number, but that number is over 24 hours, so the
                  outage could go on for many days
      "covered"   backup outlasts the high number, which is 24 hours or less
    The high number is not a safe upper limit, so no result means it is safe to stay home.
    """
    if outage_low > outage_high:
        raise ValueError("outage_low must not exceed outage_high")
    if runway < outage_low:
        return "runs_out"
    if runway < outage_high:
        return "at_risk"
    if outage_high > LONG_OUTAGE_HOURS:
        return "many_days"
    return "covered"

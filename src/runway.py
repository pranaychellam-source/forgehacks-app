"""Battery runway: how many hours a backup battery can power a device.

Plain arithmetic, no AI. Every assumption is a named constant so it can be shown on screen.
"""

# Share of a battery's stored energy that reaches the device after inverter losses.
# This is an assumption; state it in the app and README, and replace it with a sourced
# figure for the specific battery when one is available.
INVERTER_EFFICIENCY = 0.85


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
      "covered"   backup outlasts the longest likely outage
    The cautious reading is used on purpose: anything short of "covered" means act now.
    """
    if outage_low > outage_high:
        raise ValueError("outage_low must not exceed outage_high")
    if runway < outage_low:
        return "runs_out"
    if runway < outage_high:
        return "at_risk"
    return "covered"

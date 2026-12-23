// The words in the "Why this answer?" panel under a result, kept apart from the page so they can be tested
// (tests/why.test.mjs). Every number comes from the result, the prediction or what the visitor typed, and the
// list of checks comes from the server, which made them (checks_passed in src/plan.py).
import { hoursText, WARNING_HOURS } from "./map-logic.js";

const num = (n) => (Math.round(n * 10) / 10).toLocaleString("en-US");
const times = (n) => (n === 1 ? "once" : n === 2 ? "twice" : `${n} times`);

export function batteryWhy(r) {
  const fridge = r.device.category === "fridge";
  return [
    `${num(r.watt_hours)} watt-hours in the battery × ${Math.round(r.efficiency * 100)}% ÷ ${num(r.watts_used)} watts for the machine = about ${hoursText(r.hours)}.`,
    `The ${Math.round(r.efficiency * 100)}% is our assumption, because some power is lost between the battery and the machine. ` +
      (fridge ? "The watts are the fridge's average, because its motor switches on and off. An old or cold battery lasts less."
        : "The watts are the highest we found for this machine, so the hours are cautious. An old or cold battery lasts less."),
    ...(r.device.category === "wheelchair" ? ["These are hours of charging the chair, not hours of driving it."] : []),
  ];
}

// outage: what the visitor typed in about an outage that has begun. storm: the dates of a replayed storm.
export function outageWhy(r, { storm, outage, countyName, fake }) {
  if (fake) return ["The outage hours are fake, for testing only."];
  const more = outage ? " more" : "";
  const from = storm
    ? `Our own model made this range from the weather, the date and the county as this past storm's outage began (${storm}). It never saw this storm while learning.`
    : outage
      ? `You told us the power has been out for ${hoursText(outage.hours_so_far)}, with ${num(outage.county_out)} customers out in ${countyName} County and ${num(outage.state_out)} in Michigan. Our own model used that, the time and today's weather forecast.`
      : `Our own model made this range from today's weather forecast, the date and time, and ${countyName} County.`;
  return [from, "The model learned from thousands of past outages. No AI chatbot chose these hours.",
    `The range is ${num(r.outage_low)} to ${hoursText(r.outage_high)}${more}. The high number is not a limit: an outage can last longer.`];
}

// The same rule as runs_out_first in src/runway.py, in words.
export function warningWhy(r) {
  const have = hoursText(r.hours), low = hoursText(r.outage_low), high = hoursText(r.outage_high);
  const long = r.outage_high > WARNING_HOURS;
  const rule = {
    runs_out: `Your backup (${have}) is shorter than even the low number (${low}).`,
    at_risk: `Your backup (${have}) falls between the low number (${low}) and the high number (${high}).`,
    many_days: `Your backup (${have}) reaches the high number (${high}), but we do not trust the high number when it is over ${WARNING_HOURS} hours.`,
    covered: `Your backup (${have}) reaches the high number (${high}), and that is ${WARNING_HOURS} hours or less.`,
  }[r.status];
  return [rule, ...(long ? [`We say it could last many days whenever the high number is over ${WARNING_HOURS} hours, because outages that long often outlast it.`] : [])];
}

// What happened to this plan: { lines, checks, after }. plan: the server's answer.
export function planWhy(plan) {
  const { rejected = 0, no_answer = 0 } = plan.tries || {};
  if (plan.written_by !== "ai") {
    const why = [
      ...(rejected ? [`Our checks turned down the AI's plan ${times(rejected)}.`] : []),
      ...(no_answer ? [`We could not get or check an answer from the AI ${times(no_answer)}.`] : []),
    ];
    return { lines: ["The AI did not write this plan. We wrote its steps ahead of time, and our code fitted them to your machine, county and answers.",
      ...(why.length ? why : ["We did not ask the AI, because too many plans were asked for in a short time."])],
      checks: [], after: [plan.leave_why] };
  }
  return {
    lines: ["Google Gemini wrote the words.",
      ...(rejected ? [`Our checks turned down its plan ${times(rejected)} before this one.`] : []),
      "Before showing you this plan, our code checked that it:"],
    checks: plan.checks,
    after: ["These checks look for certain words, so they can miss things. If a step seems wrong, ask your doctor or equipment supplier.",
      plan.leave_why],
  };
}

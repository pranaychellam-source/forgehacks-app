// Keeps strangers from using up our Gemini quota. Over the limit, a family still gets a plan: the
// one we wrote ourselves. Kept apart from server.js so it can be tested (tests/plan-limit.test.mjs).

export function planLimit({ perVisitor = 12, total = 60, windowMs = 10 * 60_000, now = Date.now } = {}) {
  let asks = []; // { at, who }, newest last, in memory only and dropped after the window
  // True when this visitor may use the AI now. `total` also covers anyone faking many addresses.
  return (who) => {
    const at = now();
    asks = asks.filter((a) => at - a.at < windowMs);
    if (asks.length >= total || asks.filter((a) => a.who === who).length >= perVisitor) return false;
    asks.push({ at, who });
    return true;
  };
}

// Asks the AI for a plan up to 3 times, and falls back to the plan we wrote ourselves.
// Kept apart from server.js so it can be tested without calling Gemini (tests/plan-writer.test.mjs).

const PAUSE_MS = 1000; // after a failed call, since a busy AI is often free again a moment later

// models: one name per try. ask(prompt, model) gives the AI's words or throws.
// check(text, status) gives { steps, ... }, or { error } saying why the plan was rejected.
// fallback: our own plan for this result, already in the shape the page needs.
export async function writePlan({ prompt, status, fallback }, { models, ask, check, log = console.warn, pause = PAUSE_MS }) {
  let fix = ""; // why the last answer was rejected, so the next try can avoid it
  for (const [i, model] of models.entries()) {
    const attempt = `Plan try ${i + 1} of ${models.length} (${model}, ${status})`;
    let text;
    try {
      text = await ask(prompt + fix, model);
    } catch (e) {
      log(`${attempt}: no answer: ${e.status ? e.status + " " : ""}${e.message}`);
      if (i < models.length - 1) await new Promise((r) => setTimeout(r, pause));
      continue;
    }
    const out = await check(text, status);
    if (!out.error) return out;
    log(`${attempt}: rejected: ${out.error}`);
    fix = `\n\nYour last answer was rejected by our checks. ${out.error} Write a new plan that follows every rule above.`;
  }
  log(`Plan (${status}): showing our own plan instead`);
  return fallback;
}

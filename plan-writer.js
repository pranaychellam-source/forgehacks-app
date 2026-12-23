// Asks the AI for a plan up to 3 times, and falls back to the plan we wrote ourselves.
// Kept apart from server.js so it can be tested without calling Gemini (tests/plan-writer.test.mjs).

const PAUSE_MS = 1000; // after a failed call, since a busy AI is often free again a moment later

// models: one name per try. ask(prompt, model) gives the AI's words or throws.
// check(text, status) gives { steps, ... }, or { error } saying why the plan was rejected. When the check itself
// could not run, it also gives not_run: that plan is not shown, but it did not fail our checks either.
// fallback: our own plan for this result, already in the shape the page needs.
// The answer also has tries: how many earlier plans our checks rejected, and how many times there was no usable answer.
export async function writePlan({ prompt, status, fallback }, { models, ask, check, log = console.warn, pause = PAUSE_MS }) {
  let fix = ""; // why the last answer was rejected, so the next try can avoid it
  const tries = { rejected: 0, no_answer: 0 };
  for (const [i, model] of models.entries()) {
    const attempt = `Plan try ${i + 1} of ${models.length} (${model}, ${status})`;
    let text;
    try {
      text = await ask(prompt + fix, model);
    } catch (e) {
      tries.no_answer++;
      log(`${attempt}: no answer: ${e.status ? e.status + " " : ""}${e.message}`);
      if (i < models.length - 1) await new Promise((r) => setTimeout(r, pause));
      continue;
    }
    const out = await check(text, status);
    if (!out.error) return { ...out, tries };
    if (out.not_run) {
      tries.no_answer++;
      log(`${attempt}: could not be checked: ${out.error}`);
      continue;
    }
    tries.rejected++;
    log(`${attempt}: rejected: ${out.error}`);
    fix = `\n\nYour last answer was rejected by our checks. ${out.error} Write a new plan that follows every rule above.`;
  }
  log(`Plan (${status}): showing our own plan instead`);
  return { ...fallback, tries };
}

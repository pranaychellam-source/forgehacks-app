// The plan as plain text, to copy, text or email to someone.
// The title says when it is an example from a past storm, so the text never passes for today's advice.
export function planText({ title, result, steps, emergency, url }) {
  return [`Lifeline Hours: ${title}`, result.join("\n"), steps.map((s, i) => `${i + 1}. ${s}`).join("\n"), emergency,
    `Not an official warning and not medical advice. An outage can last longer than predicted.\n${url}`].join("\n\n");
}

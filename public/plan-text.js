// The plan as plain text, to copy, text or email to someone.
// The title says when it is an example from a past storm, so the text never passes for today's advice.
export function planText({ title, result, steps, emergency, url, places }) {
  return [`Lifeline Hours: ${title}`, result.join("\n"), steps.map((s, i) => `${i + 1}. ${s}`).join("\n"), emergency,
    ...(places ? [`Call before you go. We do not know who has power or room.\n${placeLines(places).map((p) => [p.name, p.address, p.phone].filter(Boolean).join(", ")).join("\n")}`] : []),
    `Not an official warning and not medical advice. An outage can last longer than predicted.\n${url}`].join("\n\n");
}

// Every real place in a plan, with where we got it, for the list under the plan and for the copied text.
export function placeLines({ hospitals, helpline }) {
  return [
    ...hospitals.map((h) => ({ name: h.name, address: `${h.address}, ${h.city}, MI ${h.zip}`, phone: h.phone, source_url: h.source_url, phone_source_url: h.phone_source_url, checked_on: h.checked_on })),
    { name: helpline.name, address: `${helpline.about} ${helpline.text_line}`, phone: helpline.phone, source_url: helpline.source_url, checked_on: helpline.checked_on },
  ];
}

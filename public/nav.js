// The bar at the top of every page: opens the menu on small screens, and underlines the section being read.

// The link for the section at the middle of the screen: the last linked section that has started.
export function currentSection(tops, middle) {
  let current = null;
  for (const [id, top] of tops) if (top <= middle) current = id;
  return current;
}

if (typeof document !== "undefined") {
  const button = document.querySelector(".menu"), links = document.getElementById("links");
  const open = (yes) => { links.classList.toggle("open", yes); button.setAttribute("aria-expanded", yes); };
  button.addEventListener("click", () => open(!links.classList.contains("open")));
  links.addEventListener("click", (e) => { if (e.target.closest("a")) open(false); });
  addEventListener("keydown", (e) => { if (e.key === "Escape" && links.classList.contains("open")) { open(false); button.focus(); } });

  // Only the home page has links to its own sections.
  const own = [...links.querySelectorAll('a[href^="#"]')];
  if (own.length) {
    let queued = false;
    const mark = () => {
      queued = false;
      const tops = own.map((a) => [a.hash, document.querySelector(a.hash).getBoundingClientRect().top]);
      const now = currentSection(tops, innerHeight / 2);
      for (const a of own) a.hash === now ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current");
    };
    const ask = () => { if (!queued) { queued = true; requestAnimationFrame(mark); } };
    addEventListener("scroll", ask, { passive: true }); addEventListener("resize", ask);
    mark();
  }
}

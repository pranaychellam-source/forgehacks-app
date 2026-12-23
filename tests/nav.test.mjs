import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { currentSection } from "../public/nav.js";
import { planText } from "../public/plan-text.js";

const page = (name) => readFileSync(new URL(`../public/${name}`, import.meta.url), "utf8");
const links = (html) => [...html.match(/<div class="links"[\s\S]*?<\/div>/)[0].matchAll(/href="([^"]+)"[^>]*>([^<]+)/g)].map((m) => [m[1].replace(/^\/#/, "#"), m[2]]);

test("every page has the same links, and each one leads somewhere", () => {
  const home = page("index.html"), wanted = links(home);
  assert.equal(wanted.length, 6);
  for (const name of ["check.html", "map.html"]) assert.deepEqual(links(page(name)), wanted);
  for (const [href] of wanted) if (href.startsWith("#")) assert.ok(home.includes(`id="${href.slice(1)}"`), href);
  assert.ok(!/href="#/.test(page("check.html").match(/<header[\s\S]*?<\/header>/)[0]));
});

test("the links are in the order the sections come on the page", () => {
  const home = page("index.html");
  const at = links(home).filter(([h]) => h.startsWith("#")).map(([h]) => home.indexOf(`id="${h.slice(1)}"`));
  assert.deepEqual(at, [...at].sort((a, b) => a - b));
});

test("the section being read is the last one that has started", () => {
  const tops = [["#a", -900], ["#b", 100], ["#c", 700]];
  assert.equal(currentSection(tops, 400), "#b");
  assert.equal(currentSection([["#a", 800]], 400), null);
});

test("a copied plan keeps its title, the 911 line and the warning that outages can last longer", () => {
  const text = planText({ title: "Example plan for this past storm", result: ["Lasts 2 hours."], steps: ["Pack.", "Go."], emergency: "Call 911 now.", url: "https://example.test/check.html" });
  for (const part of ["Example plan for this past storm", "Lasts 2 hours.", "1. Pack.\n2. Go.", "Call 911 now.", "can last longer than predicted"]) assert.ok(text.includes(part), part);
});

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

test("official replay exposes only evidence preceding the selected ET day", () => {
  class Element {
    children = [];
    attributes = {};
    textContent = "";
    setAttribute(k, v) { this.attributes[k] = v; }
    addEventListener(k, v) { this[k] = v; }
    append(...items) { this.children.push(...items); }
    replaceChildren(...items) { this.children = items; }
  }
  const nodes = Object.fromEntries(["archive-controls", "archive-result", "archive-evidence"]
    .map((id) => ["#" + id, new Element()]));
  const context = vm.createContext({ window: {}, document: {
    createElement: () => new Element(), querySelector: (id) => nodes[id],
  } });
  for (const file of ["archive-data.js", "archive.js"]) {
    vm.runInContext(fs.readFileSync(new URL(file, import.meta.url), "utf8"), context);
  }
  const controls = nodes["#archive-controls"].children;
  const available = () => nodes["#archive-evidence"].children;
  const active = () => nodes["#archive-result"].children[1].textContent;
  assert.equal(active(), "January 12 game postponed");
  assert.equal(controls[1].attributes["aria-pressed"], "true");
  controls[0].click();
  assert.equal(available().length, 0);
  controls[3].click();
  assert.equal(active(), "Replacement set for March 3");
  assert.equal(available().length, 2);
  controls[4].click();
  assert.equal(active(), "Syracuse 64, Clemson 54");
  assert.equal(available().length, 3);
});

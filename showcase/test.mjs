// Simulate just the DOM methods the real browser controller uses, with no dependencies.
// Run a real browser for layout, accessibility-tree or keyboard verification.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
import {test} from "node:test";

class Element {
  constructor(tag) {
    this.tagName = tag;
    this.children = [];
    this.attributes = new Map();
    this.listeners = new Map();
    this.textContent = "";
  }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(key, value) { this.attributes.set(key, value); }
  addEventListener(event, callback) { this.listeners.set(event, callback); }
  click(event = {}) { this.listeners.get("click")(event); }
  scrollIntoView() { this.scrolled = true; }
  focus() { this.focused = true; }
}

function loadController({withData = true} = {}) {
  const elements = new Map(["scenario-controls", "scenario-context", "scorecards", "evidence-list", "evidence-count", "comparison"].map((id) => [id, new Element("div")]));
  const children = (root) => [root, ...root.children.flatMap(children)];
  const document = {
    getElementById: (id) => elements.get(id) ?? [...elements.values()].flatMap(children).find((el) => el.id === id),
    createElement: (tag) => new Element(tag),
  };
  const window = {};
  const script = (file) => readFileSync(new URL(file, import.meta.url), "utf-8");
  runInNewContext((withData ? script("data.js") : "") + script("app.js"), {document, window});
  const rendered = (id) => children(elements.get(id)).map((el) => el.textContent).join(" ");
  return {document, elements, rendered, children};
}

test("cutoff choices change the evidence and empty-state copy", () => {
  const {elements, rendered} = loadController();
  const controls = elements.get("scenario-controls").children;
  assert.equal(controls.length, 3);
  assert.equal(controls[0].attributes.get("aria-pressed"), "true");
  assert.match(rendered("scenario-context"), /19:15:00Z/);
  assert.match(rendered("evidence-list"), /syn-m2-pre/);
  assert.doesNotMatch(rendered("evidence-list"), /syn-m2-tip|syn-m2-post/);
  assert.match(rendered("comparison"), /4\/4.*2\/4/);
  controls[1].click();
  assert.equal(controls[0].attributes.get("aria-pressed"), "false");
  assert.equal(controls[1].attributes.get("aria-pressed"), "true");
  assert.match(rendered("scenario-context"), /19:14:59Z/);
  assert.match(rendered("evidence-list"), /syn-m2-old/);
  assert.doesNotMatch(rendered("evidence-list"), /syn-m2-pre/);
  controls[2].click();
  assert.match(rendered("evidence-list"), /No source was eligible/);
  assert.match(rendered("scorecards"), /No evidence/);
  assert.equal(rendered("evidence-count"), "0 sources selected");
});

test("form source link focuses its actual evidence record", () => {
  const {document, elements, children} = loadController();
  const link = children(elements.get("scorecards")).find((el) => el.tagName === "a" && el.textContent === "syn-m2-pre");
  let prevented = false;
  link.click({preventDefault() { prevented = true; }});
  const target = document.getElementById("evidence-syn-m2-pre");
  assert.equal(prevented, true);
  assert.equal(target.focused, true);
  assert.equal(target.scrolled, true);
});

test("unavailable snapshot fails closed", () => {
  const {rendered} = loadController({withData: false});
  assert.match(rendered("scenario-context"), /Replay data is unavailable/);
  assert.equal(rendered("scorecards"), "");
});

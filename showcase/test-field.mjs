import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
import {test} from "node:test";

class Element {
  constructor() { this.children = []; this.listeners = new Map(); this.value = ""; this.textContent = ""; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  addEventListener(event, callback) { this.listeners.set(event, callback); }
}
function runField(withData, now = "2026-12-08T00:00:00Z") {
  const ids = ["field-status", "field-feature", "slate-filter", "field-records", "field-finals", "field-slate-title", "field-slate", "field-archive", "field-backtest"];
  const els = new Map(ids.map(id => [id, new Element()]));
  const window = {};
  const document = {getElementById: id => els.get(id), createElement: () => new Element()};
  const script = name => readFileSync(new URL(name, import.meta.url), "utf-8");
  const Date = class extends globalThis.Date { static now() { return typeof now === "number" ? now : globalThis.Date.parse(now); } };
  runInNewContext((withData ? script("field-data.js") : "") + script("field.js"), {window, document, Date});
  const contents = el => [el.textContent, ...el.children.map(contents)].join(" ");
  return {els, text: id => contents(els.get(id))};
}
test("captured schedule filters without mixing in postgame data or hiding time uncertainty", () => {
  const {els, text} = runField(true);
  assert.match(text("field-status"), /snapshot is stale/);
  assert.match(text("field-feature"), /Le Moyne at Clemson/);
  assert.match(text("field-slate-title"), /^44 scheduled/);
  assert.match(text("field-slate"), /Duke at Clemson .*time not fixed/);
  const control = els.get("slate-filter");
  control.value = "Le Moyne";
  control.listeners.get("change")();
  assert.match(text("field-slate"), /Le Moyne at Clemson/);
  assert.doesNotMatch(text("field-slate"), /Duke at Clemson/);
  assert.match(text("field-archive"), /entered 27–6.*Postgame only: McNeese 69, Clemson 67/);
  assert.match(text("field-backtest"), /13 held-out games.*13.77.*17.17.*20.44/);
});
test("missing source data fails closed", () => {
  const {text} = runField(false);
  assert.match(text("field-status"), /No public-source snapshot loaded/);
  assert.equal(text("field-slate"), "");
});

test("snapshot freshness uses both sides of the capture window", () => {
  const fixture = {};
  runInNewContext(readFileSync(new URL("field-data.js", import.meta.url), "utf-8"), {window: fixture});
  const observed = Date.parse(fixture.FIELD_NOTES.field.observed_at);
  const elapsed = 72 * 60 * 60 * 1000;
  assert.match(runField(true, observed - 1000).text("field-status"), /capture time is ahead/);
  assert.doesNotMatch(runField(true, observed + elapsed - 1000).text("field-status"), /stale/);
  assert.match(runField(true, observed + elapsed).text("field-status"), /stale/);
  assert.match(runField(true, observed + elapsed + 1000).text("field-status"), /stale/);
});

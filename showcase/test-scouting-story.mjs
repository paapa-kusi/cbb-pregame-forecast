import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {runInNewContext} from "node:vm";

const fixture = {
  fixture: true,
  game: {
    title: "Fictional Harbor vs Fictional Summit",
    why: "Test the lock before tipoff",
    tipoff: "2034-01-08T19:15:00Z",
    lockedAt: "2034-01-08T19:00:00Z",
    settledAt: "2034-01-09T00:00:00Z",
    candidate: 3.5,
    baseline: 0,
    actual: -2,
    sources: [
      {id: "fixture-receipt", label: "Synthetic record", observedAt: "2034-01-08T18:30:00Z"},
      {id: "at-tip", label: "Late record", observedAt: "2034-01-08T19:15:00Z"},
      {id: "at-lock", label: "At lock", observedAt: "2034-01-08T19:00:00.000Z"},
      {id: "after-lock", label: "After lock", observedAt: "2034-01-08T19:05:00Z"},
      {id: " ", label: "Blank identifier", observedAt: "2034-01-08T18:00:00Z"},
      {id: "undated", label: "Undated record"},
    ],
  },
  funnel: {declared: 3, locked: 2, skipped: 1, scored: 1, skipReasons: {missing_pregame_snapshot: 1}},
  paired: {n: 1, candidateMae: 5.5, baselineMae: 2},
};

class Element {
  textContent = "";
  children = [];

  append(...children) {
    this.children.push(...children);
  }
}

function contents(element) {
  return [element.textContent, ...element.children.map(contents)].join(" ").trim();
}

function render(data, script, html) {
  const elements = new Map(Array.from(html.matchAll(/\bid="([^"]+)"/g), ([, id]) => [id, new Element()]));
  runInNewContext(script, {
    window: {SCOUTING_STORY: data},
    document: {getElementById: id => elements.get(id), createElement: () => new Element()},
  });
  return id => contents(elements.get(id));
}

test("offline story keeps the archive, synthetic fixture, and supplied pilot distinct", () => {
  const html = readFileSync(new URL("scouting-story.html", import.meta.url), "utf8");
  const script = readFileSync(new URL("scouting-story.js", import.meta.url), "utf8");
  assert.match(html, /src="scouting-story-data\.js" defer[^]*src="scouting-story\.js" defer/);
  assert.match(html, /March 20, 2025/);
  assert.match(html, /NCAA tournament first round/i);
  assert.match(html, /Amica Mutual Pavilion · Providence/);
  assert.equal(Array.from(html.matchAll(/27–6/g)).length, 2);
  assert.match(html, /gamedayguide-2425-ncaa-r1/);
  assert.match(html, /mcneese-ready-for-business-against-clemson-in-ncaa-1st-round\.aspx/);
  assert.match(html, /McNeese won <span>69–67<\/span>[^]*boxscore\/13117/);
  assert.match(html, /Date-only evidence[^.]*revision cutoff[^.]*sealed forecast/i);
  assert.match(html, /Supplied result[^]*10\.88[^]*8\.88[^]*three settled games[^]*evidence of predictive skill/i);
  assert.match(html, /home minus away/i);

  const text = render(fixture, script, html);
  assert.match(text("fixture-title"), /Fictional Harbor vs Fictional Summit/);
  assert.match(text("fixture-lock"), /19:00:00Z[^]*19:15:00Z[^]*Candidate[^]*\+3\.5[^]*Baseline[^]*0/);
  assert.match(text("fixture-receipts"), /Synthetic record[^]*fixture-receipt[^]*18:30:00Z/);
  assert.doesNotMatch(text("fixture-receipts"), /at-tip|undated|at-lock|after-lock|Blank identifier/);
  assert.match(text("fixture-outcome"), /2034-01-09T00:00:00Z[^]*−2[^]*Candidate absolute error[^]*5\.5[^]*Baseline absolute error[^]*2/);
  assert.match(text("fixture-funnel"), /Declared[^]*3[^]*Locked[^]*2[^]*Skipped[^]*1[^]*Scored[^]*1[^]*missing pregame snapshot/i);
  assert.match(text("fixture-paired"), /1 matched game[^]*Candidate[^]*5\.50[^]*Baseline[^]*2\.00/);

  const partial = render({...fixture, game: {...fixture.game, actual: null, sources: []}, paired: {...fixture.paired, n: 0}}, script, html);
  assert.match(partial("fixture-outcome"), /Unavailable/);
  assert.doesNotMatch(partial("fixture-outcome"), /5\.5/);
  assert.match(partial("fixture-paired"), /0 matched games/);
  assert.doesNotMatch(partial("fixture-paired"), /5\.50|2\.00/);
  assert.match(partial("fixture-receipts"), /No pre-tip receipts/);

  const absent = render(undefined, script, html);
  assert.match(absent("fixture-status"), /Synthetic fixture unavailable/);
  assert.equal(absent("fixture-paired"), "");
  const unmarked = render({...fixture, fixture: false}, script, html);
  assert.match(unmarked("fixture-status"), /Synthetic fixture unavailable/);
  assert.equal(unmarked("fixture-lock"), "");
});

test("optional adapter reconciliation and postgame receipts stay distinct from the lock", () => {
  const html = readFileSync(new URL("scouting-story.html", import.meta.url), "utf8");
  const script = readFileSync(new URL("scouting-story.js", import.meta.url), "utf8");
  const postgame = {id: "final-receipt", label: "Fictional final", observedAt: "2034-01-08T22:00:00Z"};
  const extra = {id: "not-frozen", label: "Extra record", observedAt: "2034-01-08T18:00:00Z"};
  const fractional = {id: "just-before", label: "Earlier fractional receipt", observedAt: "2034-01-08T19:00:00.0001Z"};
  const text = render({
    ...fixture,
    game: {
      ...fixture.game,
      lockedAt: "2034-01-08T19:00:00.0002Z",
      sources: [...fixture.game.sources, postgame, extra, fractional],
    },
    funnel: {...fixture.funnel, locked: 3, declared: 4, voidScheduleChanged: 1, requiresReview: 1},
    receipts: {lock: ["fixture-receipt", "at-tip", "final-receipt", "just-before"], outcome: ["final-receipt"]},
  }, script, html);

  assert.match(text("fixture-receipts"), /fixture-receipt[^]*just-before/);
  assert.doesNotMatch(text("fixture-receipts"), /final-receipt|not-frozen|at-tip/);
  assert.match(text("fixture-outcome-receipts"), /Fictional final[^]*final-receipt/);
  assert.match(text("fixture-funnel"), /Voided after schedule change 1[^]*Requires review 1/);

  const invalidLock = render({
    ...fixture, game: {...fixture.game, lockedAt: fixture.game.tipoff},
  }, script, html);
  assert.match(invalidLock("fixture-lock"), /Candidate Unavailable/);
  assert.match(invalidLock("fixture-receipts"), /No pre-tip receipts/);
  assert.doesNotMatch(invalidLock("fixture-outcome"), /absolute error/);
});

// Test-only packet. Everything here is SYNTHETIC; the checksum is an integrity label, never proof of time or authenticity.
const syntheticPacket = () => {
  const packet = {
    synthetic: true,
    matchupId: "synthetic-matchup-0001",
    home: "Synthetic Home", away: "Synthetic Away",
    originalLock: {lockedAt: "2034-03-20T18:00:00Z", candidate: 4.25, baseline: 1.5},
    officialTip: "2034-03-20T19:15:00Z",
    officialFinal: {matchupId: "synthetic-matchup-0001", home: 71, away: 67, margin: 4},
    receiptDigests: ["0".repeat(64)],
    attestation: "synthetic test attestation, not an independent check",
  };
  return {...packet, sha256: createHash("sha256").update(JSON.stringify(packet)).digest("hex")};
};
const relabel = packet => {
  const {sha256: _drop, ...body} = {...packet, synthetic: false};
  return {...body, sha256: createHash("sha256").update(JSON.stringify(body)).digest("hex")};
};
// Scoped sentinels: values unique to the injected packets, matched whole so synthetic-replay numbers cannot collide.
const sentinels = [
  /synthetic-matchup-0001/, /other-matchup/, /Synthetic Home/, /Synthetic Away/,
  /(?<![\d.])4\.25(?!\d)/, /(?<![\d.])1\.5(?!\d)/, /\+23(?!\d)/, /(?<![\d.–−-])90(?![\d.])/,
];

test("unverified real game fails closed", () => {
  const html = readFileSync(new URL("scouting-story.html", import.meta.url), "utf8");
  const script = readFileSync(new URL("scouting-story.js", import.meta.url), "utf8");
  const bundle = readFileSync(new URL("scouting-story-data.js", import.meta.url), "utf8");
  const status = /<div id="real-forecast-status"([^>]*)>([^]*?)<\/div>/.exec(html);
  assert.ok(status, "static real-forecast status markup exists");
  assert.doesNotMatch(status[1], /hidden|aria-hidden/);
  const staticStatus = status[2].replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
  assert.match(staticStatus, /Real forecast evidence unavailable/i);
  // The archive documents the matchup and official final; only the verified original lock for a settled pilot game is missing.
  assert.match(staticStatus, /archive[^.]*documents[^.]*McNeese[^.]*Clemson[^.]*official final/i);
  assert.match(staticStatus, /verified original pre-tip lock[^.]*settled pilot game[^.]*unavailable/i);
  assert.match(staticStatus, /pilot card[^.]*stable matchup[^.]*official final/i);
  assert.match(staticStatus, /checksum[^.]*integrity[^.]*contemporaneous evidence[^.]*lock timing/i);
  assert.doesNotMatch(staticStatus, /final[^.]*(unavailable|unverified|not shown)/i);

  const good = syntheticPacket();
  const scenarios = {
    "relabelled synthetic with recomputed SHA-256": relabel(good),
    "missing original lock": (({originalLock, ...rest}) => relabel(rest))(good),
    "mismatched matchup ID": relabel({...good, officialFinal: {...good.officialFinal, matchupId: "other-matchup"}}),
    "mismatched official final": relabel({...good, officialFinal: {...good.officialFinal, home: 90, margin: 23}}),
    "missing packet": undefined,
  };

  const renderAll = packet => {
    const elements = new Map(Array.from(html.matchAll(/\bid="([^"]+)"/g), ([, id]) => [id, new Element()]));
    const window = {};
    runInNewContext(bundle, {window});
    window.SCOUTING_REAL_PACKET = packet;
    window.SCOUTING_STORY.realPacket = packet;
    runInNewContext(script, {
      window,
      document: {getElementById: id => elements.get(id), createElement: () => new Element()},
    });
    const shown = id => contents(elements.get(id));
    return {elements, shown, all: Array.from(elements.keys()).map(id => id + "=" + shown(id)).join("\n")};
  };
  const absent = renderAll(undefined);
  assert.match(absent.shown("fixture-title"), /syn-home vs syn-away/);

  for (const [name, packet] of Object.entries(scenarios)) {
    const {elements, shown, all} = renderAll(packet);
    assert.ok(elements.has("real-forecast-status"), name + ": status element present");
    assert.equal(shown("real-forecast-status"), "", name + ": script leaves static status untouched");
    assert.equal(elements.get("real-forecast-status").hidden, undefined, name);
    assert.equal(all, absent.all, name + ": render identical to absent packet");
    for (const sentinel of sentinels) assert.doesNotMatch(all + " " + staticStatus, sentinel, name);
    // Synthetic replay still works with its valid synthetic data.
    assert.match(shown("fixture-title"), /syn-home vs syn-away/, name);
    assert.match(shown("fixture-lock"), /Candidate[^]*Baseline/, name);
    assert.equal(elements.get("fixture-details").hidden, false, name);
  }
  assert.doesNotMatch(html, /real-forecast-status[^>]*\bhidden\b/);
});

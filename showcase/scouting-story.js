(() => {
  const story = window.SCOUTING_STORY;
  const byId = id => document.getElementById(id);

  if (story?.fixture !== true || !story.game || !story.funnel || !story.paired) {
    byId("fixture-status").textContent = "Synthetic fixture unavailable.";
    return;
  }

  const {game, funnel, paired, receipts} = story;

  function element(tag, text) {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  }

  function renderRows(id, rows) {
    const list = document.createElement("dl");
    for (const [label, value] of rows) {
      const row = document.createElement("div");
      row.append(element("dt", label), element("dd", String(value)));
      list.append(row);
    }
    byId(id).append(list);
  }

  // Retain fractional precision when ordering receipts around the cutoff.
  function utcKey(value) {
    if (typeof value !== "string") return null;
    const match = /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})$/.exec(value);
    if (!match) return null;

    const [, wallTime, fraction = "", offset] = match;
    const local = Date.parse(wallTime + "Z");
    const instant = Date.parse(wallTime + offset);
    if (!Number.isFinite(instant) || !Number.isFinite(local)) return null;
    if (new Date(local).toISOString().slice(0, 19) !== wallTime) return null;

    const utc = new Date(instant).toISOString();
    if (utc.length !== 24) return null;
    return utc.slice(0, 19) + fraction.replace(/0+$/, "");
  }

  function signed(points) {
    if (points > 0) return "+" + points;
    if (points < 0) return "−" + Math.abs(points);
    return "0";
  }

  function count(value) {
    return Number.isSafeInteger(value) && value >= 0 ? value : "Unavailable";
  }

  function appendReceipt(list, source) {
    const item = document.createElement("li");
    item.append(element("span", source.label + " · "), element("code", source.id),
      element("span", " · " + source.observedAt));
    list.append(item);
  }

  byId("fixture-title").textContent = game.title ?? "Fictional matchup";
  byId("fixture-why").textContent = game.why ?? "";

  const lock = utcKey(game.lockedAt);
  const tipoff = utcKey(game.tipoff);
  const settled = utcKey(game.settledAt);
  const lockedPair = lock !== null && tipoff !== null && lock < tipoff &&
    Number.isFinite(game.candidate) && Number.isFinite(game.baseline);
  const hasOutcome = tipoff !== null && settled !== null && tipoff < settled && Number.isFinite(game.actual);

  renderRows("fixture-lock", [
    ["Locked", lock ? game.lockedAt : "Unavailable"],
    ["Tipoff", tipoff ? game.tipoff : "Unavailable"],
    ["Candidate", lockedPair ? signed(game.candidate) : "Unavailable"],
    ["Baseline", lockedPair ? signed(game.baseline) : "Unavailable"],
  ]);
  if (!lockedPair) {
    byId("fixture-lock").append(element("p", "A valid pair needs both margins and a lock timestamp earlier than tipoff."));
  }
  renderRows("fixture-outcome", [
    ["Settled", hasOutcome ? game.settledAt : "Unavailable"],
    ["Actual margin", hasOutcome ? signed(game.actual) : "Unavailable"],
  ]);
  if (lockedPair && hasOutcome) {
    const error = estimate => Math.abs(estimate - game.actual).toLocaleString("en-US", {maximumFractionDigits: 6});
    renderRows("fixture-outcome", [
      ["Candidate absolute error", error(game.candidate)],
      ["Baseline absolute error", error(game.baseline)],
    ]);
  }

  const preTip = byId("fixture-receipts");
  const postgame = byId("fixture-outcome-receipts");
  const outcomeIds = new Set(Array.isArray(receipts?.outcome) ? receipts.outcome : []);
  // In the basic bundle, sources are the receipt list. An explicit lock list narrows it.
  const lockIds = Array.isArray(receipts?.lock) ? new Set(receipts.lock) : null;
  let preTipCount = 0;
  for (const source of Array.isArray(game.sources) ? game.sources : []) {
    if (typeof source?.id !== "string" || !source.id.trim() || typeof source.label !== "string") continue;
    const observed = utcKey(source.observedAt);
    if (observed === null) continue;

    if (outcomeIds.has(source.id)) {
      if (hasOutcome && tipoff < observed && observed <= settled) appendReceipt(postgame, source);
    } else if (lockedPair && observed < lock && observed < tipoff && (!lockIds || lockIds.has(source.id))) {
      appendReceipt(preTip, source);
      preTipCount++;
    }
  }
  if (preTipCount === 0) {
    preTip.append(element("li", "No pre-tip receipts eligible at the forecast lock."));
  }

  const funnelRows = [
    ["Declared", count(funnel.declared)], ["Locked", count(funnel.locked)],
    ["Skipped", count(funnel.skipped)], ["Scored", count(funnel.scored)],
  ];
  if (funnel.voidScheduleChanged !== undefined) {
    funnelRows.push(["Voided after schedule change", count(funnel.voidScheduleChanged)]);
  }
  if (funnel.requiresReview !== undefined) {
    funnelRows.push(["Requires review", count(funnel.requiresReview)]);
  }
  for (const [reason, total] of Object.entries(funnel.skipReasons ?? {})) {
    funnelRows.push(["Skip reason · " + reason.replaceAll("_", " "), count(total)]);
  }
  renderRows("fixture-funnel", funnelRows);

  const matched = count(paired.n);
  const pairedRows = [];
  const mae = value => Number.isFinite(value) && value >= 0 ? value.toFixed(2) + " pts" : "Unavailable";
  if (typeof matched === "number" && matched > 0) {
    pairedRows.push(["Candidate", mae(paired.candidateMae)], ["Baseline", mae(paired.baselineMae)]);
  }
  const matchLabel = matched === 1 ? "matched game" : "matched games";
  byId("fixture-paired").append(element("p", matched + " " + matchLabel));
  if (pairedRows.length) renderRows("fixture-paired", pairedRows);

  byId("fixture-details").hidden = false;
  byId("fixture-status").textContent = "";
})();

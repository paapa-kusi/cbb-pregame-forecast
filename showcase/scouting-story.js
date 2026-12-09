(() => {
  const story = window.SCOUTING_STORY;
  const byId = id => document.getElementById(id);

  if (story?.fixture !== true || !story.game || !story.funnel || !story.paired) {
    byId("fixture-status").textContent = "Synthetic fixture unavailable. Reload the page to retry.";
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

(() => {
  const id = name => document.getElementById(name);
  const query = id("query");
  if (!query?.addEventListener) return;
  const rows = [...document.querySelectorAll(".game")];
  const tabs = [...document.querySelectorAll("[data-view]")];
  const league = id("slate");
  let game = "vermont";
  let view = "brief";

  function filter() {
    const search = query.value.trim().toLowerCase();
    for (const row of rows) {
      row.hidden = league.value === "W" || !(row.dataset.date + " " + row.textContent.toLowerCase()).includes(search);
    }
    const empty = rows.every(row => row.hidden);
    id("empty").textContent = empty ? (league.value === "W"
      ? "No women’s game receipts in this archive. Season results are available in Evidence."
      : "No matching games.") : "";
    id("reset").hidden = !empty;
    id("detail").hidden = !rows.some(row => !row.hidden && row.dataset.game === game);
  }
  function render() {
    const route = /^#(vermont|mcneese|lemoyne)-(brief|lock|baseline)$/.exec(location.hash);
    if (route) {
      [, game, view] = route;
    } else if (!location.hash || location.hash === "#matchup") {
      game = "vermont";
      view = "brief";
    }
    for (const row of rows) {
      if (row.dataset.game === game) row.setAttribute("aria-current","true");
      else row.removeAttribute("aria-current");
    }
    const selected = rows.find(row => row.dataset.game === game);
    id("game-title").textContent = selected.querySelector("strong").textContent;
    id("dateline").textContent = selected.querySelector("small").textContent + " / Archive";
    id("state").textContent = selected.querySelector("span").textContent;
    id("state").dataset.state = {vermont:"locked", mcneese:"archive", lemoyne:"horizon"}[game];
    for (const tab of tabs) {
      tab.href = "#" + game + "-" + tab.dataset.view;
      if (tab.dataset.view === view) tab.setAttribute("aria-current","page");
      else tab.removeAttribute("aria-current");
    }
    const panel = game !== "vermont" && view !== "brief" ? game + "-unavailable" : game + "-" + view;
    for (const article of id("detail").querySelectorAll("article")) article.hidden = article.id !== panel;
    id("announcement").textContent = id("game-title").textContent + ", " + tabs.find(tab => tab.dataset.view === view).textContent;
    filter();
  }
  function report() {
    for (const panel of document.querySelectorAll("[data-report]")) panel.hidden = panel.dataset.report !== id("season-league").value;
  }
  for (const control of [...rows, ...tabs]) {
    control.addEventListener("click", event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (location.hash !== control.hash) history.pushState({search: query.value, league: league.value}, "", control.hash);
      updateSectionNav();
      render();
      if (control.dataset.game) focusMatchup();
    });
  }
  function focusMatchup() {
    id("game-title").focus({preventScroll:true});
    id("detail").scrollIntoView({block:"nearest"});
  }
  league.addEventListener("change", filter);
  query.addEventListener("input", filter);
  id("reset").addEventListener("click", () => {
    query.value = ""; league.value = "M"; filter(); query.focus();
  });
  id("evidence-link").addEventListener("click", () => {
    id("evidence-reports").open = true;
    id("season-league").value = league.value;
    id("season-league").dispatchEvent(new Event("change"));
  });
  id("season-league").addEventListener("change", report);
  function updateSectionNav() {
    const evidence = id(location.hash.slice(1))?.closest("#season-results, #evidence-reports");
    const current = evidence ? "evidence-link" : "desk-link";
    for (const name of ["desk-link", "evidence-link"]) {
      if (name === current) id(name).setAttribute("aria-current", "location");
      else id(name).removeAttribute("aria-current");
    }
  }
  function openEvidenceTarget() {
    updateSectionNav();
    const target = id(location.hash.slice(1));
    if (target?.closest("#evidence-reports")) id("evidence-reports").open = true;
    if (target?.matches("section.section")) target.querySelector("h2")?.focus();
  }
  window.addEventListener("hashchange", () => {
    openEvidenceTarget();
    if (!location.hash || location.hash === "#matchup" || rows.some(row => location.hash.startsWith("#" + row.dataset.game + "-"))) {
      query.value = history.state?.search || "";
      league.value = history.state?.league || "M";
      render();
      focusMatchup();
    }
  });
  // Chrome applies the initial fragment scroll after deferred scripts run.
  window.addEventListener("load", () => requestAnimationFrame(openEvidenceTarget));
  for (const link of document.querySelectorAll('#evidence-link, #season-results a[href^="#"]')) {
    link.addEventListener("click", event => {
      if (link.hash === location.hash && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
        event.preventDefault();
        openEvidenceTarget();
      }
    });
  }
  openEvidenceTarget();
  report();
  render();
})();

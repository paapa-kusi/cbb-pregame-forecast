(() => {
  "use strict";
  const choices = window.PREGAME_ARCHIVE;
  const controls = document.querySelector("#archive-controls");
  if (!controls || !choices?.length) return;
  const result = document.querySelector("#archive-result");
  const trail = document.querySelector("#archive-evidence");
  const labels = { no_evidence: "NO ELIGIBLE NOTICE", postponed: "POSTPONED", rescheduled: "RESCHEDULED", final: "FINAL" };
  const element = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const buttons = choices.map(({ label }, i) => {
    const button = element("button", "Before " + label);
    button.type = "button";
    button.addEventListener("click", () => render(i));
    controls.append(button);
    return button;
  });
  function render(active) {
    const view = choices[active];
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(i === active)));
    const newest = view.evidence.at(-1);
    result.replaceChildren(
      element("p", labels[view.status] + " · " + view.matchup.toUpperCase(), "eyebrow"),
      element("h3", newest?.title || "No dated source yet"),
      element("p", newest?.detail || "None of the three curated publications predates the selected day. This does not imply the game had never been announced.")
    );
    trail.replaceChildren(...view.evidence.map((evidence) => {
      const row = element("li");
      const link = element("a", evidence.title);
      link.href = evidence.url;
      const day = element("time", evidence.published_on);
      day.dateTime = evidence.published_on;
      row.append(day, link, element("span", evidence.authority));
      return row;
    }));
  }
  render(1);
  const pilot = document.querySelector("#pilot-results");
  const report = window.PREGAME_PILOT;
  if (!pilot || !report) return;
  const count = (n) => Number(n).toLocaleString("en-US");
  const title = element("h3", count(report.holdout_games_scored) + " scored games. Three honest baselines.");
  title.id = "pilot-title";
  const numbers = element("div", null, "pilot-metrics");
  const metrics = { zero: "Zero margin MAE", home_edge: "Home edge MAE",
    recent_margin_plus_home_edge: "Recent form + home edge MAE" };
  for (const [metric, label] of Object.entries(metrics)) {
    const cell = element("div");
    cell.append(element("strong", report.mae_points[metric].toFixed(2)), element("span", label));
    numbers.append(cell);
  }
  const notes = element("p", "Lower is better (points). " + count(report.raw_rows) +
    " CBBD export rows" + (report.possibly_truncated ? " (capped)" : "") + ", " + count(report.eligible_games) +
    " eligible games, " + report.first_game_day + " to " + report.last_game_day +
    " UTC. Holdout from " + report.test_from_inclusive_utc_day + "; training uses only earlier UTC dates. ");
  const link = element("a", "Open the original exporter");
  link.href = report.source;
  notes.append(element("strong", "Not live accuracy or proof of historical publication time. "), link);
  pilot.replaceChildren(element("p", "PRIVATE CSV ANALYSIS · PAIRED RETROSPECTIVE PILOT", "eyebrow"),
    title, numbers, notes);
})();

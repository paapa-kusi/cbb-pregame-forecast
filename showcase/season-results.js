(() => {
  const byId = id => document.getElementById(id);
  const league = byId("season-league");
  const body = byId("season-results-body");
  const status = byId("season-results-status");
  const labels = {
    zero: "Zero margin",
    site_edge: "Fitted home edge",
    elo: "Margin Elo",
    efficiency: "Adjusted efficiency",
  };

  function display(value, digits) {
    if (!Number.isFinite(value)) return "Unavailable";
    return digits === undefined ? value.toLocaleString("en-US") : value.toFixed(digits);
  }

  function row(label, scores) {
    const tr = document.createElement("tr");
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = label;
    tr.append(heading);
    for (const value of [display(scores.n), display(scores.mae, 2),
      display(scores.rmse, 2), display(scores.brier, 4)]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      tr.append(cell);
    }
    return tr;
  }

  function render() {
    const report = window.PREGAME_SEASON_RESULTS?.[league.value];
    const models = report?.models;
    body.hidden = !models;
    status.textContent = models ? report.coverage : "Season results are unavailable for this league.";
    if (!models) return;
    byId("season-results-caption").textContent =
      league.options[league.selectedIndex].text + " Division I · matched games";
    byId("season-results-rows").replaceChildren(
      ...Object.entries(labels).map(([key, label]) => row(label, models[key] || {}))
    );
  }

  league.addEventListener("change", render);
  render();
})();

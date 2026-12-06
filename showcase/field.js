(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };
  const data = window.FIELD_NOTES;
  if (!data?.field || !data?.backtest) {
    $("field-status").textContent = "No public-source snapshot loaded. Regenerate Field Notes with the local CLI.";
    return;
  }

  const {field, backtest} = data;
  const sourceNames = {
    clemson_schedule: "Clemson schedule", lemoyne_schedule: "Le Moyne schedule",
    acc_schedule: "ACC schedule", clemson_auburn_recap: "Clemson recap",
    lemoyne_lafayette_box: "Le Moyne box score", clemson_preview: "Clemson preview",
    mcneese_preview: "McNeese preview", ncaa_result: "Official box score",
  };
  const match = (g) => g.away + (g.site === "neutral" ? " vs " : " at ") + g.home;
  const display = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", month: "short", day: "numeric", year: "numeric",
    hour: "numeric", minute: "2-digit", timeZoneName: "short",
  });
  const scheduleTime = (game) => game.tipoff ? display.format(new Date(game.tipoff)) : game.game_date_et + " · time not fixed";
  const link = (key) => {
    const a = el("a", sourceNames[key] || key.replaceAll("_", " "));
    a.href = field.sources[key];
    return a;
  };
  const links = (keys) => {
    const p = el("div");
    for (const key of keys) p.append(link(key));
    return p;
  };
  const checked = new Date(field.observed_at);
  const age = Date.now() - checked.getTime();
  let freshness = "";
  if (age < 0) freshness = "The capture time is ahead of this device’s clock. ";
  if (age >= 72 * 60 * 60 * 1000) freshness = "This snapshot is stale. ";
  $("field-status").textContent = "Captured " + display.format(checked) + ". "
    + freshness
    + "Schedules can change. Check the official listings before relying on a time.";
  const featured = field.schedule.find((g) => g.sources.includes("acc_schedule")) ?? field.schedule[0];
  if (featured) {
    const block = el("article", null, "field-feature");
    block.append(el("p", "FEATURED IN THIS CAPTURE", "eyebrow"), el("h3", match(featured)), el("p", scheduleTime(featured)), links(featured.sources));
    $("field-feature").append(block);
  }

  const controls = $("slate-filter");
  for (const {team, overall, recent_five, evidence} of field.teams) {
    const option = el("option", team);
    option.value = team;
    controls.append(option);
    const card = el("article", null, "scorecard");
    card.append(el("h3", team));
    const choices = [["Captured record", overall.wins + "–" + overall.losses],
      ["Last five", recent_five.wins + "–" + recent_five.losses],
      ["Last five margin", (recent_five.average_margin >= 0 ? "+" : "") + recent_five.average_margin]];
    const dl = el("dl", null, "metrics");
    for (const [label, value] of choices) {
      const cell = el("div");
      cell.append(el("dt", label), el("dd", value));
      dl.append(cell);
    }
    card.append(dl, el("p", overall.games + " captured finals · mean margin in points", "score-note"));
    $("field-records").append(card);
    for (const game of evidence) {
      const row = el("li");
      row.append(el("strong", team + " vs " + game.opponent), el("span", game.game_date + " · " + game.venue + " · " + game.points_for + "–" + game.points_against), link(game.source));
      $("field-finals").append(row);
    }
  }

  function renderSlate() {
    const games = field.schedule.filter((g) => !controls.value || [g.away, g.home].includes(controls.value));
    $("field-slate-title").textContent = games.length + " scheduled fixtures from this capture";
    const rows = games.map((g) => {
      const row = el("li");
      row.append(el("strong", match(g)), el("span", scheduleTime(g)), links(g.sources));
      return row;
    });
    $("field-slate").replaceChildren(...rows);
  }
  controls.addEventListener("change", renderSlate);
  renderSlate();

  const archived = field.historical;
  $("field-archive").append(el("h3", "Archived pregame vs. outcome"), el("p", archived.matchup + " · " + display.format(new Date(archived.tipoff))));
  for (const item of archived.pregame) {
    const p = el("p", item.team + " entered " + item.wins + "–" + item.losses + " · published " + item.published_on + ". ");
    p.append(link(item.source));
    $("field-archive").append(p);
  }
  const r = archived.result;
  const out = el("p", "Postgame only: " + r.winner + " " + r.winner_points + ", " + r.loser + " " + r.loser_points + ". ");
  out.append(link(r.source));
  $("field-archive").append(out);

  $("field-backtest").append(el("h3", "Walk-forward check on real finals"), el("p",
    backtest.actual_sample + " held-out games · mean absolute margin error in points · lower is better."));
  const methods = el("div", null, "field-methods");
  for (const [key, label] of [["zero_margin", "Zero-margin baseline"], ["season_to_date", "Prior season-to-date mean"], ["rolling_three", "Last-three mean"]]) {
    const card = el("article", null, "compare-card");
    const score = backtest.scores[key];
    card.append(el("p", label), el("b", score == null ? "Not enough data" : score.toFixed(2)));
    methods.append(card);
  }
  $("field-backtest").append(methods, el("p", "Only strictly earlier game dates are used as features. This small retrospective sample does not establish publication-time accuracy or predictive value."));
})();

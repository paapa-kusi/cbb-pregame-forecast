"use strict";
(() => {
  const data = window.PREGAME_LIVE;
  const status = document.getElementById("status");
  const STALE_HOURS = 36;
  const el = (tag, text, attrs = {}) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  };
  const num = (value, digits = 1) => (value === null || value === undefined ? "—" : value.toFixed(digits));
  const pct = (value) => (value === null || value === undefined ? "—" : Math.round(value * 100) + "%");
  const sign = (value) => (value > 0 ? "+" : value < 0 ? "−" : "") + Math.abs(value).toFixed(1);
  const when = (iso, options) => new Date(iso).toLocaleString([], options);

  // "Duke −7.5": the favorite and its margin, from a home-minus-away margin.
  const spread = (game, margin) => {
    if (margin === null || margin === undefined) return "—";
    if (margin === 0) return "Pick’em";
    return (margin > 0 ? game.home : game.away) + " −" + Math.abs(margin).toFixed(1);
  };
  // ESPN lists DraftKings; anything else is named beside the number. No line: say why, as of the forecast.
  const NO_LINE = { no_line: "no usable line", unmatched: "line not matched", api_error: "odds source failed",
                    not_polled: "not checked at forecast" };
  const vegas = (game) => game.market_margin === null && NO_LINE[game.market_status] ? NO_LINE[game.market_status] :
    spread(game, game.market_margin) +
    (game.market_provider && game.market_provider !== "DraftKings" ? " (" + game.market_provider + ")" : "");
  const edge = (game) => {
    if (game.edge === null || game.edge === undefined) return "—";
    if (Math.abs(game.edge) < 0.05) return "0.0";
    return (game.edge > 0 ? game.home : game.away) + " +" + Math.abs(game.edge).toFixed(1);
  };
  const matchup = (game) => game.away + (game.neutral ? " vs " : " at ") + game.home;
  const tag = (league) => el("span", league === "M" ? "MEN" : "WOMEN", { class: "tag" });

  function metric(label, value, note) {
    const wrap = el("div");
    wrap.append(el("dt", label));
    const dd = el("dd", value);
    if (note) dd.append(el("small", note));
    wrap.append(dd);
    return wrap;
  }

  function card(name, league, line) {
    const article = el("article", undefined, { class: "card" });
    const heading = el("h3", name);
    heading.append(" ", el("span", "n=" + line.versus_market.games + " vs Vegas", { class: "n" }));
    article.append(heading);
    article.append(el("p", line.settled + " settled · " + line.pending + " locked and waiting" +
      (line.voided ? " · " + line.voided + " voided" : ""), { class: "sub" }));
    const dl = el("dl", undefined, { class: "metrics" });
    const versus = line.versus_market;
    dl.append(metric("Model error (MAE)", num(line.mae), line.settled ? "points per game" : ""));
    dl.append(metric("Vegas error (MAE)", versus.games ? num(versus.market_mae) : "n/a",
      versus.games ? "model on the same " + versus.games + (versus.games === 1 ? " game: " : " games: ") + num(versus.model_mae)
        : league === "W" ? "few women’s games have a public line" : "needs a settled game with a line"));
    dl.append(metric("Picked the winner", pct(line.win_accuracy)));
    dl.append(metric("Brier score", num(line.brier, 3), "lower is better"));
    article.append(dl);
    const sources = Object.entries(versus.providers || {});
    if (sources.some(([name]) => name !== "DraftKings")) {
      article.append(el("p", "Lines in this comparison: " + sources.map(([name, count]) => name + " " + count).join(", "), { class: "extra" }));
    }
    const elo = line.versus_elo;
    if (elo && elo.games) {
      article.append(el("p", "Previous Elo model on the same " + elo.games + " games: MAE " + num(elo.elo_mae) +
        " (this model: " + num(elo.model_mae) + ")", { class: "extra" }));
    }
    {
      const ats = versus.ats;
      const extra = el("p", undefined, { class: "extra" });
      extra.textContent = versus.games
        ? "Against the closing spread: " + ats.win + "–" + ats.loss + (ats.push ? "–" + ats.push : "") +
          " · Closing-line value: " + (versus.clv_mean === null ? "—" : sign(versus.clv_mean) + " pts") +
          (versus.gap_ci95 ? " · Model minus Vegas MAE: " + sign(versus.model_mae - versus.market_mae) +
            " (95% range " + versus.gap_ci95.map(sign).join(" to ") + ")" : "")
        : "Against the spread and closing-line value appear once locked games with a line are settled.";
      article.append(extra);
    }
    return article;
  }

  function renderRecord() {
    const host = document.getElementById("record-cards");
    host.replaceChildren(card("Men’s", "M", data.leagues.M), card("Women’s", "W", data.leagues.W));
    const test = data.backtest;
    const feed = test && test.feed;
    document.getElementById("backtest").textContent = test
      ? "Backtest of the same model (measured, not live), seasons ending " + test.seasons + ": men’s MAE " +
        test.M.mae.toFixed(3) + " over " + test.M.games.toLocaleString() + " games, women’s MAE " +
        test.W.mae.toFixed(3) + " over " + test.W.games.toLocaleString() + " games. The previous Elo model scored " +
        test.M.elo_mae.toFixed(3) + " and " + test.W.elo_mae.toFixed(3) + ". On this site’s own ESPN feed (" + feed.seasons +
        "): men’s " + feed.M.mae.toFixed(3) + ", women’s " + feed.W.mae.toFixed(3) + "."
      : "";
  }

  function cell(row, label, content, className) {
    const td = el("td", content instanceof Node ? undefined : content, { "data-label": label });
    if (content instanceof Node) td.append(content);
    if (className) td.className = className;
    row.append(td);
  }

  let slateFilter = "all";
  let slateTimer;
  const slateRows = new Map();      // "league:game" -> its row, kept so a redraw never disturbs a row that stays
  const slateKey = (game) => game.league + ":" + game.game;

  function slateRow(game) {
    const row = el("tr");
    cell(row, "Tip", when(game.tip, { weekday: "short", hour: "numeric", minute: "2-digit", timeZoneName: "short" }));
    const label = el("span", matchup(game));
    const holder = el("span");
    holder.append(tag(game.league), label);
    cell(row, "Game", holder, "game");
    cell(row, "Model", spread(game, game.model_margin));
    cell(row, "Vegas", vegas(game), game.market_margin === null ? "dim" : "");
    cell(row, "Win %", pct(game.win_prob === null ? null : (game.model_margin >= 0 ? game.win_prob : 1 - game.win_prob)) +
      " " + (game.model_margin >= 0 ? game.home : game.away));
    cell(row, "Edge", edge(game), game.edge === null ? "dim" : "good");
    return row;
  }

  function renderSlate(filter = slateFilter) {
    slateFilter = filter;
    const body = document.querySelector("#slate-table tbody");
    // The record is rebuilt only when a job runs, so a game that has tipped since then is dropped here.
    const now = Date.now();     // one reading, so the table and the next redraw agree on who has tipped
    const games = data.slate.filter((game) => (filter === "all" || game.league === filter) && Date.parse(game.tip) > now);
    const listed = new Set(games.map(slateKey));
    for (const [id, row] of slateRows) {
      if (!listed.has(id)) { row.remove(); slateRows.delete(id); }
    }
    let at = body.firstElementChild;
    for (const game of games) {     // only rows that appear, leave or move are touched
      let row = slateRows.get(slateKey(game));
      if (!row) slateRows.set(slateKey(game), row = slateRow(game));
      if (row === at) at = at.nextElementSibling;
      else body.insertBefore(row, at);
    }
    document.getElementById("slate-table").hidden = !games.length;
    document.getElementById("slate-empty").hidden = games.length > 0;
    // Redraw when the next game tips, so an open page never keeps a game that has started.
    clearTimeout(slateTimer);
    const next = Math.min(...data.slate.map((game) => Date.parse(game.tip)).filter((tip) => tip > now));
    if (Number.isFinite(next)) slateTimer = setTimeout(() => renderSlate(), Math.max(0, next - Date.now()));
  }

  function renderResults() {
    const body = document.querySelector("#results-table tbody");
    body.replaceChildren();
    for (const game of data.recent) {
      const row = el("tr");
      cell(row, "Final", game.away + " " + game.away_score + ", " + game.home + " " + game.home_score);
      const holder = el("span");
      holder.append(tag(game.league), el("span", matchup(game)));
      cell(row, "Game", holder, "game");
      cell(row, "Model", spread(game, game.model_margin));
      cell(row, "Vegas", vegas(game), game.market_margin === null ? "dim" : "");
      cell(row, "Model miss", game.error.toFixed(1) + " pts");
      cell(row, "Against the spread", game.ats ? { win: "Model side covered", loss: "Model side missed", push: "Push" }[game.ats] : "—",
        game.ats ? "" : "dim");
      body.append(row);
    }
    document.getElementById("results-table").hidden = !data.recent.length;
    document.getElementById("results-empty").hidden = data.recent.length > 0;
  }

  function fail(message) {
    status.textContent = message;
    status.dataset.state = "error";
    for (const id of ["slate-table", "results-table"]) document.getElementById(id).hidden = true;
  }

  function init() {
    if (!data || !data.leagues) return fail("The live record didn’t load. Reload the page, or read the ledger directly on GitHub.");
    renderRecord();
    renderSlate("all");
    document.addEventListener("visibilitychange", () => { if (!document.hidden) renderSlate(); });   // timers sleep in a hidden tab
    setInterval(() => renderSlate(), 30000);     // and the clock can jump (sleep, a correction) with no timer due
    renderResults();
    for (const button of document.querySelectorAll(".chips button")) {
      button.addEventListener("click", () => {
        for (const other of document.querySelectorAll(".chips button")) other.setAttribute("aria-pressed", String(other === button));
        renderSlate(button.dataset.league);
      });
    }
    const asOf = data.as_of ? new Date(data.as_of) : null;
    const stale = asOf !== null && Date.now() - asOf.getTime() > STALE_HOURS * 3600 * 1000;
    const total = data.leagues.M.settled + data.leagues.W.settled;
    const note = data.verification === "git" ? ". Only forecasts proven pre-tip by their commit time are counted" : "";
    status.textContent = (asOf ? "Updated " + when(data.as_of, { dateStyle: "medium", timeStyle: "short" }) +
      " · " + total + " settled" : "Waiting for the first locked games") +
      (data.unverified_pairs ? " · " + data.unverified_pairs + " excluded as unverified" : "") +
      (stale ? " · This page is out of date" : "") + note + ".";
    if (stale) status.dataset.state = "stale";
  }

  init();
})();

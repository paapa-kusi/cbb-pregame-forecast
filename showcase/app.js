/* The browser renders the CLI's generated evidence. It does not recompute scores. */
(() => {
  "use strict";
  const model = window.SCOUTING_DEMO;
  const byId = (id) => document.getElementById(id);
  const node = (tag, text, kind) => {
    const result = document.createElement(tag);
    if (text != null) result.textContent = text;
    if (kind) result.className = kind;
    return result;
  };
  const time = (value) => {
    const result = node("time", value.replace(".000000Z", "Z").replace("T", " "));
    result.dateTime = value;
    return result;
  };
  const anchorId = (id) => "evidence-" + encodeURIComponent(id);
  const controls = byId("scenario-controls");
  const context = byId("scenario-context");
  if (!model || !Array.isArray(model.scenarios) || !model.scenarios.length) {
    context.textContent = "Replay data is unavailable. Regenerate the snapshots with the local Python CLI.";
    return;
  }

  const buttons = new Map();
  for (const scenario of model.scenarios) {
    const button = node("button", scenario.label);
    button.type = "button";
    button.addEventListener("click", () => show(scenario));
    controls.append(button);
    buttons.set(scenario.id, button);
  }

  function show({id, brief, note}) {
    for (const [key, button] of buttons) button.setAttribute("aria-pressed", String(key === id));
    context.replaceChildren(node("span", "Exclusive cutoff: "), time(brief.cutoff), node("span", " · " + note));

    const cards = byId("scorecards");
    const evidence = byId("evidence-list");
    cards.replaceChildren();
    evidence.replaceChildren();
    let count = 0;
    for (const team of brief.teams) {
      const card = node("article", null, "scorecard");
      card.append(node("h3", team.team));
      const list = node("dl", null, "metrics");
      for (const [label, result] of [["Recent form", team.form], ["Conference", team.conference], ["Non-conference", team.non_conference]]) {
        const metric = node("div");
        const available = result.status === "ok";
        metric.append(node("dt", label), node("dd", available ? result.wins + "–" + result.losses : "No evidence", available ? null : "no-evidence"));
        list.append(metric);
      }
      card.append(list);
      if (team.form.source_ids.length) {
        const sources = node("p", "Form evidence: ", "score-note");
        for (const id of team.form.source_ids) {
          const link = node("a", id);
          link.href = "#" + anchorId(id);
          link.addEventListener("click", (event) => {
            const target = byId(anchorId(id));
            if (target) {
              event.preventDefault();
              target.scrollIntoView({block: "nearest"});
              target.focus({preventScroll: true});
            }
          });
          sources.append(link);
        }
        card.append(sources);
      }
      cards.append(card);

      for (const entry of team.evidence) {
        const row = node("article", null, "evidence-row");
        row.id = anchorId(entry.source_id);
        row.tabIndex = -1;
        const source = node("div");
        source.append(node("strong", entry.source_id), node("span", team.team));
        const score = node("div");
        score.append(node("strong", entry.points_for + "–" + entry.points_against), node("span", entry.conference ? "Conference" : "Non-conference"));
        const completed = node("div");
        completed.append(node("span", "Completed (UTC)"), time(entry.completed_at));
        const published = node("div");
        published.append(node("span", "Available (UTC)"), time(entry.available_at));
        row.append(source, score, completed, published);
        evidence.append(row);
        count += 1;
      }
    }
    if (!count) evidence.append(node("p", "No source was eligible at this cutoff. The workbench does not guess a record.", "evidence-empty"));
    byId("evidence-count").textContent = count + (count === 1 ? " source selected" : " sources selected");
  }

  const comparison = byId("comparison");
  for (const [label, metric] of [["Point-in-time query", "point_in_time"], ["Whole-day baseline", "date_only_latest"]]) {
    const result = model.comparison[metric];
    const card = node("article", null, "compare-card");
    card.append(node("p", label), node("b", result.correct + "/" + result.total), node("span", "exact source selections"));
    comparison.append(card);
  }
  show(model.scenarios[0]);
})();

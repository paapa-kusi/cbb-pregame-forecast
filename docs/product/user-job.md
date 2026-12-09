# Scouting Desk user job

A college basketball scout or analyst opens a matchup to decide what evidence they can cite in a pregame brief. A portfolio reviewer should be able to repeat the same workflow and explain what the forecast knew at lock, what eventually settled, and which comparison is supported.

## First action and default

Open the desk with Vermont at Florida selected as an explicitly dated, archived example. The first action is selecting a matchup row. The default brief should already show the teams, venue or site basis when known, scheduled tip, receipt status and source observation time. Use the same matchup identity throughout Brief, Locked forecast and Baseline. Keep the matchup list visible beside the detail on desktop and before the detail on mobile. A selection changes the detail and its evidence links. Subsequent section navigation moves within that selected detail. The current matchup and view should survive back navigation and direct links. Keep unrelated season results, synthetic replay and manual pilot reachable as secondary views.

The baseline view uses the paired incumbent only where that forecast shares the game's frozen receipt. Label it “Incumbent model” and label the rolling forecast separately. Attach both to Florida margin in points. Reveal the official final and per-game errors as settlement evidence, with the archived cohort count nearby. The term “baseline” also appears in season and manual-pilot results, so name those scopes beside their numbers. [Evidence map](receipts.md)

## Measured baseline friction

1. The story lands on McNeese–Clemson and has section links but no matchup selector. “Before tipoff” supplies a dated archive brief for that game. “Forecast checkpoint” opens Vermont–Florida, so the attempted same-matchup path switches games.
2. The first viewport gives the final strong emphasis while the lock is farther down. The checkpoint started at about y=1,746 desktop and y=2,225 mobile from initial load. At 390 px the visitor must read through vertically stacked pregame and final sections or jump by section link.
3. The season results link leads to a retrospective league comparison covering 22,463 men's games. The real game-level incumbent is already inside the checkpoint, alongside rolling. The top-level anchors give visitors no same-game path from lock to incumbent, or clear cue about which comparison shares the game.

[Capture notes](baseline/README.md)

## Field patterns

- ESPN’s dated college basketball scoreboard repeats teams and scores per game, pairs them with an explicit FINAL state, and offers separate Recap and Box Score links. Use concise repeated matchup rows with textual status and a clear selection action, then expose evidence links in the selected detail. Cite the public reference for the pattern only. [ESPN scoreboard, Dec. 7 archive](https://assets.espn.com/ncb/2000/991207/sco.html)
- KenPom’s FanMatch documentation binds the probability field to the home team and distinguishes it from predicted scores. Its public site notes also describe opening win probability graphs from FanMatch. Keep the team name, metric, and unit attached to each prominent number. For this desk the supported metric is signed Florida margin in points, and win probability reads “Unavailable.” The FiveThirtyEight 2023 public interactive redirected to ABC News during inspection. KenPom’s public documentation provided the fallback without opening a subscriber view. [KenPom FanMatch fields](https://kenpom.com/api-documentation.php) · [KenPom site notes](https://kenpom.com/blog/site-updates/)

References reviewed December 7, 2026 for presentation patterns. Use original styling and existing project evidence. Publisher layouts, source text, logos and data feeds stay with their publishers.

## Layout, interaction and acceptance

Use a compact 8 px spacing rhythm, 16 px interior spacing and 24–32 px between major groups. Set the body at about 16 px with 1.5 line height and use tabular numerals on scores, margin and time. Use a system font stack for offline rendering. Give rows and controls at least 44 px targets, visible keyboard focus and a textual selected state. Maintain 4.5:1 body-text contrast and 3:1 control and focus contrast. Use native links for navigation, document order matching the mobile reading order, and a concise announcement when in-place selection updates the detail. Use immediate updates with reduced motion respected.

At both 1440×900 and 390×844, the visitor should be able to open the desk, follow Vermont–Florida through brief, lock and incumbent, and select McNeese–Clemson to see its unavailable lock state. A dated zero-scored scoreboard shows “No scored pairs” and leaves paired error unavailable. Pending, withheld and outside-horizon states need explicit wording. If the evidence map has no named example of a pending game, explain it in the aggregate. Keep the row, title, forecast and baseline in sync when switching in either direction. Check actual keyboard use, no horizontal document overflow, direct links and focus visibility at both viewports. The initial brief should remain readable if scripting fails.

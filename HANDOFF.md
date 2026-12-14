# Maintainer handoff

## December 13 · Live pipeline and model v5.1 (`claude/v5-cbb`)

Not merged, not deployed. The sections below this one are earlier history, and their open work on schedules, finals and a public scoreboard is replaced by this branch.

**Review.** Gemini (`gemini-pro-orchestrator-argon`) rejected `c817bbe` with four blockers, all fixed. A second pass on `50e25bd` signed off with zero blockers. The only later change is a Python 3.10 fix to the Odds API poll log, found by that review.

**Checks.** 250 Python tests pass on 3.10, 3.12 and 3.13 (macOS), and on 3.10 and 3.13 (Linux container). Node tests 10 pass, browser and axe audit 0 violations, Playwright 32 pass. `live.yml`'s engine, publish and staging steps ran against a copy of the live data branch with a local remote.

**Measured.** Kaggle walk-forward 2022-25: men MAE 8.9626 (target 9.05 met), women 9.6012 (target 9.60 missed by 0.0012). ESPN-feed 2025-26: men 9.182, women 9.732; `prior_decay_tau` was chosen on that feed, so the live ledger is the clean holdout. No live settled pairs for the shipped model yet.

### PR text

Title: `Live ledger on ESPN with efficiency model v5.1, settlement and Vegas comparison`

```markdown
## What
- `live.py`: locks forecasts up to 18 h before tip, settles from ESPN finals, voids postponed or unresolved games, and counts a row only when its git commit time proves it was made before tip.
- Model v5.1 (opponent-adjusted efficiency ratings with prior seasons) replaces the 4-day Elo. The live lock and the backtest call the same `fit_predict`.
- DraftKings lines from ESPN at lock and before tip; model vs Vegas MAE, against-the-spread and closing-line value, with n per league.
- New homepage: season record, today's slate, recent results.
- `.github/workflows/live.yml` replaces `live-ledger.yml`.

## Measured
| | Men | Women |
| --- | --- | --- |
| Kaggle walk-forward 2022-25, MAE (previous Elo) | 8.96 (9.35) | 9.60 (9.99) |
| ESPN feed 2025-26, MAE (previous Elo) | 9.18 (10.36) | 9.73 (10.50) |

The women's target of 9.60 is missed by 0.0012. One setting was chosen on the 2025-26 feed, so the feed row is not a clean holdout. There is no live record yet, and women's games rarely have a public line.

## Legacy rows
The old job's rows stay in the ledger, get settled, and are excluded from the record. See `docs/evidence/legacy-quarantine.md`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

### Merge and live start (each step needs Paapa's approval)

`LIVE_LEDGER_ENABLED` is already `true`, so merging starts the schedules. The first run that changes the ledger also deploys Pages.

```sh
git push origin claude/v5-cbb
gh pr create --repo paapa-kusi/cbb-pregame-forecast --base main --head claude/v5-cbb   # title and body above
gh pr checks --repo paapa-kusi/cbb-pregame-forecast claude/v5-cbb   # five required checks
gh pr merge --repo paapa-kusi/cbb-pregame-forecast claude/v5-cbb --merge
```

First manual lock run, right after the merge:

```sh
gh workflow run live.yml --repo paapa-kusi/cbb-pregame-forecast --ref main -f job=lock
gh run list --repo paapa-kusi/cbb-pregame-forecast --workflow live.yml --limit 3
```

It takes several minutes the first time (it fetches six seasons of finals). Expect a green run, two commits on `live-ledger-data`, a Pages deployment, and games on the homepage if any tip within 18 hours. Then settle the finished legacy rows:

```sh
gh workflow run live.yml --repo paapa-kusi/cbb-pregame-forecast --ref main -f job=settle
```

Do not dispatch `pages.yml` once the live job is running: it republishes the committed empty snapshot of `live-data.js` and hides the record until the next ledger change. Pages is deployed by `live.yml`.

To stop the live job: `gh variable set LIVE_LEDGER_ENABLED --repo paapa-kusi/cbb-pregame-forecast --body false`.


## December 8 · Brand implementation

The desk, legacy workbench and pilot card use the BR-01 visual system. Review the [desktop desk](docs/product/iteration-3/after/scouting-story-1440x900.png), [phone desk](docs/product/iteration-3/after/scouting-story-390x844.png), [desktop comparator](docs/product/iteration-3/after/ledger-1440x900.png) and [measurement report and commands](docs/product/iteration-3/README.md). The viewport regression failed against the prior design at both widths, and passed against the package. A provisional desktop comparator clipped its error notes. The final single-line desktop title restores all three cells to the first viewport.

Local verification passed 32 packaged Playwright checks, 208 Python tests, 10 Node tests, fixture validation and snapshot regeneration checks. The offline Chrome smoke covered 18 page/state/viewport combinations, with zero axe violations, horizontal overflow, external requests, failed requests or JavaScript errors. Desk screenshots match the retained original, first-desk and iteration-2 references at zero pixel tolerance. Manual color calculations and geometry are recorded in [inspection.json](docs/product/iteration-3/after/inspection.json).

The critic follow-up corrected workbench navigation color, Evidence current-section and Back behavior, and the requested typography and rule details. The coordinator can review the local commit against the [critic receipt, captures and measured after results](docs/product/iteration-3/README.md#critic-follow-up).

Verified December 7, 2026. [Main CI](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/workflows/ci.yml) covers the tracked inputs. [GitHub Pages](https://paapa-kusi.github.io/cbb-pregame-forecast/) serves the archived and fixture showcase. See the [Pages deployment history](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/workflows/pages.yml). The scoreboard is a dated snapshot. Updates require reviewed final evidence.

| Path | Current contract |
| --- | --- |
| [Showcase](showcase/) and [briefing](briefing.py) | Static offline pages, cutoff replay and dated source evidence. Run `python3 -B app.py compare` from a fresh clone to verify the bundled fixture. |
| [Forecast CLI](app.py) and [paired ledger](prospective_receipt.py) | Local pre-tip lock, readback, official settlement and correction handling. The future cohort approval and official artifact registry are empty. Verified readback on December 7 showed 89 locks, one scored pair, and 88 pending. |
| [Retrospective CLI](ncaa_backtest.py) and [protocol](docs/engineering/season-backtest-plan.md) | Reads the official local Kaggle archive. The shared CLI produced [2022–2025 results](docs/season-results.md) for 22,463 men’s and 21,560 women’s games. |

## Open work

1. Keep the approved competition ZIP local and gitignored. The men’s all-system and secondary ranks were withheld by the frozen protocol. Neither league has a verified closing-line match.
2. Verify a permitted forecast-day schedule, pre-tip evidence, and an official final source. Connect the approved inputs to a public scoreboard with source timestamps, coverage, and uncertainty. Keep market fields unavailable when their source is missing. [Source audit](docs/market-data.md)
3. Reduce complexity and remove duplicate code with exact output parity. Preserve the locked evidence, the fixture label, and the archive and prospective separation. [Baseline and gates](docs/engineering/production-acceptance.md)

[Design](DESIGN.md) · [Competitive comparison](docs/competitive.md) · [Measured findings](FINDINGS.md) · [Archived engineering evidence](docs/archive/PERFORMANCE_AND_EVIDENCE.md)

## Scouting Desk implementation handoff

`redesign/scouting-desk` implements the offline desk at `e3bdccfa556eae13b0ccfc7d19be8dea278da8f4`. The original page switched games between the McNeese–Clemson brief and the Vermont–Florida checkpoint. The first desk kept the matchup selected, but the fresh visitor paused over the baseline's identity, stacked figures, audit timestamps and repeated unavailable tabs. The current desk keeps Brief → Locked forecast → Baseline on Vermont at Florida. It names the frozen incumbent as the game comparator, identifies the fitted home edge used in the season reports, and groups both game forecasts with the official 87–47 final. For McNeese–Clemson, Locked forecast and Baseline share a panel that explains its archive-only status. [User job](docs/product/user-job.md) · [Receipt map](docs/product/receipts.md)

Locked forecast shows rounded margins (+16.3 rolling and +14.1 incumbent) alongside exact values (+16.344716 and +14.074464). Baseline shows the rounded comparison with an exact-margin and lock-time disclosure. “Data as of” dates the archived scoreboard update. The brief dates the source capture and lock, and Evidence opens the season results and detailed reports. Desktop shows the shared 1,418 prior finals in the brief. At 390 px the archive occupies most of the first screen, with row selection scrolling to the detail and focusing its heading. [Desktop and mobile captures](docs/product/verification/README.md)

### Local verification

- The original independent and fresh visitor reviews completed on the first desk. The independent review found the filtered Back issue, untracked baseline inputs and workstation paths in the trace. The builder reproduced Back with `npm run test:desk -- --grep 'filtered row'`. Both viewports failed before repair. The packaged run passed after Back restored the visible Vermont brief and heading focus and Forward restored the filtered McNeese selection. [Review receipts](docs/product/receipts.md#t3-execution-receipts)
- The builder ran `python3 -B app.py compare`, `python3 -B .github/ci/check_fixture.py`, `python3 -B -m unittest discover -s tests` and `node --test showcase/*.mjs && bash .github/ci/check_snapshots.sh`. The synthetic fixture matched 4/4 point-in-time and 2/4 date-only labels. All 208 Python and 10 Node tests passed, and the snapshot builders matched. [Recorded commands and outcomes](docs/product/verification/README.md#measured-local-checks)
- `python3 -B .github/ci/stage_pages.py` staged 15 assets. `DESK_ROOT=build/ci-pages npm run test:desk -- --update-snapshots=none` passed all 16 Playwright tests at 1440×900 and 390×844. Both tracked baseline PNGs and both candidate PNGs matched at zero pixel tolerance. The Chrome smoke check recorded zero errors, asset failures, external requests, horizontal overflow and axe violations across 18 combinations. [Baseline hashes](docs/product/baseline/README.md) · [Smoke command and after captures](docs/product/verification/README.md)
- The replacement trace came from a neutral temporary directory. The builder inspected 13 ZIP members for local paths and credential markers, and confirmed that all six recorded requests loaded packaged files without cookies or authorization headers. [Trace capture command](docs/product/verification/README.md#portable-trace) · [Replacement trace](docs/product/verification/vermont-forecast.trace.zip)
- Independent recheck completed in a clean clone pinned to `e3bdccf` using Claude (`claudeAgent`) / `claude-sonnet-5-5`, task suffix `c5ac968b-ef63-4a63-a467-9ae781f60be7`. The reviewer staged 15 assets, passed all 16 packaged Playwright tests at both widths with snapshot updates disabled, passed 10 Node tests and got exit 0 from the snapshot check. The 18 offline smoke cases had zero errors, horizontal overflow or axe violations. All 13 trace ZIP members passed the scan for local account names, home paths and auth markers. Back restored the visible Vermont brief and heading focus, Forward restored McNeese, and one-click Evidence preserved the comparison. The coordinator separately verified all 208 Python tests and reviewed the documentation-only `e675afc` with a clean diff check. [Full task receipt](docs/product/receipts.md#t3-execution-receipts) · [Verification commands and artifacts](docs/product/verification/README.md)

The iteration 1 review recorded four nonblocking browser concerns. Filtering on desktop leaves the detail blank until a row is selected. Evidence scrolls to the reports without moving focus to the heading. Back from Evidence clears the filter text. At 390 px the full brief requires selecting the row or scrolling.

The Dec. 7, 2026 20:40:44 UTC archive records one settled paired game and no women’s game receipts. The next product scope is an approved dated data feed covering schedule, pre-tip capture and eligible official finals.

## Iteration 2 local handoff · December 8, 2026

The desk integrates the brand assets from e077d2b and the motion layer from 060687d. The 390 × 844 opening viewport shows search, all three matchups, the selected detail heading and its three tabs. The official final and frozen forecasts use distinct treatments; McNeese's fallback links its final and explains the pregame guides' date-only provenance.

At pre-review revision `40e1e71`, all 24 packaged Playwright checks passed at 1440 × 900 and 390 × 844 with screenshot updates disabled. The source smoke passed all 18 offline cases with zero axe violations, overflow, external requests, failed assets or JavaScript errors. All 208 Python and 10 Node tests passed, and fixture and snapshot checks passed. The package contains 25 files. Initial raw weight increased 38,092 bytes. Seven-context local LCP medians changed from 308 to 232 ms on desktop and 332 to 228 ms on mobile.

[Measurements, commands, screenshots and scope](docs/product/iteration-2/README.md). Two independent reviewers subsequently exercised that revision at both widths.

The post-review candidate passed 26 packaged Chrome tests in 42 seconds at 1440 × 900 and 390 × 844 with snapshot updates disabled. All 18 source smoke cases, 208 Python tests, 10 Node tests, generated snapshots and fixture checks passed. Initial load was 80,896 raw bytes at both sizes against the pinned 41,483-byte baseline. Seven-sample local LCP medians were 180 ms desktop and 172 ms mobile against 308 and 332 ms respectively, with uncontrolled machine contention. The coordinator can now review the local follow-up diff and its three updated after images. [Review findings and exact reproduction commands](docs/product/iteration-2/README.md)

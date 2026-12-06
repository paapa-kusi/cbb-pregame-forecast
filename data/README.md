# Official-source capture

`field-notes.json` is a manually curated capture of game facts, not a copied webpage, full box-score export, or live feed. The team schedules, provider links, and score summaries are used as evidence; no logos, commentary, proprietary ratings, or player data are included. Do not infer permission for bulk scraping, redistribution of source databases, or public deployment.

## Refresh without rewriting history

1. Copy this JSON to a new local file. Record a fresh UTC `observed_at` only after checking every covered source. Preserve the prior capture and cite any new source in `sources`. Adding a new publisher also requires reviewing its provenance and permitted use before extending the official-host allowlist.
2. For each completed game, transcribe the game date, opponent, venue class, and final score. Do not move a scheduled game into `finals` before a primary source shows a final. The import conservatively allows only final dates earlier than the capture's UTC date. Exclude exhibitions; note if the resulting sample includes non-Division-I opponents.
3. For future games, use the Eastern calendar date in `game_date_et` and exact UTC instant in `tipoff` only if an official listing resolves it. Leave `tipoff` null for a named opponent with alternatives or a time TBD. Keep a neutral site's displayed ordering with `"site": "neutral"`; do not interpret it as home advantage. Omit unknown tournament opponents until named. Keep a matchup appearing in both schedules as one event, with both links.
4. Validate the alternate capture and inspect its generated evidence before replacing the default display:

```sh
python3 -B app.py field --capture /path/to/new-field-notes.json
python3 -B app.py backtest --capture /path/to/new-field-notes.json
python3 -B showcase/build_field.py --capture /path/to/new-field-notes.json
python3 -B showcase/build_field.py --capture /path/to/new-field-notes.json --check
```

The last two commands change and verify only the generated Field Notes browser artifact. Use `python3 -B showcase/build_field.py` to regenerate the original capture. Browser labels the capture stale after 72 hours; a fixed publication capture is not retrospectively upgraded into an archive of what was known each day.

## Data limits

The original capture includes two tracked teams, 19 regular-season final scores, and 44 unique scheduled fixtures with named opponents (one with no fixed time). Le Moyne's games against Elmira and Mansfield are included in the captured regular-season results; the benchmark is not opponent- or division-adjusted. There is no nationwide data coverage. The separate March 2025 case uses date-stamped pregame publications to verify two team records before tipoff and an official final box score as the outcome. It does not claim hour-level evidence publication or a full archive of source revisions.

## Private CBBD pilot

Use the [public Games exporter](https://collegebasketballdata.com/exporter/games) with **Season = 2025**, leaving other filters blank, then **Query → Export**. The browser actually returned and downloaded 3,000 rows without an account or key. Save in the ignored, private `private-data/` directory; never distribute the raw CSV or a normalized equivalent. The [CBBD terms](https://collegebasketballdata.com/terms) allow private analysis and separately derived results; they do not allow a substitute bulk feed. The checked-in `historical-pilot-summary.json` contains only dataset manifest/fingerprint, exclusions, and aggregates. If the provider corrects its data, the observed file hash and metrics can legitimately change. Split large date selections into narrower queries rather than mistaking the cap for coverage. Pass `--csv` more than once to combine slices; identical game IDs are deduplicated and conflicting duplicates are rejected.

```sh
python3 -B app.py historical --csv private-data/cbbd-season-2025-capped.csv --test-from 2024-12-15
```

The capped CSV is ordered by start time, from Nov. 4, 2024 to Jan. 8, 2025 UTC (January 8 is potentially partial). Of 3,000 rows, 4 were not final and 521 lacked at least one conference label; 2,475 were retained. The dated holdout starts Dec. 15 UTC, scoring the same 795 games for all models. The form prediction averages each team's last five signed margins, subtracts away from home, halves the difference, and adds the prior non-neutral home margin mean for hosted games. Teams without five prior games are ineligible; all 795 candidate holdouts in this capture qualified. Games from the same UTC day update state only after that day's predictions. No hyperparameter search, calibration, validation on a held-out season, or proof of original publication timestamp is claimed.

Five purposive score checks against independently published primary results all agreed. This is a spot check, not exhaustive coverage or a random error-rate estimate.

| Matchup | Official verification |
| --- | --- |
| Nov. 8: Kansas 92, North Carolina 89 | [Kansas box score](https://kuathletics.com/sports/mens-basketball/stats/2024-25/-9-north-carolina/boxscore/19730) |
| Nov. 12 local: Kentucky 77, Duke 72 | [Kentucky recap](https://ukathletics.com/news/2024/11/12/kentucky-comes-up-clutch-late-beats-duke/) |
| Nov. 25 local: Auburn 83, Iowa State 81 | [Auburn recap](https://auburntigers.com/news/2024/11/25/maui-madness-broomes-tip-in-gives-no-4-auburn-comeback-win-over-no-5-iowa-state) |
| Nov. 26: Memphis 71, Michigan State 63 | [Memphis box score](https://gotigersgo.com/sports/mens-basketball/stats/2024/michigan-st-/boxscore/19160) |
| Jan. 4: Kentucky 106, Florida 100 | [Kentucky recap](https://ukathletics.com/news/2025/01/04/no-10-cats-outlast-no-6-gators-on-saturday/) |

## Prospective retrieval ledger

Use only authorized, public sources. Record one normalized JSON object per line in a private local file. Key a rescheduled game under the **same** stable game ID. Example payload shape using a **synthetic** ID and source; use the real evidence URL, game ID and states in actual capture:

```json
{"game":"example-2026-12","source":"official-one","url":"https://sports.example.org/schedule","tipoff":"2026-12-06T18:00:00Z","status":"scheduled"}
```

Allowed status values: `scheduled`, `postponed`, `cancelled`, `final`. Unknown tipoff is JSON null. Final-only `home_points` and `away_points` are integers. Use `--observed-at` only for the **actual** UTC retrieval time, never the source's stated publication date, game date, or a guessed archive timestamp. Omit it for immediately normalized and imported live observations. Capture different retrievals separately, even when the payload repeats. The app accepts public HTTPS links but cannot validate the truth of caller-supplied times or URLs. Replays are read-only, fail closed when new evidence conflicts, stale after 72h, and distinguish TBD or tipoff-passed-without-final.

```sh
python3 -B app.py capture --db private-data/observations.sqlite --jsonl private-data/capture.jsonl
python3 -B app.py observed --db private-data/observations.sqlite --game example-2026-12 --before 2026-12-04T00:00:00Z
```

No service, source polling scheduler, provider account, or end-user deployment is required or configured. A 14-day prospective pilot and cross-season model validation are follow-up work.

## Paired prospective forecast pilot

Issue one candidate and one baseline together **before** the freshest agreed scheduled tipoff, using the same stable game ID as the observation. Freeze the model version and its input recipe before a pilot. The CLI uses the real UTC clock for both issuance and settlement and intentionally offers no clock override. For example, with a recent pre-tip observation for `example-2026-12`:

```sh
python3 -B app.py issue --db private-data/observations.sqlite --game example-2026-12 \
  --model-id margin-v1 --candidate 4 --home-edge 2
# After the game: capture a dated official final with the same game ID and scheduled tip,
# then inspect/settle and report:
python3 -B app.py settle --db private-data/observations.sqlite --game example-2026-12
python3 -B app.py paired --db private-data/observations.sqlite
```

All predictions and outcomes use signed home-minus-away margin. Values are supplied by the caller; the ledger validates timing and pairing, not how those values were calculated. Both predictions share exactly the same scored games. Every issuance stores model ID, both predictions, the cutoff and captured scheduled tip, and the schedule-receipt IDs. There is no overwriting or issuing twice for the same game. The system abstains if evidence is missing/stale/conflicting, tip is TBD or passed, a previously reported tip already elapsed, or that game already has final evidence before issuance. This intentionally sacrifices coverage for auditability. Following valid issuance, a reported postponement, cancellation or changed tip permanently voids the pair, even if a later source returns to the same tip. A final observed too early voids it, conflicting final margins stay unresolved, and a later contradictory receipt quarantines a previously adjudicated pair from MAE while preserving the original settlement for audit.

This is a local write-once operational ledger, not proof against an operator with SQLite file access, a mis-set system clock, backdated capture claims, or mislabeled teams. No reliable source or archived feature recipe is implied by a submitted number. For the next real evaluation: pre-register a fixed game cohort and one model version; use independently verifiable scheduled and final observations; target at least 50 eligible pairs over 14 days; report every excluded, voided, unresolved and amended outcome alongside MAE. The fixture-based workflow test is not scored real-world validation, and no continuous collection has started.

## Local capture directories

The approved prospective capture loader looks in the checkout's ignored `private-data/` directory by default. Point it at an existing local directory with `--capture-dir` or `CBB_CAPTURE_DIR`. The same approved filename, original observation time, and SHA-256 still apply. These options do not register new inputs or move the forecast ledger.

The historical audit helpers use `CBB_PRIVATE_DATA` or the checkout's ignored `private-data/` directory. For a one-off invocation of `results_pass_audit.py`, pass the lane followed by `--data-dir DIR`. The bundled showcase and test suite use no private inputs.

### Future paired cohort

Use the same forecast CLI with `--cohort future`. The future approval is empty by
default. Before the window opens, record the reviewed authority, the cohort ID and UTC
bounds, and the approved local schedule and official artifact pins. Each pin binds
the local file bytes and their actual observation time. The first schedule artifact
defines the slate. Later approved artifacts can update eligible inputs. Keep the
future and legacy files in their dedicated checkout locations.

```sh
python3 -B app.py forecast dry-run --cohort future
python3 -B app.py forecast declare --cohort future
python3 -B app.py forecast lock --cohort future
python3 -B app.py forecast settle --cohort future --approved-official 1
python3 -B app.py forecast readback --cohort future
```

For official results, confirm the registered issuer, stable game identity, home and
away orientation, and post-tip observation. The NCAA men's scoreboard is public.
The scoreboard operator's terms restrict reuse of content, including statistics
and scores. Permission for bulk ingestion is unverified. The NCAA statistics
policy describes how member institutions issue corrections. Keep later evidence
as a separate artifact and repeat settlement with its approved index. [Scoreboard
terms §4](https://www.ncaa.com/tos) · [NCAA statistics policy](https://fs.ncaa.org/Docs/stats/ForSIDs/Policies.pdf#page=16)

# Archive desk brand implementation

Measured December 8, 2026. The existing BR-01 guide supplied the ink, panel, accent, focus and wood tokens, locally bundled Big Shoulders Display, two-line lockup and architectural court drawing. Sheet SD-01 opens on the archived Vermont–Florida brief. EV-01 identifies the season backtest. The field notes, synthetic replay, archive case and manual pilot use the same visual language.

The Vermont sheet carries the recorded December 6, 2026 lock at 07:57:50 UTC. Selecting McNeese switches to its dated archive-only state. Le Moyne shows the schedule as captured on December 3. The archive’s as-of time and all source links, game receipts and season data remain in place.

## Viewports and contrast

| Measured in Chrome at DPR 1 | Result |
| --- | --- |
| Search and league controls at 390 × 844 | Both start at y=243.86 and are 48 CSS px high |
| Selected matchup at 390 × 844 | Starts at y=359.42 and ends at y=449.22 |
| Three-cell comparator at 1440 × 900 | Starts at y=679.09 and ends at y=861.09 |

| Text or focus token | On ink #0E1520 | On panel #172231 |
| --- | ---: | ---: |
| Cream #F4EDE1 | 15.74:1 | 13.78:1 |
| Orange #FF5B1F | 5.90:1 | 5.17:1 |
| Muted #93A0B2 | 6.90:1 | 6.04:1 |
| Copper #C8874A | 6.12:1 | 5.36:1 |

Ratios use resolved sRGB colors, linearized channel luminance, and the WCAG contrast formula. Geometry and contrast inputs are in [inspection.json](after/inspection.json).

[Phone desk](after/scouting-story-390x844.png) · [Desktop desk](after/scouting-story-1440x900.png) · [Desktop comparator](after/ledger-1440x900.png) · [Evidence](after/evidence-1440x900.png) · [Field notes](after/field-notes-1440x900.png) · [Pilot](after/outcome-1440x900.png). Each view also has a phone capture in the same directory.

## Page weight and largest contentful paint

The critic follow-up reran the packaged after measurements on the same Mac with local Chrome 158.0.8127.108. The comparison uses the original seven before samples at each width. The harness reads the before files from Git object 15fb1f93e1a8064dcaee6bc1f4d10e8ba573cf33 and the after files from the staged package. Playwright fulfills requests from memory, blocks service workers, and disables the HTTP cache through routing. Each viewport has seven fresh contexts with reduced motion, DPR 1 and no CPU or network throttling. Each sample is the last buffered LCP value 700 ms after fonts are ready. The median is the fourth sorted observation. Machine load is uncontrolled.

| Revision | Bytes / 12 resources | Desktop LCP samples in ms | Median | Phone LCP samples in ms | Median |
| --- | ---: | --- | ---: | --- | ---: |
| 15fb1f9 | 80,896 | 200, 184, 184, 180, 180, 184, 152 | 184 | 184, 176, 156, 180, 180, 180, 176 | 180 |
| Packaged redesign | 80,015 | 224, 192, 160, 204, 192, 192, 232 | 192 | 188, 188, 180, 180, 180, 180, 156 | 180 |

The initial page requests 881 fewer raw bytes at either width. Weight sums unique uncompressed response bodies and excludes headers. These are local observations. The samples overlap at both widths. [Before resource inventory](before/measurements.json) · [After resource inventory](after/measurements.json)

## Critic follow-up

Claude Sonnet 5.5 critic task `96688681-19e6-4ac1-84d2-84b53b840d40` reviewed `429a86c86146194b06afb476f583c0b3456be440` at 1440 × 900 and 390 × 844. The critic inspected the desk, Evidence, workbench, pilot and BR-01 and reported zero document overflow or errors. It identified orange inactive workbench links as the blocker.

The workbench now uses cream navigation labels and an inset orange underline on the current page, following the selection rule in [BR-01](../../../showcase/brand/index.html). Its eyebrows and replay kicker use Big Shoulders Display. The pilot inherits tabular numerals. The narrow Evidence header uses a one-pixel hardwood rule. Evidence and Desk now use the current fragment to set the masthead’s `aria-current="location"` and underline, including on direct entry and Back.

Both added phone regression tests failed on the original source assets and passed on the patched package. They check resolved colors and shadows, the current section, deep entry, Back and destination heading focus. The five changed after images cover both workbench and pilot widths and phone Evidence.

The stager packaged 25 assets. All 32 packaged Playwright tests passed in 42.8 seconds with snapshot updates disabled. The 18 offline Chrome smoke cases recorded zero JavaScript errors, failed or external requests, document overflow or axe violations. All 208 Python and 10 Node tests passed. The synthetic comparison returned 4/4 point-in-time and 2/4 date-only. Fixture validation, generated snapshot checks and `git diff --check` passed. The coordinator’s review of this follow-up is pending.

## Reproduction

Run these commands from the repository root with the locked Node dependencies and local Google Chrome. The stager requires a fresh build/ci-pages destination. The archived iteration-2 PNGs and JSON files remain at their original paths. The latest before captures are byte-identical to the two iteration-2 after captures.

```sh
python3 -B .github/ci/stage_pages.py
node docs/product/iteration-3/measure.cjs before
DESK_ROOT=build/ci-pages node docs/product/iteration-3/measure.cjs after
node docs/product/iteration-3/inspect.cjs
DESK_ROOT=build/ci-pages npm run test:desk -- --update-snapshots=none --output=build/iteration3-final
CI_CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' node .github/ci/browser.mjs
python3 -B app.py compare
python3 -B .github/ci/check_fixture.py
python3 -B -m unittest discover -s tests
node --test showcase/*.mjs
bash .github/ci/check_snapshots.sh
git diff --check
```

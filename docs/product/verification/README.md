# Scouting desk verification

The packaged desk keeps Vermont at Florida selected from brief through lock and baseline. Its two frozen Florida margins and the official 87–47 final appear together in the baseline view. The archive timestamp dates the scoreboard update. The selected brief separately dates the source capture and pregame lock. [Receipt map](../receipts.md)

[Desktop before](../baseline/scouting-story-1440x900.png) · [Desktop after](scouting-story-1440x900.png) · [Phone before](../baseline/scouting-story-390x844.png) · [Phone after](scouting-story-390x844.png) · [Packaged Vermont trace](vermont-forecast.trace.zip)

## Walkthrough and critique

On the original page the archived McNeese brief led to another game's checkpoint. On the first desk implementation, searching McNeese, opening it and going Back hid Vermont's restored brief and lost focus. A regression test failed at both widths on the hidden brief before the repair. Back now restores the visible Vermont brief and focuses its heading. Forward restores the filtered McNeese selection. Pointer and keyboard users can follow either game's tabs.

The selected archive row shows scheduled tip and site. The desktop brief also shows the 1,418 prior finals shared by both forecasts. At 390 px the archive still takes most of the first screen. Reading the full brief requires selecting the row or scrolling. Exact values are available alongside the rounded forecast or in the baseline disclosure. One game supplies one paired comparison.

Evidence opens the detailed reports in one click. The league summary remains accessible below the desk. Season intervals still open when the summary data script fails. The Dec 6 checkpoint had zero scored pairs. The Dec 7 archived scoreboard had one. Le Moyne's upcoming designation belongs to its Dec 3 schedule capture. McNeese has an official final and lacks a verified pregame lock. The archive supplies no named second pending game and no women's game receipts.

## Measured local checks

Run from the repository root with the locked local packages, installed Google Chrome, Playwright Test 1.58.2 and axe-core 4.11.1. The red reproduction on the previous implementation used `npm run test:desk -- --grep 'filtered row'` and failed twice. The final run used these commands.

```sh
python3 -B app.py compare
python3 -B .github/ci/check_fixture.py
python3 -B -m unittest discover -s tests
node --test showcase/*.mjs && bash .github/ci/check_snapshots.sh

# Staging requires a fresh destination. Preserve an existing local build.
if test -d build/ci-pages; then
  mv build/ci-pages "build/ci-pages-before-$(date +%s)"
fi
python3 -B .github/ci/stage_pages.py
DESK_ROOT=build/ci-pages npm run test:desk -- --update-snapshots=none
CI_CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' node .github/ci/browser.mjs
git diff --check
```

- The synthetic fixture selected 4/4 point-in-time and 2/4 date-only labels. All 208 Python and 10 Node tests passed. Snapshot builders matched.
- The final package contained 15 assets. All 16 Playwright tests passed across 1440×900 and 390×844. Both original and candidate PNGs matched at zero pixel tolerance. The focused and packaged runs covered keyboard-only success and unavailable paths, visible heading focus, ISO date and team search, league selection, reduced-motion computed scrolling, loading, missing data, recovery and interval access.
- Across 18 combinations of page, state and viewport, the offline browser smoke suite reported zero JavaScript errors, asset failures, external requests, horizontal overflow and axe violations.

For the after PNGs, the viewport test opened the original Git archive first and checked the frozen image, then opened the final package before any interaction. Chrome used device scale 1, reduced motion, disabled screenshot animations and blocked external HTTPS. Only the candidate actual PNGs from the intentional screenshot mismatches were copied into this directory. The final run compared both image pairs with snapshot updates disabled.

## Portable trace

The committed desktop trace records opening the packaged desk, selecting Locked forecast, opening Baseline and expanding the exact margins. The capture used a fresh neutral temporary directory with copied dependencies.

```sh
trace_dir=$(mktemp -d /private/tmp/desk-trace.XXXXXX)
mkdir -p "$trace_dir/build"
cp -R tests node_modules "$trace_dir/"
cp -R build/ci-pages "$trace_dir/build/"
(cd "$trace_dir" && DESK_ROOT=build/ci-pages ./node_modules/.bin/playwright test \
  -c tests/playwright/playwright.config.cjs --project=1440 \
  --grep 'same archived matchup' --trace on)
```

Inspection of all 13 decompressed ZIP members found no local account name, user home path, bearer authorization marker or private-key marker. All six recorded requests loaded files under the neutral packaged directory. Request cookies and authorization headers were absent. The trace contains the bundled public archive and labeled synthetic fixture. Local Chrome and the two viewport sizes define the scope of these checks.

The next review can replay the trace and inspect the mobile path from archive selection to the comparator against the receipt map.

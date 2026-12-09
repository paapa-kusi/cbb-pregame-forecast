# Scouting desk, iteration 2

The before images show the exact desk in Git revision `60ff861cf1513dfb0f9c214b2ccddbf4eb2751c3`. Both PNGs match the prior iteration's verification PNGs byte for byte. The viewport tests also open the original pre-desk revision and compare its separate frozen screenshots.

## Measurement

From the repository root, use the existing locked Playwright installation and local Chrome. Reproduction writes to build/iteration-2 by default.

```sh
node docs/product/iteration-2/measure.cjs before
DESK_ROOT=build/ci-pages node docs/product/iteration-2/measure.cjs after
```

The harness preloads Git blobs or packaged files into memory and fulfills navigation and assets at https://ledger.test/scouting-story.html through Playwright routing. It uses seven fresh contexts per viewport, DPR 1, reduced motion, blocked service workers, disabled browser cache from routing, and no CPU or network throttling. It records the last buffered LCP entry 700 ms after fonts are ready. Raw weight sums the uncompressed body bytes of unique requested assets on the initial desk load, including HTML, CSS, JavaScript, graphics and any requested fonts. It excludes HTTP headers, linked pages, unrequested files and compression. Medians are in whole milliseconds. The follow-up reused the pinned before samples. Machine load was uncontrolled and other local verification overlapped the after run. These are local browser observations.

| Initial desk load | Iteration 1 | Iteration 2 | Change |
| --- | ---: | ---: | ---: |
| Raw requested bytes, either width | 41,483 | 80,896 | +39,413 |
| Median LCP, 1440 × 900 | 308 ms | 180 ms | −128 ms |
| Median LCP, 390 × 844 | 332 ms | 172 ms | −160 ms |

Chrome 158.0.8127.108 requested six resources before and twelve after. The local display font accounted for 18,876 of the added bytes. Sample spread and environment contention limit timing comparisons. One early draft run ended without an LCP entry; the final table uses the full seven-sample measurements from the packaged build. [Before samples and resource bytes](before/measurements.json) · [Packaged samples and resource bytes](after/measurements.json)

## Acceptance

The focused mobile header test failed on iteration 1 because the archive date was outside the header. The new layout keeps search visible in the opening viewport, preserves the archived UTC date and three source-backed matchups, and uses the locally bundled court drawing. The archive keeps the selected game through brief, frozen forecasts and baseline. The manual pilot, archived checkpoint, season summaries and synthetic fixture retain their original denominators.

The pinned UI UX Pro Max README, skill and quick reference informed control height, contrast, focus and motion preferences. The hero uses court drafting lines, large editorial type and a full-width search area. The public reference and matchup evidence map is in [receipts](../receipts.md).

## Motion handoff

The original motion specialist reported reading skills/animate/SKILL.md, skills/animate/RECIPES.md and skills/review-animations/STANDARDS.md at emilkowalski/skills revision fba220cc17cf5699e925e6b7eac006c36eed0d00. The specialist downloaded the animation-performance and emil-design-eng skill texts without reading them. Commit 060687d added the CSS and deferred JavaScript gate. The specialist reported passing enabled and reduced-motion checks at both sizes. The integrated detail-panel entrance uses a small translation at full opacity and staggers only decorative comparison rules. Forecast values render immediately without counting animations.

The baseline critic opened pinned 60ff861 at both widths and checked the three design references. The coordinator reported the Antigravity request as gemini-4-neon, task suffix d530bf32-8ddc-4aa4-9a70-25e5519ad68e. The critic read the Impeccable skill, operate.md and critique.md at 966f84e52e6f3b1f4d01abe412677b03d15cbaa9, and the Taste skill, layout-v4.md and copy-voice.md at 952435f63acece7d2fcb4b4d3c1786c1c43603e0. The revised phone layout compresses the archive header and rows. The official final has its own dark comparison cell.

## Reproduction commands

```sh
python3 -B app.py compare
python3 -B .github/ci/check_fixture.py
python3 -B -m unittest discover -s tests
node --test showcase/*.mjs
bash .github/ci/check_snapshots.sh
python3 -B .github/ci/stage_pages.py
DESK_ROOT=build/ci-pages npm run test:desk -- --update-snapshots=none --output=build/post-review-final
CI_CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' node .github/ci/browser.mjs
git diff --check
```

The Pages stager expects a fresh destination. The integration run preserved the preexisting build/ci-pages directory locally before packaging. The brand page snapshots were created with the focused brand test and then checked with updates disabled. The source page smoke covers three root pages and their relevant states at widths 390, 768 and 1440. Playwright checks the nested brand page separately.

[Desktop before](before/scouting-story-1440x900.png) · [Desktop after](after/scouting-story-1440x900.png) · [Mobile before](before/scouting-story-390x844.png) · [Mobile after](after/scouting-story-390x844.png) · [Desktop brand page](after/brand-1440x900.png) · [Mobile brand page](after/brand-390x844.png)


The pre-review package at `40e1e71` passed all 24 Playwright checks in 41 seconds with snapshot updates disabled. Both sizes matched the frozen original, first desk and current desk screenshots at zero pixel tolerance. Both brand screenshots matched after the completed designer assets replaced the draft. The additional axe scans reported zero violations on the brand, archive-only and Evidence views. All 18 offline smoke cases passed with zero asset failures, external requests, JS errors, horizontal overflow or axe violations. The Python suite passed 208 tests and the Node suite passed 10. The snapshot builders matched. The labeled synthetic fixture gave 4/4 point-in-time and 2/4 date-only matches.

## December 8 post-review checks

The coordinator reported two independent reviews of `40e1e71`. The first Claude attempt ended in gateway silence. The initial Antigravity run was stopped before restart. Neither supplied a completed review.

- Claude Opus 5.5 (task suffix `5c867f3d-b508-4a37-8b2c-d01b9accac8d`) completed a fresh browser-only review at both widths. The reviewer followed search, tabs, the comparator and archive-only path, found the broadcast layout effective on mobile, and reported no serious blockers. The follow-up separates the December 6 pre-settlement and December 7 post-settlement counts, dates the Le Moyne schedule capture, gives an ISO date example format in search, and moves focus to headings for skip and Evidence navigation.
- Antigravity (requested model `gemini-4-neon`, task suffix `438ffd3d-e6f6-42a3-91a9-b8381beda8cc`) inspected six PNGs and the measurement JSONs. The reviewer exercised the core states offline at both widths and saw zero errors or document overflow. Their internal nav clipping and desktop fold findings reproduced. The mobile brand nav now wraps when needed and lighter court strokes sit higher in the hero. At 1440 × 900, the brief receipt ended at 843 px and the three aligned comparator notes ended at 876 px in the packaged local-origin render.
- The desktop detail can still be blank after filtering until a matching row is selected. The women’s empty state refers to the masthead Evidence link. Table alignment and control styling in Evidence remain possible refinements.

The new keyboard test first failed at both widths with `npm run test:desk -- --grep 'skip and evidence' --update-snapshots=none`. Chrome also reset heading focus on a direct Evidence reload, prompting a post-load focus check. The browser suite now covers the first tab stop, skip destination, next tab, Evidence sublinks, repeated activation, reload and Back on an intercepted local origin. Geometry assertions cover mobile brand nav overflow, desktop receipt and comparison visibility, and alignment of all three numbers. Only the two desk after PNGs and the mobile brand after PNG changed.

The measurement command wrote the new samples to `build/iteration-2/after/measurements.json`. The reproduced package and logs are local build artifacts. The checked-in after JSON and images above are the portable evidence.

Final verification staged 25 files and passed 26 packaged Chrome checks in 42 seconds with snapshot updates disabled across 1440 × 900 and 390 × 844. All 18 source smoke cases returned zero JavaScript errors, failed requests, external requests, horizontal overflow and axe violations. The 208 Python tests, 10 Node tests, generated snapshots and fixture checks passed. The synthetic source-selection result remained 4/4 point-in-time and 2/4 date-only.

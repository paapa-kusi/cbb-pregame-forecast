# Scouting desk, iteration 2

The before images show the exact desk in Git revision `60ff861cf1513dfb0f9c214b2ccddbf4eb2751c3`. Both PNGs match the prior iteration's verification PNGs byte for byte. The viewport tests also open the original pre-desk revision and compare its separate frozen screenshots.

## Measurement

From the repository root, use the existing locked Playwright installation and local Chrome. Reproduction writes to build/iteration-2 by default.

```sh
node docs/product/iteration-2/measure.cjs before
DESK_ROOT=build/ci-pages node docs/product/iteration-2/measure.cjs after
```

The harness preloads Git blobs or packaged files into memory and fulfills navigation and assets at https://ledger.test/scouting-story.html through Playwright routing. It uses seven fresh contexts per viewport, DPR 1, reduced motion, blocked service workers, disabled browser cache from routing, and no CPU or network throttling. It records the last buffered LCP entry 700 ms after fonts are ready. Raw weight sums the uncompressed body bytes of unique requested assets on the initial desk load, including HTML, CSS, JavaScript, graphics and any requested fonts. It excludes HTTP headers, linked pages, unrequested files and compression. Medians are in whole milliseconds. Machine load was uncontrolled. These are local browser observations.

| Initial desk load | Iteration 1 | Iteration 2 | Change |
| --- | ---: | ---: | ---: |
| Raw requested bytes, either width | 41,483 | 79,575 | +38,092 |
| Median LCP, 1440 × 900 | 308 ms | 232 ms | −76 ms |
| Median LCP, 390 × 844 | 332 ms | 228 ms | −104 ms |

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
DESK_ROOT=build/ci-pages npm run test:desk -- --update-snapshots=none
CI_CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' node .github/ci/browser.mjs
git diff --check
```

The Pages stager expects a fresh destination. The integration run preserved the preexisting build/ci-pages directory locally before packaging. The brand page snapshots were created with the focused brand test and then checked with updates disabled. The source page smoke covers three root pages and their relevant states at widths 390, 768 and 1440. Playwright checks the nested brand page separately.

[Desktop before](before/scouting-story-1440x900.png) · [Desktop after](after/scouting-story-1440x900.png) · [Mobile before](before/scouting-story-390x844.png) · [Mobile after](after/scouting-story-390x844.png) · [Desktop brand page](after/brand-1440x900.png) · [Mobile brand page](after/brand-390x844.png)


The final package passed all 24 Playwright checks in 41 seconds with snapshot updates disabled. Both sizes matched the frozen original, first desk and current desk screenshots at zero pixel tolerance. Both brand screenshots matched after the completed designer assets replaced the draft. The additional axe scans reported zero violations on the brand, archive-only and Evidence views. All 18 offline smoke cases passed with zero asset failures, external requests, JS errors, horizontal overflow or axe violations. The Python suite passed 208 tests and the Node suite passed 10. The snapshot builders matched. The labeled synthetic fixture gave 4/4 point-in-time and 2/4 date-only matches.

# Offline showcase audit

Compared the tracked showcase at 47a3e35 and 8b74dc6 using Playwright 1.58.2, Chrome 158 and axe-core 4.11.1. Used the same browser and screen settings for both. Snapshots use 390×844, 768×1024 and 1440×900 at device scale factor 2.

All three pages were checked at each viewport, with disclosures collapsed and expanded. The two data-driven pages were also checked without generated data. The index was checked with scripts disabled, and the outcome card in its supported dark theme. First keyboard focus was recorded. All 30 before and all 30 after PNGs are in the local ignored [captures directory](captures/). The [before](before.json) and [after](after.json) reports are tracked.

| Finding | Severity | Before | After |
| --- | --- | --- | --- |
| The missing-data comparison had an ARIA name on a generic container | Serious (axe impact) | Flagged at all 3 sizes | Assigned a group role. 0 occurrences across all 27 axe scans. |
| Small scouting-story targets at 390 px | Medium | 7 of 7 measured targets below 44 px in one dimension | 0 of 7. Navigation, source links and the disclosure now use a 44 px minimum height. |
| Outcome-card disclosure at 390 px | Medium | Disclosure and 8 citation links below the 44 px target | Disclosure now meets 44 px. The 8 citations remain inline in prose. |
| Document overflow | None observed | 0 px across all 30 states | 0 px across all 30 states. |
| JavaScript errors | None observed | 0 | 0 |

The 44 px count is a geometry inventory and includes inline citations. It is separate from an axe or WCAG conformance finding. The offline pages have no sustained server-loading state. The script-disabled case is a static fallback check and has no axe result. Extended keyboard navigation and Lighthouse were not verified. The CI helper covers default and missing-data states using the same three viewport sizes.

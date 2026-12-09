# Before redesign

Captured December 7, 2026 from `git archive debdf0b5313658ebd41febf54ff85d9caa8896df showcase`, before this task edited any tracked file. Playwright 1.65.2 drove installed Chrome 158.0.8127.108 via `file:` with external HTTPS blocked, device scale 1, reduced motion and disabled screenshot animations. Capture the candidate from a fresh context with the same settings before any interaction. Both baseline viewports had zero horizontal document overflow and zero uncaught JavaScript errors in the tested sequence.

- [Desktop 1440×900](scouting-story-1440x900.png)
- [Mobile 390×844](scouting-story-390x844.png)

T3 Preview opened the hosted page in a real browser and followed Forecast checkpoint and Season results. Playwright opened the pinned offline page and exercised Matchup → the on-page Before tipoff brief → Forecast checkpoint → Season results at both widths. The archival brief and forecast checkpoint switched from McNeese–Clemson to Vermont–Florida. The hosted checkpoint showed zero scored and the local checkpoint one, with the same lock timestamp. [Friction and interaction targets](../user-job.md) · [Source provenance](../receipts.md)

The original files are frozen. The table records their SHA-256 digests.

| Capture | SHA-256 |
| --- | --- |
| 1440×900 | `32f4d989673ec1147e0c7c0039d08e106656ab564eb866e3451e8c7698a753d6` |
| 390×844 | `4df1d2cb63b4ebbd2b069ca672beb654e379a8613190e2116dc8b83b66e09dcc` |

With local test dependencies and Chrome installed, run `npm run test:desk -- --grep frozen --update-snapshots=none` from the repository root. The frozen check needs `debdf0b` in local Git history. Both viewport checks passed in an isolated export of `36da277` with these two original reference images.

## Reproduce the viewports

Use a local Playwright install via `PLAYWRIGHT_DIR`. The original run used the preexisting npm cache copy and installed Chrome. This recipe writes new captures to a temporary directory for comparison.

```sh
archive_dir=$(mktemp -d)
git archive debdf0b5313658ebd41febf54ff85d9caa8896df showcase | tar -x -C "$archive_dir"
BASELINE_TREE="$archive_dir" node <<'NODE'
const { chromium } = require(process.env.PLAYWRIGHT_DIR);
const { pathToFileURL } = require('node:url');
(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  for (const [width, height] of [[1440, 900], [390, 844]]) {
    const page = await browser.newPage({
      viewport: { width, height }, deviceScaleFactor: 1, reducedMotion: 'reduce'
    });
    await page.route('https://**/*', route => route.abort());
    await page.goto(pathToFileURL(process.env.BASELINE_TREE + '/showcase/scouting-story.html').href);
    await page.screenshot({
      path: process.env.BASELINE_TREE + '/scouting-story-' + width + 'x' + height + '.png',
      animations: 'disabled'
    });
    await page.close();
  }
  await browser.close();
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
NODE
shasum -a 256 "$archive_dir"/scouting-story-*.png
```

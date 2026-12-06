# Overnight task 5 review brief

The launcher checked out `16a769a`. The CI commit contains only additive `.github/` files. The same helpers were verified on an offline `git archive` of product baseline `65eb8a7` under `build/ci-product/`.

Before this change, both baselines had local Python and Node tests and snapshot builders. The PR and manual validation workflow now runs a Python 3.10, 3.12 and 3.13 matrix with line-coverage artifacts, the snapshot builders and the synthetic CLI regression. Flake8 gates syntax and Pyflakes findings repository-wide. Mypy checks the CLI, briefing, Field Notes and the Python CI helpers. The Node job runs the controller tests and audits every checked-in showcase page from local files at 390 and 1280 pixels. It reports axe findings, JavaScript errors, failed page assets, external requests and horizontal overflow, and saves screenshots for visual review.

| Local command or check | Observed result |
| --- | --- |
| `python -B -m unittest discover -s tests` | 12 passed on 3.11, 3.12 and 3.13 in the launcher checkout. 87 passed on 3.12 and 3.13 on the product archive. Python 3.13 emitted pre-existing SQLite resource warnings. |
| `node --test showcase/*.mjs` | 5 passed on the launcher checkout and 9 on the product archive using Node 23.6.1. |
| `python -m flake8 --select=E9,F .` and `python -m mypy --follow-imports=silent --check-untyped-defs app.py briefing.py field.py .github/ci/check_fixture.py .github/ci/stage_pages.py` | Both passed on both baselines. |
| `python -B .github/ci/check_fixture.py` and `bash .github/ci/check_snapshots.sh` | Both passed on both baselines. The product archive used all four builders. The labeled synthetic comparison measured 4/4 point-in-time selections versus 2/4 for the date-only comparison. |
| Change the pre-tip revision to arrive exactly at tipoff in an isolated fixture copy | Fixture gate exited 1 at 3/4 point-in-time selections and snapshot gate exited 1 on the stale replay bundle. |
| `npm --prefix .github/ci ci --offline --ignore-scripts --no-audit --no-fund` and `npm --prefix .github/ci run browser` with `CI_CHROMIUM_EXECUTABLE` pointing to installed Chrome | Lock installed from cache. Browser audit passed 2 viewport runs on the launcher and 6 on the product archive with Chrome 158. Audit JSON and PNGs are under each run's `build/ci-browser/`. |
| `python -B .github/ci/stage_pages.py` | Staged 6 tracked static assets on the launcher and 13 on the product archive using a temporary index for that revision. Output under each run's `build/ci-pages/`. |
| Workflow checks with ruamel.yaml and `bash -n` | Both YAML files parsed. Trigger, permission, job dependency, action reference syntax and embedded shell checks passed. |

Pages requires a manual dispatch on the repository's default branch, explicit selection of the deploy input, successful validation, and the GitHub Pages environment. The package includes tracked showcase assets only. The deployment job holds the Pages and identity-token permissions.

Coverage.py, actionlint, Python 3.10 and Node 22 were unavailable locally. Coverage output, runner action resolution, the configured Chromium installation, and the Pages environment were therefore unverified. Coverage publishes a report without a percentage threshold. Screenshots are review artifacts and the browser gate checks layout metrics without pixel baselines. The browser audit is a CI smoke check. It can call the UX lane's harness once that interface is available. The fixture check uses `app.py compare` and has no dependency on the separate market evaluator.

Next step for the integration reviewer is to rerun the verified commands on the combined tree, then validate the workflow with actionlint and exercise the nondeployment workflow when an Actions run is authorized.

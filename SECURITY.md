# Pregame Ledger security

## Reporting a vulnerability

Use GitHub's private vulnerability reporting when the repository offers it. Until enabled, contact the maintainer through an existing private channel. If you have none, open a GitHub issue asking for a private contact channel and omit the affected details. Send the affected revision, impact, and a minimal reproduction with personal data and credentials removed. For a possible credential exposure, give the file, line, and commit only. The maintainer handles rotation and any history cleanup.

## Audit

Reviewed public `main` at `4981f1b` on December 9, 2026. **FIXED** refers to changes in [PR #34](https://github.com/paapa-kusi/cbb-pregame-forecast/pull/34). Findings and checks cover this repository, its staging pipeline, and the named GitHub settings. The nightly provider workflow was inactive during the audit.

| Item | Verdict | Evidence |
| --- | --- | --- |
| 1. Frontend and build secrets | PASS | Gitleaks 8.30.1 reported zero findings on the tracked export and the 25 staged Pages files, with archive scanning enabled. The tracked export includes `docs/`. Git reports no tracked notebooks or `dist/` files. |
| 2. Local credentials ignored | FIXED | [Rules](.gitignore) now cover `.env`, `.env.*`, `.envrc`, `*.key`, `access_token`, `kaggle.json`, `.kaggle/`, `credentials.json` and `private-data/`. `git check-ignore` confirmed nested and root credential filenames. |
| 3. Full Git history and GitHub protections | PASS | Fetched all 34 GitHub branches and tags. `gitleaks git --log-opts='--all --full-history'` scanned local and remote refs with zero findings. GitHub reports secret scanning and push protection enabled, with zero open alerts. Automated secret scanning does not detect every credential or machine path. |
| 4. Row-level security | N/A | SQLite ledgers are single-operator local files. There is no multi-tenant database service. |
| 5. External input validation | FIXED | The [archive builder](showcase/build_archive.py) validates the pilot source URL before generation. The [witness collector](live_witness.py) validates host, HTTP status, response size and receipt metadata. [College CSV](ncaa_archive.py), [approved capture](prospective_receipt.py), [finals](prospective_finals.py), [nightly feed](live_source.py) and [market](market_eval.py) check input contracts. Local datasets are operator inputs and can consume memory proportional to their size. |
| 6. API authentication | N/A | Pages serves static files. The Actions job is an outbound API client. |
| 7. Account ownership | N/A | There are no user accounts or per-user records. |
| 8. Login and reset rate limits | N/A | There are no login, account creation or password reset routes. |
| 9. AI endpoint rate limits | N/A | No model endpoint, proxy or AI key is part of the product or Actions workflows. |
| 10. AI and cloud spending caps | N/A | This repository has no AI provider or Colab integration. The provider job uses standard public GitHub runners and caps DunkAPI calls at six per scheduled first attempt, or 372 credits in a 31-day month at the documented rate. The owner controls account billing. [Workflow](.github/workflows/live-ledger.yml) · [Adapter](live_source.py) |
| 11. Parameterized SQL | PASS | [Forecast ledger](forecasts.py), [prospective receipts](prospective_receipt.py) and [observations](observations.py) bind values. Interpolated SQL pieces are internal table names selected at literal call sites and static SQL fragments. |
| 12. XSS and DOM sinks | FIXED | The controller scan found no `innerHTML`, `outerHTML`, `insertAdjacentHTML` or `document.write` sinks. Data render via `textContent`, with pilot and archive links checked at [build](showcase/build_archive.py) and [ingest](observations.py). [Field capture ingestion](field.py) also requires valid HTTPS links on approved hosts. [Archive](tests/test_archive_witness_inputs.py) and [field](tests/test_field.py) regressions check rejection before asset generation. |
| 13. CORS | N/A | The static Pages frontend makes no cross-origin API calls. GitHub and DunkAPI requests originate from Python clients outside the browser. |
| 14. HTTPS and HSTS | PASS | GitHub Pages reports `https_enforced=true`. The live root served `Strict-Transport-Security: max-age=31556952`. Staged documents use relative assets and HTTPS external links. The SVG namespace and vendored license text are identifiers and notices, not browser requests. |
| 15. Cookies | N/A | No browser cookie writes were found. The live root returned no `Set-Cookie` header. |
| 16. Passkeys and password hashes | N/A | The product has no authentication or password storage. |
| 17. Session and token expiry | N/A | There are no application sessions. GitHub manages its job token and DunkAPI manages its provider key. |
| 18. CSRF | N/A | The site accepts no state-changing user requests. GitHub Actions runs the repository jobs on configured triggers. |
| 19. File uploads | N/A | There is no upload endpoint. Operators load data locally through the CLI. |
| 20. Storage buckets | N/A | The app provisions no buckets. Pages stages a fixed public asset allowlist and CI artifacts contain intended public outputs. |
| 21. Webhooks | N/A | The repository exposes no webhook receiver. |
| 22. Raw runtime errors | FIXED | [CLI entry point](app.py), [market evaluator](market_eval.py) and [witness collector](live_witness.py) redact runtime failure details. [CLI regression](tests/test_public_cli_errors.py) checks empty stdout and keeps absolute input paths and tracebacks out of error output. |
| 23. Secrets and PII in evidence and logs | FIXED | Removed local directory prefixes from 28 URLs in the [committed browser trace](docs/product/verification/vermont-forecast.trace.zip). Screenshot and non-event bytes match the original. The earlier archive remains in Git at commit `60ff861`, same path. No real credential was detected. New browser reports record blocked CSP directives and count request and script failures without copying request URLs or exception messages. The audit runs offline. |
| 24. Dependency vulnerability audit | PASS | Both lockfiles returned zero known vulnerabilities from `npm audit --package-lock-only --ignore-scripts`. `pip-audit` returned zero for the eight pinned CI requirements. Open Dependabot findings are listed below. |
| 25. Dependency identity and pinning | PASS | All 13 distinct npm and PyPI name/version pairs resolved on their official registries. Both npm lockfiles specify SHA-512 integrities for installed dependencies. Python requirements pin exact versions. All six upstream Action SHA pins resolved. |
| 26. Prompt injection | N/A | The product has no LLM adjudicator or course catalog pipeline. Parsers and statistical models consume data fields without interpreting them as instructions. |
| 27. Agent credential hygiene | PASS | The DunkAPI credential is held in Actions secrets and scoped to the [producer step](.github/workflows/live-ledger.yml). A Gitleaks scan of the swarm database dump cleared after excluding one verified commit SHA false positive. Tracked worktree snapshots and all reachable refs were scanned. The security track used local tools only. |
| 28. MCP, skills and Action audit | PASS | The track used T3 orchestration and GitHub repository tools. The source audit used web and local shell tools. Repository workflows use the [project skills](.omp/skills) at the audited revision. [Superpowers provenance](.omp/skills/superpowers-portfolio/references/upstream.md) names its upstream commit. The swarm reference was read at [swarmory `7da4c79`](https://github.com/vtrivedy/swarmory/tree/7da4c79e63aa9b7c8e68bb4e578a662c49591075) without setup. All 13 external Action invocations pin full SHAs. |
| 29. Security headers | FIXED | All four staged HTML pages now carry deny-by-default CSP and `no-referrer` meta. Script pages allow same-origin scripts. The outcome page allows one stylesheet hash. Inline style attributes are disabled. [Browser gate](.github/ci/browser.mjs) passed 22 local cases with CSP active. Pages serves HSTS, while `frame-ancestors`, HSTS and `X-Content-Type-Options: nosniff` require server headers. This deployment cannot set custom response headers, so other origins can still attempt to frame the site. |
| 30. Independent adversarial review | PASS | A blind cross-family reviewer examined the exact audit diff at `d6a40ed`, checked all 30 rows, and found no publication blocker. The review prompted stricter field link validation and a regression test. It used local evidence and did not retest GitHub settings or hosted endpoints. |

## CI and remaining risks

GitHub reports no protection or ruleset for `main`. The CI workflow grants only repository read. The schedule scopes write access to its checkpoint job. Pages grants Pages and OIDC write only to deployment, which depends on validation from literal `main`. No workflow uses `pull_request_target`. Protecting `main` and enabling private vulnerability reporting require repository settings approval. [CI](.github/workflows/ci.yml) · [Pages](.github/workflows/pages.yml) · [Nightly](.github/workflows/live-ledger.yml)

The three concrete risks were unprotected `main`, machine paths published in an earlier trace archive, and clickable external data links on pages without CSP. The first needs approval. The latter two have fixes in this audit PR and the public trace's earlier revision remains accessible.

## Dependabot

All ten are open. The verdict for each is hold for the ordinary dependency review. The current dependency scans did not establish a high or critical issue requiring any of these updates.

| PR | Verdict and risk |
| --- | --- |
| [#1](https://github.com/paapa-kusi/cbb-pregame-forecast/pull/1) | Hold. Deploy Pages v5 needs an artifact and environment compatibility check. |
| [#2](https://github.com/paapa-kusi/cbb-pregame-forecast/pull/2) | Hold. Checkout v7 needs runner and credential handling checks. |
| [#3](https://github.com/paapa-kusi/cbb-pregame-forecast/pull/3) | Hold. Setup Node v7 needs lockfile and npm cache verification. |
| [#4](https://github.com/paapa-kusi/cbb-pregame-forecast/pull/4) | Hold. Setup Python v7 needs the interpreter and pip cache matrix. |
| [#5](https://github.com/paapa-kusi/cbb-pregame-forecast/pull/5) | Hold. Upload Artifact v7 needs staged paths and download behavior checked. |
| [#6](https://github.com/paapa-kusi/cbb-pregame-forecast/pull/6) | Hold. Pycodestyle 2.15 may exceed the pinned Flake8 constraints. |
| [#7](https://github.com/paapa-kusi/cbb-pregame-forecast/pull/7) | Hold. Flake8 7.5 should be verified with compatible lint dependencies. |
| [#8](https://github.com/paapa-kusi/cbb-pregame-forecast/pull/8) | Hold. Pyflakes 4 is a major bump and needs diagnostics and compatibility checks. |
| [#9](https://github.com/paapa-kusi/cbb-pregame-forecast/pull/9) | Hold. Mypy 2 may change the type checker diagnostics or configuration. |
| [#10](https://github.com/paapa-kusi/cbb-pregame-forecast/pull/10) | Hold. Typing Extensions 4.16 needs the supported Python floor checked. |

# Handoff: claude/v5-cbb (local only, nothing pushed)

**State:** engine, model, homepage, workflow and docs are done and committed. Blind cross-family review has NOT happened (Gemini quota exhausted, resets about 25h after 2026-12-11). Not merged, not deployed.

**Tests (final code):** `python3 -B -m unittest discover -s tests` 248 OK; `npm --prefix .github/ci run browser` 0 violations; `DESK_ROOT=build/ci-pages npm run test:desk -- --update-snapshots=none` 32 passed (run `python3 -B .github/ci/stage_pages.py` first, after removing build/ci-pages).

**Measured results:** `model_results.json`. Kaggle walk-forward 2022-25: men MAE 8.9626 (target 9.05 met), women 9.6012 (target 9.60 missed by 0.0012). ESPN-feed 2025-26: men 9.182, women 9.732 (`prior_decay_tau` chosen on this feed, so contaminated; live ledger is the clean holdout).

**Remaining concerns:** no live settled pairs for the shipped model yet; women's market lines are sparse; `DUNKAPI_API_KEY` repo secret is unused; first Actions run after merge should be started with workflow_dispatch (schedule can be delayed 13-17h).

**Artifacts:** live.py, espn.py, odds_api.py, efficiency_model.py, model_params.json, model_results.json, .github/workflows/live.yml, showcase/index.html, tests/test_live_recorded.py + tests/fixtures/espn_recorded.json, docs/evidence/legacy-quarantine.md.

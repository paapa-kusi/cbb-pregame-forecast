# Live ledger decisions

**Historical, up to "Reading settlement rows".** The next sections describe the retired first design (scheduled-run witnesses, the referee, the 90-minute rule). They do not describe the current pipeline.

The target is an automatically settled forecast pair for each league. The referee requires an append-only Git history, stable league and game identity, published lock evidence, and independent finals including actual tip. A lock candidate needs at least 90 minutes before the scheduled tip. A verified lock predates the scheduled and actual tip. Each excluded game has a status count so one late or revised result cannot hide other pairs. A settlement comes from a successful scheduled run after completion. The off-box audit independently recomputes the errors. An active source account, licensed final evidence and hosted run remain prerequisites for live coverage.

| Decision | Without it |
| --- | --- |
| Record each new event in the first commit that introduces it. Use GitHub's separately collected schedule-run witness for when it was public. | A self-asserted commit timestamp can be backdated. |
| Replay each league separately with day-batched Elo initialized from the preceding four Eastern dates and a home-edge comparator fitted on those same finals. | A market feed would add cost or licensing requirements, and a single series provides no paired MAE. |
| Keep raw provider responses and independent finals private. Publish derived predictions, paired errors and the observation receipts on a dedicated data branch. | A public results file would replicate the provider's feed. |
| Require real paired examples for both leagues before counting the headline as delivered. | One archived men's game leaves the live result and women's coverage unmeasured. |

The off-box verifier takes an array of witnesses keyed by exact checkpoint commit SHA. Each witness includes `event` (schedule), `run_id` and `published_at` using GitHub's completion time for the witness job after the push. The job name includes the exact published commit. Run `python3 -B live_witness.py RUN_ID --reviewed-sha SHA` per trusted workflow run and collect the outputs in the witnesses array. The referee and collector use string run IDs. The finals array contains league, stable game ID, home and away IDs, scores, actual tip and completion time. Keep both inputs outside the worker checkout.

```sh
python3 -B live_referee.py --ref origin/live-ledger-data --witnesses /path/to/witnesses.json --finals /path/to/finals.json
```

The machine data path for SHEET EV-02 is `docs/evidence/live/ledger.jsonl` on `live-ledger-data` once active. The public-facing count should use referee-verified pairs and label the comparator home edge. The December 8 archive remains at `evidence/prospective-dec08:docs/evidence/prospective-dec08.json`.

## Reading settlement rows

Signed errors are forecast minus actual, home minus away. Read a row's `model` before you use its errors. The old pipeline's Elo (4-day cold start) and the current pipeline's Elo baseline (walk-forward over prior seasons) are different models, so do not pool their `elo_signed_error`.

| Settlement row | `model_signed_error` | `elo_signed_error` |
| --- | --- | --- |
| `"model": "efficiency-v5.1"` | v5.1 error | v5.1's Elo baseline |
| `"model": "elo-4day-legacy"` (old-pipeline lock) | null | old pipeline's Elo error |
| no `model`, has `model_signed_error` | error of the lock it settles, whichever model that is | that lock's Elo baseline error; null for an old-pipeline lock |
| no `model`, has `elo_error` | absent | absent; `elo_error` is the old pipeline's absolute error |

A row without `model` was written before settlements carried it. To find the lock it settles, take the lock rows with the same `league` and `game`: the v5.1 lock if there is one, otherwise the old pipeline's (`source: dunkapi_candidate`).

The 66 rows of the third shape written by run 49710725064 (December 16, 2026 UTC) all settle old-pipeline locks, so their `model_signed_error` is the old Elo's error and **not a v5.1 error**. Rows are append-only, so they stay as written.

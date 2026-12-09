# Live ledger decisions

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

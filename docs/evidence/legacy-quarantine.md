# Quarantined first-pilot locks

The December 6 pilot locked 89 forecasts with a 4-day cold-start Elo model. One settled (Florida 87, Vermont 47). The other 88 stayed pending because the pilot required two independent official final sources, and no second source was ever configured.

They are **not** part of the live ledger, the season record or any headline number. The live ledger holds only the current model's forecasts, and every row there ends as settled or voided, never pending. The aggregate counts are kept at `docs/evidence/prospective-dec08.json` on the `evidence/prospective-dec08` branch. Their per-game rows lived in an uncommitted local database and cannot be settled from public evidence, so they are retired rather than re-scored with a different model.

On December 11 the first nightly job also locked 31 forecasts with that same cold-start Elo (tagged `elo-4day-legacy`). The settlement job closes them like any other row, and the homepage excludes them because they are not the shipped model.

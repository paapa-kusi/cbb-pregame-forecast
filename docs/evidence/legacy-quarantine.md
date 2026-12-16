# Quarantined first-pilot locks

The December 6 pilot locked 89 forecasts with a 4-day cold-start Elo model. One settled (Florida 87, Vermont 47). The other 88 stayed pending because the pilot required two independent official final sources, and no second source was ever configured.

They are **not** part of the live ledger, the season record or any headline number. The live ledger holds only the current model's forecasts, and every row there ends as settled or voided, never pending. The aggregate counts are kept at `docs/evidence/prospective-dec08.json` on the `evidence/prospective-dec08` branch. Their per-game rows lived in an uncommitted local database and cannot be settled from public evidence, so they are retired rather than re-scored with a different model.

From December 11 until the current pipeline replaces it, the old nightly job kept locking forecasts with that same cold-start Elo (tagged `elo-4day-legacy`): 301 locks and 177 settlements as of December 13. The new settlement job closes the open ones like any other row, and the homepage excludes all of them because they are not the shipped model. Where the old job had already locked a game that has not tipped, the shipped model locks its own forecast for it; that later lock is the one graded, and the game's single result closes both.

"""Synthetic unit tests for season-phase-conditional split-conformal intervals."""

from dataclasses import replace
import math
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from benchmarks.ncaa_phase_conformal import (
    PHASES,
    classify_phase,
    conformal_quantile,
    evaluate_phase_conformal,
    load_phase_metadata,
)
from ncaa_archive import BoxScore, Game as ArchiveGame
from ncaa_scorecard import HOLDOUT_SEASONS

_BOX = BoxScore(25, 60, 8, 22, 12, 16, 10, 24, 14, 12, 6, 3, 18)


def _archive_game(season, day, phase, a, b, a_score, b_score, a_loc="N"):
    return ArchiveGame(season, day, phase, a, b, a_score, b_score, a_loc, 0, _BOX, _BOX)


class PhaseConformalTests(unittest.TestCase):
    def test_conformal_quantile_exact_finite_sample_rank(self):
        # n=9, alpha=0.10 => ceil(10 * 0.9) = 9 => 9th of 9 (no float drift)
        self.assertEqual(conformal_quantile(range(1, 10), 0.10), 9.0)
        # n=10, alpha=0.10 => ceil(11 * 0.9) = ceil(9.9) = 10 => 10th of 10
        self.assertEqual(conformal_quantile(range(1, 11), 0.10), 10.0)
        # n=19, alpha=0.10 => ceil(20 * 0.9) = 18 => 18th of 19
        self.assertEqual(conformal_quantile(range(1, 20), 0.10), 18.0)
        # n=8, alpha=0.10 => ceil(9 * 0.9) = ceil(8.1) = 9 > 8 => inf
        self.assertTrue(math.isinf(conformal_quantile(range(1, 9), 0.10)))
        with self.assertRaises(ValueError):
            conformal_quantile([], 0.10)
        with self.assertRaises(ValueError):
            conformal_quantile([-1.0, 2.0], 0.10)

    def test_classify_phase_structural_rules_and_independents(self):
        confs = {
            (2022, 1): "acc",
            (2022, 2): "acc",
            (2022, 3): "sec",
            (2022, 4): "ind",
            (2022, 5): "ind",
        }
        ct_keys = frozenset({(2022, 125, 1, 2)})
        # Same conference regular season
        self.assertEqual(
            classify_phase(_archive_game(2022, 60, "regular", 1, 2, 70, 65), confs, ct_keys),
            "conference_regular",
        )
        # Same conference in conference tourney => postseason
        self.assertEqual(
            classify_phase(_archive_game(2022, 125, "regular", 2, 1, 70, 65), confs, ct_keys),
            "postseason",
        )
        # NCAA tournament => postseason
        self.assertEqual(
            classify_phase(_archive_game(2022, 138, "tournament", 1, 3, 70, 65), confs, ct_keys),
            "postseason",
        )
        # Different conferences regular season => non_conference
        self.assertEqual(
            classify_phase(_archive_game(2022, 15, "regular", 1, 3, 70, 65), confs, ct_keys),
            "non_conference",
        )
        # Two independents playing each other => non_conference (not conference_regular)
        self.assertEqual(
            classify_phase(_archive_game(2022, 40, "regular", 4, 5, 70, 65), confs, ct_keys),
            "non_conference",
        )
        # Missing conference membership fails closed
        with self.assertRaises(ValueError):
            classify_phase(_archive_game(2022, 40, "regular", 1, 99, 70, 65), confs, ct_keys)

    def test_load_phase_metadata_from_zip_and_conflict_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            zpath = Path(tmp) / "tiny.zip"
            with ZipFile(zpath, "w") as zf:
                zf.writestr("MTeamConferences.csv", "Season,TeamID,ConfAbbrev\n2022,1,acc\n2022,2,acc\n")
                zf.writestr(
                    "MConferenceTourneyGames.csv",
                    "Season,ConfAbbrev,DayNum,WTeamID,LTeamID\n2022,acc,125,2,1\n",
                )
            confs, ct = load_phase_metadata(zpath, "M")
            self.assertEqual(confs, {(2022, 1): "acc", (2022, 2): "acc"})
            self.assertEqual(ct, frozenset({(2022, 125, 1, 2)}))

            bad = Path(tmp) / "bad.zip"
            with ZipFile(bad, "w") as zf:
                zf.writestr("MTeamConferences.csv", "Season,TeamID,ConfAbbrev\n2022,1,acc\n2022,1,sec\n")
                zf.writestr("MConferenceTourneyGames.csv", "Season,ConfAbbrev,DayNum,WTeamID,LTeamID\n")
            with self.assertRaises(ValueError):
                load_phase_metadata(bad, "M")

    def test_holdout_outcomes_cannot_leak_into_calibration_quantiles_or_prob_scale(self):
        # Build synthetic 2017–2025 seasons with distinct phase variances:
        # non_conference has large errors, conference_regular small, postseason medium.
        games = []
        confs = {}
        ct_keys = set()
        for season in (2017, 2018, 2019, 2020, 2021, *HOLDOUT_SEASONS):
            for t, c in ((1, "acc"), (2, "acc"), (3, "sec"), (4, "sec")):
                confs[(season, t)] = c
            # 10 non-conf games across 3 weeks
            for i in range(10):
                day = 1 + i * 2
                margin = 25 if i % 2 == 0 else -25
                a_s, b_s = (85, 60) if margin > 0 else (60, 85)
                games.append(_archive_game(season, day, "regular", 1, 3, a_s, b_s))
            # 12 conf-reg games across 3 weeks (tight margins)
            for i in range(12):
                day = 50 + i * 2
                a_s, b_s = (73, 70) if i % 2 == 0 else (70, 73)
                games.append(_archive_game(season, day, "regular", 1, 2, a_s, b_s))
            # 10 postseason games (conf tourney + ncaa) across 3 weeks (medium margins)
            for i in range(5):
                day = 118 + i * 2
                a_s, b_s = (78, 70) if i % 2 == 0 else (70, 78)
                games.append(_archive_game(season, day, "regular", 3, 4, a_s, b_s))
                ct_keys.add((season, day, 3, 4))
            for i in range(5):
                day = 135 + i * 3
                a_s, b_s = (79, 70) if i % 2 == 0 else (70, 79)
                games.append(_archive_game(season, day, "tournament", 2, 4, a_s, b_s))

        baseline = evaluate_phase_conformal(games, "M", confs, frozenset(ct_keys))
        # Mutate holdout scores dramatically and verify 2017–2021 calibration is byte-identical.
        mutated = [
            replace(g, a_score=g.a_score + 150) if g.season >= 2022 else g
            for g in games
        ]
        after = evaluate_phase_conformal(mutated, "M", confs, frozenset(ct_keys))

        self.assertEqual(baseline["calibration_2017_2021"], after["calibration_2017_2021"])
        self.assertEqual(
            baseline["protocol"]["probability_calibration"],
            after["protocol"]["probability_calibration"],
        )
        # In this synthetic heteroskedastic regime, non_conference quantile > conference_regular quantile
        cal_p = baseline["calibration_2017_2021"]["by_phase"]
        self.assertGreater(cal_p["non_conference"]["quantile"], cal_p["conference_regular"]["quantile"])
        # Phase-conditional should eliminate pooled undercoverage on the high-variance phase
        pooled_wp = baseline["holdout_2022_2025"]["pooled"]["worst_phase"]
        self.assertLess(
            pooled_wp["phase_conditional"]["worst_phase_shortfall"],
            pooled_wp["pooled"]["worst_phase_shortfall"],
        )
        # Every phase must appear in output
        self.assertEqual(
            set(baseline["holdout_2022_2025"]["pooled"]["by_phase"]),
            set(PHASES),
        )
        diag = pooled_wp["diagnostics"]
        self.assertEqual(
            diag["bootstrap_draws_shortfall_reduced"]
            + diag["bootstrap_draws_shortfall_tied"]
            + diag["bootstrap_draws_shortfall_worsened"],
            pooled_wp["valid_bootstrap_draws"],
        )
        self.assertLess(
            diag["cross_phase_coverage_range_phase_conditional"],
            diag["cross_phase_coverage_range_pooled"],
        )


if __name__ == "__main__":
    unittest.main()

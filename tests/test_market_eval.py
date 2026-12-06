"""Tests for market_eval.py. All data here is SYNTHETIC and generated in-process."""
import copy
import hashlib
import json
import math
import random
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import market_eval as me  # noqa: E402

MODELS = ["zero", "site_edge", "incumbent", "elo", "efficiency", "market"]


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_doc(seed=1, n_train=40, n_test=30, box=True, odds=True, incumbent=True):
    rng = random.Random(seed)
    teams = [f"T{i}" for i in range(8)]
    strength = {t: rng.gauss(0, 5) for t in teams}
    games = []
    for season, n, start in (("2024", n_train, datetime(2024, 11, 1, 18, tzinfo=timezone.utc)),
                             ("2025", n_test, datetime(2025, 11, 1, 18, tzinfo=timezone.utc))):
        for i in range(n):
            tip = start + timedelta(hours=7 * i)
            h, a = rng.sample(teams, 2)
            neutral = rng.random() < 0.1
            true = (0 if neutral else 3) + strength[h] - strength[a]
            margin = 0
            while margin == 0:
                margin = round(true + rng.gauss(0, 9))
            hs = 70 + margin // 2 + (5 if margin > 0 else 0)
            hs = max(hs, 40)
            as_ = hs - margin
            if as_ < 0:
                as_, hs = 40, 40 + margin
            poss = round(68 + rng.gauss(0, 3), 1)
            revs = [{"revision_id": "r1", "available_utc": iso(tip + timedelta(hours=3)),
                     "home_score": hs, "away_score": as_}]
            if box:
                revs[0]["box"] = {"possessions": poss}
            if rng.random() < 0.2:  # a later correction that keeps the winner
                fix = dict(revs[0], revision_id="r2",
                           available_utc=iso(tip + timedelta(days=1)),
                           home_score=hs + (1 if margin > 0 else 0),
                           away_score=as_ + (0 if margin > 0 else 1))
                revs.append(fix)
            g = {"game_id": f"{season}-{i:03d}", "season": season, "home": h, "away": a,
                 "neutral": neutral, "tip_utc": iso(tip),
                 "schedule_observed_utc": iso(tip - timedelta(days=5)),
                 "result_revisions": revs, "odds": [], "incumbent": []}
            if odds:
                g["odds"] = [
                    {"observed_utc": iso(tip - timedelta(hours=3)), "source": "synthetic-book",
                     "home_margin_line": round((true + rng.gauss(0, 4)) * 2) / 2},
                    {"observed_utc": iso(tip - timedelta(minutes=20)), "source": "synthetic-book",
                     "home_margin_line": round((true + rng.gauss(0, 3)) * 2) / 2},
                ]
            if incumbent:
                g["incumbent"] = [{"observed_utc": iso(tip - timedelta(hours=1)),
                                   "pred_margin": round(true + rng.gauss(0, 5), 1)}]
            games.append(g)
    return {
        "schema": "market-eval/1", "data_label": "synthetic", "games": games,
        "split": {"train_seasons": ["2024"], "test_seasons": ["2025"],
                  "freeze_utc": "2025-10-01T00:00:00Z",
                  "scored_as_of_utc": "2026-06-01T00:00:00Z",
                  "close_window_minutes": 90, "seed": 7, "market_source": "synthetic-book"},
    }


def fc(doc):
    return me.forecasts(doc, retrospective_only=True)


def game(doc, gid):
    return next(g for g in doc["games"] if g["game_id"] == gid)


class ValidationTest(unittest.TestCase):
    def bad(self, mutate, fragment=""):
        doc = make_doc(3, 10, 8)
        mutate(doc)
        with self.assertRaises(me.ValidationError) as cm:
            me.evaluate(doc)
        self.assertIn(fragment, str(cm.exception))

    def test_valid_doc_passes(self):
        me.evaluate(make_doc(3, 10, 8))

    def test_timestamp_formats_rejected(self):
        for bad in ("2025-11-01", "2025-11-01T18:00:00", "2025-11-01T18:00:00+00:00",
                    "2025-11-01 18:00:00Z", "2025-11-01T18:00Z", 5, None):
            self.bad(lambda d, b=bad: d["games"][12].update(tip_utc=b), "tip_utc")

    def test_schedule_must_precede_tip_strictly(self):
        self.bad(lambda d: d["games"][12].update(schedule_observed_utc=d["games"][12]["tip_utc"]),
                 "schedule_observed_utc")

    def test_revision_must_follow_tip(self):
        self.bad(lambda d: d["games"][12]["result_revisions"][0].update(
            available_utc=d["games"][12]["tip_utc"]), "available_utc")

    def test_identity_rules(self):
        self.bad(lambda d: d["games"][1].update(game_id=d["games"][0]["game_id"]), "duplicate game_id")
        self.bad(lambda d: d["games"][1].update(game_id="  "), "game_id")
        self.bad(lambda d: d["games"][1].update(away=d["games"][1]["home"]), "home and away")
        self.bad(lambda d: d["games"][1]["result_revisions"][0].update(revision_id=""), "revision_id")

    def test_duplicate_availability_within_game_rejected(self):
        def m(d):
            r = d["games"][12]["result_revisions"]
            r.append(dict(r[0], revision_id="dup"))
        self.bad(m, "duplicate available_utc")

    def test_tie_and_bad_scores_rejected(self):
        self.bad(lambda d: d["games"][12]["result_revisions"][0].update(home_score=60, away_score=60), "tie")
        self.bad(lambda d: d["games"][12]["result_revisions"][0].update(home_score=-1), "score")
        self.bad(lambda d: d["games"][12]["result_revisions"][0].update(home_score=True), "score")

    def test_line_must_be_half_point_finite(self):
        self.bad(lambda d: d["games"][12]["odds"][0].update(home_margin_line=3.3), "home_margin_line")
        self.bad(lambda d: d["games"][12]["odds"][0].update(home_margin_line=float("nan")), "home_margin_line")

    def test_split_rules(self):
        self.bad(lambda d: d["split"].update(test_seasons=["2024"]), "disjoint")
        self.bad(lambda d: d["split"].update(freeze_utc="2024-11-01T19:00:00Z"), "freeze_utc")
        self.bad(lambda d: d["split"].update(scored_as_of_utc="2025-09-01T00:00:00Z"), "scored_as_of_utc")
        self.bad(lambda d: d.update(schema="x"), "schema")
        self.bad(lambda d: d.update(data_label="maybe"), "data_label")


class DeterminismTest(unittest.TestCase):
    def test_repeat_and_shuffled_inputs_identical(self):
        for seed in range(5):
            doc = make_doc(seed)
            base = json.dumps(me.evaluate(doc), sort_keys=True)
            self.assertEqual(base, json.dumps(me.evaluate(copy.deepcopy(doc)), sort_keys=True))
            rng = random.Random(seed)
            shuf = copy.deepcopy(doc)
            rng.shuffle(shuf["games"])
            for g in shuf["games"]:
                rng.shuffle(g["odds"])
                rng.shuffle(g["result_revisions"])
            self.assertEqual(base, json.dumps(me.evaluate(shuf), sort_keys=True))


class BoundaryTest(unittest.TestCase):
    def test_direct_quotes_keep_storage_order_and_reject_cutoff_equality(self):
        game = me.normalize(tiny_doc())["games"][-1]
        tip = game.tip
        earlier = lambda minutes: tip - timedelta(minutes=minutes)
        game.odds = [(earlier(90), 3, "a"), (tip, 99, "a"),
                     (earlier(30), 4, "b"), (earlier(10), 5, "b")]
        self.assertEqual(me.close_line(game, 90, "a"), (3, "ok"))
        game.inc = [(earlier(20), 3), (tip, 99), (earlier(30), 6)]
        self.assertEqual(me.incumbent_pred(game), 6)

    def test_odds_at_tip_ignored_one_second_earlier_used(self):
        doc = make_doc(2, 10, 8)
        g = game(doc, "2025-003")
        tip = datetime.strptime(g["tip_utc"], "%Y-%m-%dT%H:%M:%SZ")
        g["odds"] = [{"observed_utc": iso(tip - timedelta(seconds=1)), "source": "synthetic-book", "home_margin_line": 4.5}]
        self.assertEqual(me.close_quotes(doc)["2025-003"]["line"], 4.5)
        g["odds"].append({"observed_utc": iso(tip), "source": "synthetic-book", "home_margin_line": -9.5})
        self.assertEqual(me.close_quotes(doc)["2025-003"]["line"], 4.5)
        g["odds"] = [g["odds"][1]]
        self.assertIsNone(me.close_quotes(doc)["2025-003"]["line"])

    def test_stale_close_line_not_qualified(self):
        doc = make_doc(2, 10, 8)
        g = game(doc, "2025-003")
        tip = datetime.strptime(g["tip_utc"], "%Y-%m-%dT%H:%M:%SZ")
        g["odds"] = [{"observed_utc": iso(tip - timedelta(minutes=91)), "source": "synthetic-book", "home_margin_line": 4.5}]
        self.assertIsNone(me.close_quotes(doc)["2025-003"]["line"])
        g["odds"][0]["observed_utc"] = iso(tip - timedelta(minutes=90))
        self.assertEqual(me.close_quotes(doc)["2025-003"]["line"], 4.5)

    def test_result_available_exactly_at_cutoff_is_excluded(self):
        doc = make_doc(2, 10, 8)
        target = game(doc, "2025-005")
        prior = game(doc, "2025-004")
        tip = datetime.strptime(target["tip_utc"], "%Y-%m-%dT%H:%M:%SZ")
        base = fc(doc)["games"]["2025-005"]["elo"]
        prior["result_revisions"] = [dict(prior["result_revisions"][0], available_utc=iso(tip),
                                          home_score=130, away_score=50)]
        self.assertEqual(fc(doc)["games"]["2025-005"]["elo"],
                         fc(make_without(doc, "2025-004"))["games"]["2025-005"]["elo"])
        prior["result_revisions"][0]["available_utc"] = iso(tip - timedelta(seconds=1))
        self.assertNotEqual(fc(doc)["games"]["2025-005"]["elo"],
                            fc(make_without(doc, "2025-004"))["games"]["2025-005"]["elo"])
        del base


def make_without(doc, gid):
    d = copy.deepcopy(doc)
    d["games"] = [g for g in d["games"] if g["game_id"] != gid]
    return d


class FutureInvarianceTest(unittest.TestCase):
    def future_mutations(self, doc, target_tip, rng):
        """Mutate only information with time >= target_tip (test-season data)."""
        d = copy.deepcopy(doc)
        for g in d["games"]:
            if g["season"] != "2025":
                continue
            for r in g["result_revisions"]:
                if r["available_utc"] >= iso(target_tip):
                    r["home_score"], r["away_score"] = rng.randint(50, 110), rng.randint(50, 110)
                    if r["home_score"] == r["away_score"]:
                        r["home_score"] += 1
            if g["tip_utc"] > iso(target_tip):
                g["odds"] = [dict(o, home_margin_line=rng.choice([-20.5, 0.5, 15.5])) for o in g["odds"]]
            if g["tip_utc"] >= iso(target_tip):  # snapshots at/after the target tip never qualify for it
                g["odds"] = g["odds"] + [{"observed_utc": iso(target_tip + timedelta(minutes=rng.randint(0, 99))),
                                          "source": "synthetic-book", "home_margin_line": 7.5}]
            # corrections available at/after the target tip, for games tipped earlier
            if g["tip_utc"] < iso(target_tip):
                g["result_revisions"].append({
                    "revision_id": "late", "available_utc": iso(target_tip + timedelta(seconds=rng.randint(0, 5000))),
                    "home_score": 99, "away_score": 1})
        return d

    def test_forecast_invariant_to_future_and_corrections(self):
        for seed in range(4):
            rng = random.Random(100 + seed)
            doc = make_doc(seed)
            base = fc(doc)
            for gid in ["2025-000", "2025-007", "2025-019", "2025-029"]:
                tip = datetime.strptime(game(doc, gid)["tip_utc"], "%Y-%m-%dT%H:%M:%SZ")
                mutated = self.future_mutations(doc, tip, rng)
                got = fc(mutated)
                self.assertEqual(base["params"], got["params"], "fit must be train-only")
                self.assertEqual(base["games"][gid], got["games"][gid], f"seed {seed} {gid}")
                # every earlier test game too
                for other, preds in base["games"].items():
                    if game(doc, other)["tip_utc"] <= iso(tip):
                        self.assertEqual(preds, got["games"][other])

    def test_correction_before_cutoff_is_not_ignored(self):
        doc = make_doc(4, 20, 12)
        base = fc(doc)["games"]["2025-008"]["elo"]
        d = copy.deepcopy(doc)
        target = game(d, "2025-008")
        prior = next(g for g in d["games"] if g["season"] == "2025" and g["game_id"] < "2025-008"
                     and {g["home"], g["away"]} & {target["home"], target["away"]})
        tip = datetime.strptime(prior["tip_utc"], "%Y-%m-%dT%H:%M:%SZ")
        prior["result_revisions"].append({"revision_id": "fix", "available_utc": iso(tip + timedelta(hours=5)),
                                          "home_score": 120, "away_score": 40})
        self.assertNotEqual(base, fc(d)["games"]["2025-008"]["elo"])

    def test_params_ignore_post_freeze_train_corrections_and_test_scores(self):
        doc = make_doc(5)
        base = fc(doc)["params"]
        d = copy.deepcopy(doc)
        game(d, "2024-010")["result_revisions"].append(
            {"revision_id": "late", "available_utc": "2025-10-02T00:00:00Z", "home_score": 150, "away_score": 20})
        for g in d["games"]:
            if g["season"] == "2025":
                g["result_revisions"][0]["home_score"] += 30
        self.assertEqual(base, fc(d)["params"])
        d2 = copy.deepcopy(doc)
        game(d2, "2024-010")["result_revisions"][0]["home_score"] += 25
        self.assertNotEqual(base["site_edge"], fc(d2)["params"]["site_edge"])


class PairedMetricsTest(unittest.TestCase):
    def test_same_eligible_ids_for_all_models(self):
        doc = make_doc(6)
        game(doc, "2025-004")["odds"] = []            # no close line
        game(doc, "2025-006")["incumbent"] = []       # no incumbent
        rep = me.evaluate(doc)
        ids = rep["eligible"]["game_ids"]
        self.assertEqual(ids, sorted(ids))
        self.assertNotIn("2025-004", ids)
        self.assertNotIn("2025-006", ids)
        self.assertEqual(rep["exclusions"]["no_close_line"], 1)
        self.assertEqual(rep["exclusions"]["no_incumbent"], 1)
        for m in MODELS:
            self.assertEqual(rep["models"][m]["state"], "ok", m)
            self.assertEqual(rep["models"][m]["metrics"]["n"], len(ids), m)
            self.assertEqual(rep["models"][m]["metrics"]["game_ids_digest"],
                             rep["eligible"]["game_ids_digest"])
        self.assertEqual(len(ids), 30 - 2)

    def test_exclusion_accounting_sums(self):
        doc = make_doc(7)
        game(doc, "2025-001")["result_revisions"] = [
            dict(game(doc, "2025-001")["result_revisions"][0], available_utc="2026-07-01T00:00:00Z")]
        game(doc, "2025-002")["odds"] = []
        rep = me.evaluate(doc)
        x = rep["exclusions"]
        self.assertEqual(x["no_outcome_by_as_of"], 1)
        self.assertEqual(x["test_games_total"], rep["eligible"]["n"] + x["no_outcome_by_as_of"]
                         + x["excluded_by_requirements"])

    def test_missing_fields_counted_independently(self):
        doc = make_doc(7)
        game(doc, "2025-002")["odds"] = []
        game(doc, "2025-002")["incumbent"] = []
        game(doc, "2025-003")["odds"] = []
        game(doc, "2025-004")["incumbent"] = []
        x = me.evaluate(doc)["exclusions"]
        self.assertEqual(x["no_close_line"], 2)
        self.assertEqual(x["no_incumbent"], 2)
        self.assertEqual(x["excluded_by_requirements"], 3)

    def test_no_market_coverage_still_counts_missing_quotes(self):
        doc = tiny_doc()
        for row in doc["games"]:
            row["odds"] = []
        report = me.evaluate(doc)
        counts = report["exclusions"]
        self.assertEqual(report["eligible"]["n"], 4)
        self.assertEqual(counts["no_close_line_missing"], 4)
        self.assertEqual(counts["excluded_by_requirements"], 0)

    def test_zero_and_site_edge_exact_values(self):
        doc = tiny_doc()
        rep = me.evaluate(doc)
        # train margins (non-neutral): +10, +4, -2 -> mean 4.0; neutral train game excluded from the edge
        self.assertEqual(fc(doc)["params"]["site_edge"], 4.0)
        ids = rep["eligible"]["game_ids"]
        self.assertEqual(ids, ["t-1", "t-2", "t-3", "t-4"])
        # test margins: +6, -3, +8 (home), neutral +2
        self.assertAlmostEqual(rep["models"]["zero"]["metrics"]["mae"], (6 + 3 + 8 + 2) / 4)
        self.assertAlmostEqual(rep["models"]["zero"]["metrics"]["rmse"], math.sqrt((36 + 9 + 64 + 4) / 4), places=5)
        # site edge: predictions 4,4,4,0 -> errors 2,7,4,2
        self.assertAlmostEqual(rep["models"]["site_edge"]["metrics"]["mae"], (2 + 7 + 4 + 2) / 4)
        self.assertAlmostEqual(rep["models"]["site_edge"]["metrics"]["bias"], (-2 + 7 - 4 - 2) / 4)  # error = prediction - margin

    def test_ats_push_denominators_and_wilson(self):
        doc = tiny_doc()
        rep = me.evaluate(doc)
        # lines: t-1 +3.5 (home won by 6), t-2 +4.5 (lost by 3), t-3 +8.0 (home won by 8 -> push), t-4 -1.5 (+2)
        site = rep["models"]["site_edge"]["ats"]
        # site edge picks home (4 > 3.5) -> win; home 4 < 4.5 pick away -> away covers (home lost) -> win;
        # 4 < 8.0 pick away, home won exactly 8 -> push; neutral pred 0 > -1.5 pick home, +2 > -1.5 -> win
        self.assertEqual((site["wins"], site["losses"], site["pushes"], site["no_bet"]), (3, 0, 1, 0))
        self.assertEqual(site["decided"], 3)
        self.assertEqual(site["win_rate"], 1.0)
        lo, hi = site["interval_95"]["low"], site["interval_95"]["high"]
        self.assertAlmostEqual(lo, 3 / (3 + 1.96 ** 2) * 1 + 0 - 0, places=0)  # loose sanity
        self.assertAlmostEqual(lo, 0.4385, places=3)  # Wilson n=3, p=1
        self.assertAlmostEqual(hi, 1.0, places=3)
        self.assertIn("Wilson", site["interval_95"]["method"])
        zero = rep["models"]["zero"]["ats"]
        # zero picks away unless line <0: t-1 away loses, t-2 away wins, t-3 away push, t-4 home... 0 > -1.5 home wins
        self.assertEqual((zero["wins"], zero["losses"], zero["pushes"]), (2, 1, 1))
        self.assertAlmostEqual(zero["win_rate"], 2 / 3, places=5)
        self.assertEqual(rep["models"]["market"]["ats"]["state"], "unsupported")

    def test_paired_differences_have_intervals_and_counts(self):
        rep = me.evaluate(make_doc(8))
        p = rep["paired"]["elo_vs_zero"]
        self.assertEqual(p["n"], rep["eligible"]["n"])
        self.assertEqual(p["model_better"] + p["model_worse"] + p["tied"], p["n"])
        self.assertLessEqual(p["mae_diff_interval_95"]["low"], p["mae_diff"])
        self.assertGreaterEqual(p["mae_diff_interval_95"]["high"], p["mae_diff"])
        self.assertIn("bootstrap", p["mae_diff_interval_95"]["method"])
        self.assertIn("market_vs_zero", rep["paired"])
        self.assertNotIn("market_vs_market", rep["paired"])
        self.assertIn("elo_vs_market", rep["paired"])


class UnsupportedStatesTest(unittest.TestCase):
    def test_no_market_no_incumbent_no_box(self):
        rep = me.evaluate(make_doc(9, odds=False, incumbent=False, box=False))
        for m, key in (("market", "no_qualified_close_line"), ("incumbent", "no_incumbent_forecasts"),
                       ("efficiency", "no_box_fields")):
            self.assertEqual(rep["models"][m]["state"], "unsupported", m)
            self.assertEqual(rep["models"][m]["reason"], key)
            self.assertNotIn("metrics", rep["models"][m])
        self.assertEqual(rep["eligible"]["n"], 30)
        self.assertEqual(rep["models"]["zero"]["ats"]["state"], "unsupported")
        self.assertEqual(rep["models"]["elo"]["state"], "ok")
        self.assertEqual(rep["models"]["market"]["probability"]["state"], "unavailable")

    def test_probability_unavailable_without_enough_train_predictions(self):
        doc = make_doc(10)
        for g in doc["games"]:
            if g["season"] == "2024":
                g["odds"] = []
                g["incumbent"] = []
        rep = me.evaluate(doc)
        m = "incumbent"
        self.assertEqual(rep["models"][m]["state"], "ok")
        self.assertEqual(rep["models"][m]["probability"]["state"], "unavailable")
        self.assertIn("train", rep["models"][m]["probability"]["reason"])
        self.assertNotIn("brier", rep["models"][m]["probability"])
        self.assertEqual(rep["models"]["elo"]["probability"]["state"], "ok")

    def test_empty_intersection_is_explicit(self):
        doc = make_doc(11)
        for g in doc["games"]:
            if g["season"] == "2025":
                g["odds"] = g["odds"][:1] if g["game_id"] == "2025-000" else []
        # 2025-000 only has a 3h-old snapshot: stale, so no game qualifies for the market
        rep = me.evaluate(doc)
        self.assertEqual(rep["models"]["market"]["state"], "unsupported")
        self.assertEqual(rep["eligible"]["n"], 30)

    def test_zero_model_probability_and_brier(self):
        rep = me.evaluate(make_doc(12))
        pr = rep["models"]["zero"]["probability"]
        self.assertEqual(pr["state"], "ok")
        self.assertAlmostEqual(pr["brier"], 0.25)
        for b in pr["calibration"]:
            if b["n"]:
                self.assertAlmostEqual(b["mean_predicted"], 0.5)

    def test_calibration_bins_account_for_all_games(self):
        rep = me.evaluate(make_doc(13))
        for m in ("site_edge", "elo", "efficiency", "incumbent"):
            pr = rep["models"][m]["probability"]
            self.assertEqual(pr["state"], "ok", m)
            self.assertEqual(sum(b["n"] for b in pr["calibration"]), rep["eligible"]["n"])
            self.assertTrue(0 <= pr["brier"] <= 1)
            self.assertTrue(pr["fit"]["train_n"] >= 5)


class ModelPropertyTest(unittest.TestCase):
    def test_elo_hyperparameters_come_from_train_only(self):
        for seed in range(3):
            doc = make_doc(seed)
            p = fc(doc)["params"]
            d = copy.deepcopy(doc)
            rng = random.Random(seed)
            for g in d["games"]:
                if g["season"] == "2025":
                    g["result_revisions"][0]["home_score"] = rng.randint(40, 120)
                    g["result_revisions"][0]["away_score"] = 121
            self.assertEqual(p, fc(d)["params"])
            self.assertIn(p["elo"]["k"], me.ELO_K_GRID)
            self.assertIn(p["elo"]["carry"], me.ELO_CARRY_GRID)
            self.assertTrue(0 <= p["elo"]["carry"] <= 1)

    def test_elo_beats_zero_on_strength_driven_synthetic(self):
        wins = 0
        for seed in range(6):
            rep = me.evaluate(make_doc(seed, 60, 40))
            wins += rep["models"]["elo"]["metrics"]["mae"] < rep["models"]["zero"]["metrics"]["mae"]
        self.assertGreaterEqual(wins, 4)  # property on this generator; not a real-data claim

    def test_segments_report_n_and_suppress_small(self):
        rep = me.evaluate(make_doc(14))
        for dim, segs in rep["segments"].items():
            self.assertEqual(sum(s["n"] for s in segs.values()), rep["eligible"]["n"], dim)
            for s in segs.values():
                if s["n"] < me.MIN_SEGMENT_N:
                    self.assertEqual(s["state"], "insufficient_n")
                    self.assertNotIn("mae", s)
                else:
                    self.assertIn("elo", s["mae"])

    def test_labels_present(self):
        rep = me.evaluate(make_doc(15))
        self.assertEqual(rep["data_label"], "synthetic")
        self.assertIn("measured", rep["measurement_note"])


def tiny_doc():
    def g(gid, season, h, a, tip, hs, as_, neutral=False, line=None):
        tipdt = datetime.strptime(tip, "%Y-%m-%dT%H:%M:%SZ")
        out = {"game_id": gid, "season": season, "home": h, "away": a, "neutral": neutral,
               "tip_utc": tip, "schedule_observed_utc": iso(tipdt - timedelta(days=2)),
               "result_revisions": [{"revision_id": "r1", "available_utc": iso(tipdt + timedelta(hours=3)),
                                     "home_score": hs, "away_score": as_}],
               "odds": [], "incumbent": []}
        if line is not None:
            out["odds"] = [{"observed_utc": iso(tipdt - timedelta(minutes=10)), "source": "synthetic-book",
                            "home_margin_line": line}]
        return out
    games = [
        g("a-1", "2024", "A", "B", "2024-12-01T00:00:00Z", 80, 70),
        g("a-2", "2024", "B", "C", "2024-12-02T00:00:00Z", 74, 70),
        g("a-3", "2024", "C", "A", "2024-12-03T00:00:00Z", 68, 70),
        g("a-4", "2024", "A", "C", "2024-12-04T00:00:00Z", 90, 60, neutral=True),
        g("t-1", "2025", "A", "B", "2025-12-01T00:00:00Z", 76, 70, line=3.5),
        g("t-2", "2025", "B", "C", "2025-12-02T00:00:00Z", 67, 70, line=4.5),
        g("t-3", "2025", "C", "A", "2025-12-03T00:00:00Z", 78, 70, line=8.0),
        g("t-4", "2025", "A", "B", "2025-12-04T00:00:00Z", 72, 70, neutral=True, line=-1.5),
    ]
    return {"schema": "market-eval/1", "data_label": "synthetic", "games": games,
            "split": {"train_seasons": ["2024"], "test_seasons": ["2025"],
                      "freeze_utc": "2025-06-01T00:00:00Z", "scored_as_of_utc": "2026-01-01T00:00:00Z",
                      "market_source": "synthetic-book"}}


class CliTest(unittest.TestCase):
    def run_cli(self, doc, code=0):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "in.json"
            p.write_text(json.dumps(doc))
            r = subprocess.run([sys.executable, "-B", "market_eval.py", str(p)], cwd=ROOT, capture_output=True)
        self.assertEqual(r.returncode, code, r.stderr.decode())
        return r

    def test_cli_output_matches_library_and_is_stable(self):
        doc = make_doc(16)
        a = self.run_cli(doc).stdout
        self.assertEqual(a, self.run_cli(doc).stdout)
        self.assertEqual(json.loads(a), json.loads(json.dumps(me.evaluate(doc))))

    def test_cli_rejects_integer_outside_numeric_bounds(self):
        doc = tiny_doc()
        doc["split"]["close_window_minutes"] = 10**400
        result = self.run_cli(doc, code=2)
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(b"Traceback", result.stderr)

    def test_cli_rejects_invalid_input(self):
        doc = make_doc(16, 10, 8)
        doc["schema"] = "nope"
        r = self.run_cli(doc, code=2)
        self.assertEqual(r.stdout, b"")


def t(dt):
    return datetime.strptime(dt, "%Y-%m-%dT%H:%M:%SZ")


class ValidationFeatureTest(unittest.TestCase):
    """Fix round 1 (1): training-time features are as-of each validation tip."""

    def test_later_train_results_do_not_change_earlier_validation_predictions(self):
        for seed in range(3):
            doc = make_doc(seed)
            params = fc(doc)["params"]
            base = me.validation_forecasts(doc, params)
            train = sorted((g for g in doc["games"] if g["season"] == "2024"), key=lambda g: g["tip_utc"])
            pivot = train[20]
            d = copy.deepcopy(doc)
            rng = random.Random(seed)
            for g in d["games"]:
                if g["season"] == "2024" and g["tip_utc"] > pivot["tip_utc"]:
                    g["result_revisions"][0]["home_score"] = rng.randint(100, 160)
                    g["result_revisions"][0]["away_score"] = rng.randint(10, 50)
                    g["result_revisions"].append({"revision_id": "z", "available_utc": "2025-09-01T00:00:00Z",
                                                  "home_score": 150, "away_score": 20})
            got = me.validation_forecasts(d, params)
            for g in train:
                if g["tip_utc"] <= pivot["tip_utc"]:
                    self.assertEqual(base[g["game_id"]], got[g["game_id"]], g["game_id"])
            self.assertNotEqual(base[train[30]["game_id"]], got[train[30]["game_id"]])

    def test_validation_site_edge_is_asof_not_full_train_mean(self):
        doc = make_doc(3)
        v = me.validation_forecasts(doc, fc(doc)["params"])
        train = sorted((g for g in doc["games"] if g["season"] == "2024"), key=lambda g: g["tip_utc"])
        self.assertEqual(v[train[0]["game_id"]]["site_edge"], 0.0)
        for g in train[1:12]:
            ms = []
            for h in train:
                if h["tip_utc"] >= g["tip_utc"] or h["neutral"]:
                    continue
                rev = [r for r in h["result_revisions"] if r["available_utc"] < g["tip_utc"]]
                if rev:
                    r = max(rev, key=lambda r: r["available_utc"])
                    ms.append(r["home_score"] - r["away_score"])
            want = 0.0 if g["neutral"] else (sum(ms) / len(ms) if ms else 0.0)
            self.assertAlmostEqual(v[g["game_id"]]["site_edge"], want, places=6, msg=g["game_id"])

    def test_calibration_predictions_are_independent_of_calibration_outcomes(self):
        doc = make_doc(4)
        baseline = me.validation_forecasts(doc)
        last_game = [g for g in doc["games"] if g["game_id"] in baseline][-1]
        last_game["result_revisions"][0]["home_score"] = 200
        self.assertEqual(me.validation_forecasts(doc), baseline)
        self.assertEqual(me.fit(me.normalize(doc))["elo"], me.fit(me.normalize(make_doc(4)))["elo"])

    def test_later_observations_do_not_change_report_at_earlier_cutoff(self):
        doc = make_doc(4)
        doc["split"]["scored_as_of_utc"] = doc["split"]["freeze_utc"]
        before = me.evaluate(doc)
        for row in doc["games"]:
            if row["season"] in doc["split"]["test_seasons"]:
                row["odds"] = []
                row["incumbent"] = []
        self.assertEqual(me.evaluate(doc), before)

    def test_probability_scale_fit_reports_chronological_basis(self):
        rep = me.evaluate(make_doc(4))
        f = rep["models"]["elo"]["probability"]["fit"]
        self.assertEqual(f["basis"], "later training block with hyperparameters frozen before the block")
        self.assertEqual(f["train_n"], 20)


class ExcludedSeasonTest(unittest.TestCase):
    """Fix round 1 (2): seasons outside the split cannot influence anything."""

    def extra(self, doc):
        d = copy.deepcopy(doc)
        proto = copy.deepcopy(d["games"][0])
        n = 0
        for season, base in (("2023", datetime(2023, 11, 1, 18)), ("2026", datetime(2025, 10, 5, 18)),
                             ("2027", datetime(2026, 1, 1, 18))):
            for i in range(6):
                g = copy.deepcopy(proto)
                tip = base + timedelta(hours=5 * i)
                g.update(game_id=f"x{season}-{i}", season=season, tip_utc=iso(tip), home="T0", away="T1",
                         schedule_observed_utc=iso(tip - timedelta(days=3)))
                g["result_revisions"] = [{"revision_id": "r", "available_utc": iso(tip + timedelta(hours=2)),
                                          "home_score": 200, "away_score": 20, "box": {"possessions": 60.0}}]
                g["odds"] = [{"observed_utc": iso(tip - timedelta(minutes=5)), "source": "synthetic-book",
                              "home_margin_line": 50.5}]
                g["incumbent"] = []
                d["games"].append(g)
                n += 1
        return d, n

    def test_no_influence_on_fit_predictions_report_or_history(self):
        for seed in range(3):
            doc = make_doc(seed)
            d, n = self.extra(doc)
            self.assertEqual(fc(doc), fc(d))
            self.assertEqual(me.validation_forecasts(doc, fc(doc)["params"]),
                             me.validation_forecasts(d, fc(doc)["params"]))
            a, b = me.evaluate(doc), me.evaluate(d)
            self.assertEqual(b["exclusions"]["season_not_in_split"], n)
            self.assertEqual(a["exclusions"]["season_not_in_split"], 0)
            b["exclusions"]["season_not_in_split"] = 0
            self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))


class MarketSourceTest(unittest.TestCase):
    """Fix round 1 (3): one declared source; spread-only market has no probability."""

    def test_undeclared_source_makes_market_unsupported(self):
        doc = make_doc(5)
        del doc["split"]["market_source"]
        rep = me.evaluate(doc)
        self.assertEqual(rep["models"]["market"]["state"], "unsupported")
        self.assertEqual(rep["models"]["market"]["reason"], "no_declared_market_source")
        self.assertEqual(rep["models"]["zero"]["ats"]["state"], "unsupported")
        self.assertEqual(rep["eligible"]["n"], 30)

    def test_only_declared_source_is_used(self):
        doc = make_doc(5)
        g = game(doc, "2025-003")
        tip = t(g["tip_utc"])
        g["odds"] = [{"observed_utc": iso(tip - timedelta(minutes=30)), "source": "synthetic-book", "home_margin_line": 4.5},
                     {"observed_utc": iso(tip - timedelta(minutes=2)), "source": "other-book", "home_margin_line": -9.5}]
        self.assertEqual(me.close_quotes(doc)["2025-003"]["line"], 4.5)
        g["odds"] = g["odds"][1:]
        self.assertIsNone(me.close_quotes(doc)["2025-003"]["line"])
        self.assertEqual(me.evaluate(doc)["exclusions"]["no_close_line"], 1)

    def test_same_timestamp_different_sources_allowed_same_source_rejected(self):
        doc = make_doc(5, 10, 8)
        g = game(doc, "2025-003")
        o = g["odds"][0]
        g["odds"].append(dict(o, source="other-book"))
        me.evaluate(doc)
        g["odds"].append(dict(o))
        with self.assertRaises(me.ValidationError):
            me.evaluate(doc)

    def test_market_probability_and_ats_unavailable_not_model_derived(self):
        rep = me.evaluate(make_doc(5))
        m = rep["models"]["market"]
        self.assertEqual(m["probability"]["state"], "unavailable")
        self.assertIn("moneyline", m["probability"]["reason"])
        for k in ("brier", "calibration", "fit", "ece"):
            self.assertNotIn(k, m["probability"])
        self.assertEqual(m["ats"]["state"], "unsupported")
        self.assertEqual(m["metrics"]["n"], rep["eligible"]["n"])  # spread MAE is still measured


class ForecastApiTest(unittest.TestCase):
    """Fix round 1 (4): explicit retrospective flag, tip cutoff, closing quote evaluation-only."""

    def test_requires_explicit_retrospective_only_true(self):
        doc = make_doc(6, 10, 8)
        with self.assertRaises(TypeError):
            me.forecasts(doc)
        with self.assertRaises(me.ValidationError):
            me.forecasts(doc, retrospective_only=False)

    def test_output_labels_cutoff_and_omits_closing_quote(self):
        doc = make_doc(6, 10, 8)
        out = fc(doc)
        self.assertIs(out["retrospective_only"], True)
        self.assertEqual(out["data_label"], "synthetic")
        for gid, row in out["games"].items():
            self.assertEqual(row["cutoff_utc"], game(doc, gid)["tip_utc"])
            self.assertNotIn("market", row)
        self.assertIn("2025-000", me.close_quotes(doc))
        self.assertEqual(set(me.close_quotes(doc)["2025-000"]), {"line", "status"})


class MalformedInputTest(unittest.TestCase):
    """Fix round 1 (5): malformed collections and out-of-range values raise ValidationError only."""

    def expect(self, mutate):
        doc = make_doc(3, 10, 8)
        mutate(doc)
        with self.assertRaises(me.ValidationError):
            me.evaluate(doc)

    def test_malformed_collections(self):
        for bad in (None, {}, [None], "x", 5, [1], [[]], [{}] if False else [7]):
            for key in ("result_revisions", "odds", "incumbent"):
                self.expect(lambda d, b=bad, k=key: d["games"][12].__setitem__(k, copy.deepcopy(b)))
            self.expect(lambda d, b=bad: d.__setitem__("games", b))
        for bad in (None, {}, "x", [None], [3], []):
            self.expect(lambda d, b=bad: d["split"].__setitem__("train_seasons", b))
            self.expect(lambda d, b=bad: d["split"].__setitem__("test_seasons", b))
        for bad in (None, [], "x", 3):
            self.expect(lambda d, b=bad: d["games"][12]["result_revisions"][0].__setitem__("box", b))
        self.expect(lambda d: d.__setitem__("split", None))
        self.expect(lambda d: d.__setitem__("split", []))
        self.expect(lambda d: d["split"].__setitem__("market_source", " "))
        self.expect(lambda d: d["split"].__setitem__("market_source", 3))

    def test_extreme_and_nonfinite_values(self):
        inf, nan = float("inf"), float("nan")
        rev = lambda d: d["games"][12]["result_revisions"][0]
        odd = lambda d: d["games"][12]["odds"][0]
        inc = lambda d: d["games"][12]["incumbent"][0]
        for v in (10 ** 12, 1e400, inf, 401, -1, 2.5, "9", None):
            self.expect(lambda d, v=v: rev(d).__setitem__("home_score", v))
        for v in (0, -3.0, 1e308, inf, nan, 5000.0, "x", True):
            self.expect(lambda d, v=v: rev(d).__setitem__("box", {"possessions": v}))
        for v in (1e308, -1e308, inf, nan, 101.0, -100.5, None, "4"):
            self.expect(lambda d, v=v: odd(d).__setitem__("home_margin_line", v))
        for v in (1e308, inf, nan, 201.0, None, True):
            self.expect(lambda d, v=v: inc(d).__setitem__("pred_margin", v))
        for v in (inf, nan, 0, -5, 10 ** 9, True, "90", None):
            self.expect(lambda d, v=v: d["split"].__setitem__("close_window_minutes", v))
        for v in (2 ** 70, 1.5, True, "1", None):
            self.expect(lambda d, v=v: d["split"].__setitem__("seed", v))
        self.expect(lambda d: d["games"][12].__setitem__("neutral", None))
        self.expect(lambda d: d["games"][12].__setitem__("season", None))
        self.expect(lambda d: d["games"][12]["result_revisions"][0].__setitem__("revision_id", 5))


class ExactCutoffPastInvarianceTest(unittest.TestCase):
    def test_exact_cutoff_corrections_never_change_that_or_earlier_forecasts(self):
        for seed in range(3):
            doc = make_doc(seed)
            base = fc(doc)
            ordered = sorted((g for g in doc["games"] if g["season"] == "2025"), key=lambda g: g["tip_utc"])
            for target in (ordered[3], ordered[11], ordered[24]):
                d = copy.deepcopy(doc)
                for g in d["games"]:
                    if g["tip_utc"] < target["tip_utc"]:
                        g["result_revisions"].append({"revision_id": "exact", "available_utc": target["tip_utc"],
                                                      "home_score": 140, "away_score": 31})
                got = fc(d)
                for g in ordered:
                    if g["tip_utc"] <= target["tip_utc"]:
                        self.assertEqual(base["games"][g["game_id"]], got["games"][g["game_id"]],
                                         f"{seed} {target['game_id']} {g['game_id']}")
                self.assertEqual(base["params"], got["params"])
                # one second earlier is visible, so the guard is not vacuous
                for g in d["games"]:
                    for r in g["result_revisions"]:
                        if r["revision_id"] == "exact":
                            r["available_utc"] = iso(t(target["tip_utc"]) - timedelta(seconds=1))
                if target is ordered[24]:
                    self.assertNotEqual(base["games"][target["game_id"]]["elo"],
                                        fc(d)["games"][target["game_id"]]["elo"])



class CliNaNTest(unittest.TestCase):
    def test_nan_literal_rejected_with_exit_2(self):
        txt = json.dumps(make_doc(16, 10, 8)).replace('"home_margin_line": ', '"home_margin_line": NaN, "x": ', 1)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "in.json"
            p.write_text(txt)
            r = subprocess.run([sys.executable, "-B", "market_eval.py", str(p)], cwd=ROOT, capture_output=True)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, b"")


class GoldenTest(unittest.TestCase):
    GOLDEN_SHA256 = "c007bfce9eea02569fc2bd18162bb9894823e8904122b4984bd6ab44f3b0f32e"
    GOLDEN_HEADLINE = {'zero': 10.666667, 'site_edge': 9.796875, 'incumbent': 7.058333, 'elo': 7.830558, 'efficiency': 6.82306, 'market': 7.236111}

    def test_golden_report_digest(self):
        rep = me.evaluate(make_doc(2024, 50, 36))
        blob = json.dumps(rep, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(blob).hexdigest(), self.GOLDEN_SHA256)
        for model, mae in self.GOLDEN_HEADLINE.items():
            self.assertEqual(rep["models"][model]["metrics"]["mae"], mae)

    def test_larger_golden_report_digest(self):
        rep = me.evaluate(make_doc(2024, 100, 60))
        blob = json.dumps(rep, sort_keys=True, separators=(",", ":")).encode()
        expected = "2329bcf0964e7cf59e14f112660175428dd86d60332deb3ebefbd91e4a5895aa"
        self.assertEqual(hashlib.sha256(blob).hexdigest(), expected)


if __name__ == "__main__":
    unittest.main()

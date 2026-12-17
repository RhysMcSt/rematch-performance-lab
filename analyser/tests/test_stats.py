"""Tests for stats.py (the numbers only, no window)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import storage as st  # noqa: E402
from stats import compute_stats  # noqa: E402

SETTINGS = st.load_settings(st.Path("does-not-exist.json"))


def clip(*plays):
    a = st.Analysis(st.VideoInfo("c.mp4", 60, 1000))
    a.plays = list(plays)
    return a


class TestStats(unittest.TestCase):
    def test_done_criteria_single_dot_goal(self):
        a = clip(st.Play(100, 160, "Missile", "Dot", outcome="Goal", finisher="Rhys",
                         players=["Rhys"]))
        s = compute_stats([a], SETTINGS)
        dot = next(r for r in s["missile"] if r["spot"] == "Dot")
        self.assertEqual((dot["attempts"], dot["goals"]), (1, 1))
        self.assertEqual(dot["conversion"], 100.0)
        d = next(r for r in s["missile"] if r["spot"] == "D")
        self.assertEqual(d["attempts"], 0)
        self.assertIsNone(d["conversion"])

    def test_tiki_taka(self):
        a = clip(st.Play(0, 10, "Tiki-taka", passes=4, outcome="Goal"),
                 st.Play(20, 30, "Tiki-taka", passes=8, outcome="Shot saved"),
                 st.Play(40, 50, "Tiki-taka", passes=6, outcome="Intercepted"),
                 st.Play(60, 70, "Tiki-taka", passes=2, outcome="Lost possession"))
        t = compute_stats([a], SETTINGS)["tiki"]
        self.assertEqual(t["sequences"], 4)
        self.assertEqual(t["avg_passes"], 5.0)
        self.assertEqual(t["shot_pct"], 50.0)
        self.assertEqual(t["goal_pct"], 25.0)

    def test_players_outcomes_triggers_across_clips(self):
        a = clip(st.Play(0, 1, "Missile", "D", "High ball from CDM", ["Rhys", "JC"], 1, "Goal", "JC"),
                 st.Play(2, 3, "Missile", "Inner", "high  ball from cdm", ["Rhys"], 1, "Shot blocked", "Rhys"))
        b = clip(st.Play(0, 1, "Counter", "", "turnover", ["Figure"], 3, "", "Figure"),
                 st.Play(5, 6, "Missile", "D", "High ball from CDM", ["Jenson"], 1, "Foul", ""))
        s = compute_stats([a, b], SETTINGS)
        self.assertEqual((s["clips"], s["plays"]), (2, 4))
        p = {r["player"]: r for r in s["players"]}
        self.assertEqual((p["Rhys"]["involved"], p["Rhys"]["finishes"], p["Rhys"]["goals"]), (2, 1, 0))
        self.assertEqual((p["JC"]["goals"], p["JC"]["missile_goals"]), (1, 1))
        self.assertEqual(s["outcomes"]["table"]["Missile"]["Goal"], 1)
        self.assertEqual(s["outcomes"]["table"]["Counter"]["(no outcome)"], 1)
        top = s["triggers"][0]
        self.assertEqual((top["count"], top["goals"]), (3, 1))  # grouped ignoring case/spaces
        self.assertEqual(s["missile_total"]["attempts"], 3)

    def test_custom_outcomes_and_shots(self):
        settings = st.normalise_settings({**SETTINGS, "outcomes": ["Goal", "Woodwork", "Cleared"],
                                          "shot_outcomes": ["Woodwork"]})
        a = clip(st.Play(0, 1, "Tiki-taka", passes=3, outcome="Woodwork"),
                 st.Play(2, 3, "Tiki-taka", passes=5, outcome="Cleared"),
                 st.Play(4, 5, "Tiki-taka", passes=1, outcome="Old removed outcome"),
                 st.Play(6, 7, "Tiki-taka", passes=2, outcome="Goal"))
        s = compute_stats([a], settings)
        self.assertEqual(s["tiki"]["shot_pct"], 50.0)            # Woodwork + Goal
        self.assertEqual(s["tiki"]["goal_pct"], 25.0)
        cols = s["outcomes"]["columns"]
        self.assertEqual(cols, ["Goal", "Woodwork", "Cleared", "Old removed outcome", "(no outcome)"])

    def test_empty(self):
        s = compute_stats([], SETTINGS)
        self.assertEqual(s["plays"], 0)
        self.assertIsNone(s["tiki"]["avg_passes"])


if __name__ == "__main__":
    unittest.main()

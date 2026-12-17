"""Tests for storage.py: saving/loading, settings and CSV export."""

import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import storage as st  # noqa: E402


def sample_analysis() -> st.Analysis:
    a = st.Analysis(st.VideoInfo("match1.mp4", 60.0, 600, 1920, 1080))
    a.plays.append(st.Play(100, 160, "Missile", "Dot", "high ball from CDM",
                           ["Rhys", "Jenson"], 1, "Goal", "Rhys", True, "near post, \"clean\"\nnew line"))
    a.plays.append(st.Play(20, 80, "Tiki-taka", "", "", ["Figure", "JC"], 6, "Shot saved", "JC"))
    a.bookmarks.append(st.Bookmark(130, "first touch"))
    d = st.Diagram(130)
    d.markers.append(st.Marker("ours", 0.8, 0.5, "R", "Rhys"))
    d.markers.append(st.Marker("ball", 0.85, 0.5))
    d.arrows.append(st.Arrow("pass", 0.5, 0.5, 0.8, 0.5, "ours"))
    a.diagrams[130] = d
    return a


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_format_time(self):
        self.assertEqual(st.format_time(0), "00:00.000")
        self.assertEqual(st.format_time(83.5), "01:23.500")
        self.assertEqual(st.format_time(123 / 60), "00:02.050")

    def test_initials(self):
        self.assertEqual(st.initials_for(["Rhys", "Jenson", "Gstebbs", "Figure", "JC"]),
                         {"Rhys": "R", "Jenson": "J", "Gstebbs": "G", "Figure": "F", "JC": "JC"})
        self.assertEqual(st.initials_for(["JC", "Jensen", "Rhys", "Scott", "Pichon"]),
                         {"JC": "JC", "Jensen": "J", "Rhys": "R", "Scott": "S", "Pichon": "P"})
        self.assertEqual(st.initials_for(["Jack", "Joe"]), {"Jack": "Ja", "Joe": "Jo"})

    def test_analysis_path(self):
        self.assertEqual(st.analysis_path_for("/x/clip 1.mp4").name, "clip 1.analysis.json")

    def test_round_trip(self):
        a = sample_analysis()
        path = self.tmp / "match1.analysis.json"
        st.save_analysis(a, path)
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], st.SCHEMA_VERSION)
        self.assertEqual(raw["plays"][0]["start_frame"], 20)  # saved in time order
        self.assertAlmostEqual(raw["plays"][1]["start_time_s"], 100 / 60, places=3)
        b = st.load_analysis(path)
        self.assertEqual(len(b.plays), 2)
        missile = [p for p in b.plays if p.play_type == "Missile"][0]
        self.assertEqual(missile.missile_spot, "Dot")
        self.assertEqual(missile.players, ["Rhys", "Jenson"])
        self.assertTrue(missile.under_pressure)
        self.assertEqual(b.bookmarks[0].label, "first touch")
        self.assertEqual(len(b.diagrams[130].markers), 2)
        self.assertEqual(b.diagrams[130].arrows[0].kind, "pass")
        self.assertEqual(b.video.fps, 60.0)

    def test_unknown_keys_survive(self):
        a = sample_analysis()
        path = self.tmp / "m.analysis.json"
        st.save_analysis(a, path)
        raw = json.loads(path.read_text())
        raw["tracking"] = {"stage": 2}
        raw["plays"][0]["future_field"] = 1
        path.write_text(json.dumps(raw))
        b = st.load_analysis(path)
        st.save_analysis(b)
        self.assertEqual(json.loads(path.read_text())["tracking"], {"stage": 2})

    def test_copy_diagram_new_ids(self):
        d = sample_analysis().diagrams[130]
        c = d.copy_to(200)
        self.assertEqual(c.frame, 200)
        self.assertEqual(len(c.markers), 2)
        self.assertNotEqual(c.markers[0].id, d.markers[0].id)
        c.markers[0].x = 0.1
        self.assertEqual(d.markers[0].x, 0.8)

    def test_previous_next_diagram(self):
        a = sample_analysis()
        a.diagrams[300] = st.Diagram(300)
        self.assertIsNone(a.previous_diagram(130))
        self.assertEqual(a.previous_diagram(250).frame, 130)
        self.assertEqual(a.next_diagram(130).frame, 300)

    def test_settings_defaults_and_required_types(self):
        path = self.tmp / "settings.json"
        path.write_text(json.dumps({"roster": ["A", " ", "a", "B"], "play_types": ["Other"]}))
        s = st.load_settings(path)
        self.assertEqual(s["roster"], ["A", "B"])
        self.assertIn("Missile", s["play_types"])
        self.assertIn("Tiki-taka", s["play_types"])
        self.assertEqual(s["missile_spots"], ["Dot", "D", "Inner"])
        self.assertEqual(st.load_settings(self.tmp / "missing.json")["roster"],
                         ["JC", "Jensen", "Rhys", "Scott", "Pichon"])

    def test_csv(self):
        a = sample_analysis()
        out = self.tmp / "plays.csv"
        n = st.export_csv([a, a], out)
        self.assertEqual(n, 4)
        raw = out.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))  # BOM so Excel reads UTF-8
        with open(out, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(list(rows[0].keys()), st.CSV_COLUMNS)
        missile = rows[1]
        self.assertEqual(missile["clip"], "match1")
        self.assertEqual(missile["missile_spot"], "Dot")
        self.assertEqual(missile["start_time"], "00:01.667")
        self.assertEqual(missile["goal"], "Yes")
        self.assertEqual(missile["players"], "Rhys; Jenson")
        self.assertEqual(missile["notes"], 'near post, "clean"\nnew line')

    def test_outcomes_settings(self):
        s = st.load_settings(self.tmp / "none.json")
        self.assertNotIn("Foul", s["outcomes"])
        self.assertIn("Goal", s["outcomes"])
        text = st.outcomes_to_text(s)
        self.assertIn("Goal [shot]", text.splitlines())
        self.assertIn("Intercepted", text.splitlines())
        # round trip, with Goal missing and a shot flag typed in different case
        outs, shots = st.outcomes_from_text("Cleared\nWoodwork [SHOT]\n\nKeeper claim [shot]")
        self.assertEqual(outs, ["Cleared", "Woodwork", "Keeper claim"])
        s2 = st.normalise_settings({"roster": ["A"], "play_types": [], "missile_spots": [],
                                    "bookmark_labels": [], "outcomes": outs,
                                    "shot_outcomes": shots + ["Not an outcome"]})
        self.assertEqual(s2["outcomes"][0], "Goal")              # Goal is always kept, first
        self.assertEqual(s2["shot_outcomes"], ["Goal", "Woodwork", "Keeper claim"])

    def test_csv_uses_settings_shots(self):
        a = st.Analysis(st.VideoInfo("c.mp4", 60.0, 100))
        a.plays = [st.Play(0, 10, "Missile", "Dot", outcome="Woodwork"),
                   st.Play(20, 30, "Missile", "Dot", outcome="Cleared")]
        rows = st.play_rows(a, {"shot_outcomes": ["Woodwork"]})
        self.assertEqual([r["ended_in_shot"] for r in rows], ["Yes", "No"])

    def test_annotations_round_trip(self):
        a = sample_analysis()
        a.annotations = [st.Annotation("arrow", 100, 0.2, 0.3, 0.6, 0.5, hold=30),
                         st.Annotation("ring", 120, 0.5, 0.5)]
        path = self.tmp / "m.analysis.json"
        st.save_analysis(a, path)
        b = st.load_analysis(path)
        self.assertEqual([(x.kind, x.frame, x.hold) for x in b.annotations],
                         [("arrow", 100, 30), ("ring", 120, 45)])
        self.assertAlmostEqual(b.annotations[0].x2, 0.6)
        self.assertTrue(b.annotations[0].visible_at(100) and b.annotations[0].visible_at(129))
        self.assertFalse(b.annotations[0].visible_at(130) or b.annotations[0].visible_at(99))
        old = json.loads(path.read_text())
        del old["annotations"]                      # files saved before this feature still load
        path.write_text(json.dumps(old))
        self.assertEqual(st.load_analysis(path).annotations, [])

    def test_load_folder_skips_broken(self):
        st.save_analysis(sample_analysis(), self.tmp / "a.analysis.json")
        sub = self.tmp / "sub"
        sub.mkdir()
        st.save_analysis(sample_analysis(), sub / "b.analysis.json")
        (self.tmp / "c.analysis.json").write_text("{not json")
        analyses, errors = st.load_folder(self.tmp)
        self.assertEqual(len(analyses), 2)
        self.assertEqual(len(errors), 1)


if __name__ == "__main__":
    unittest.main()

"""Offline checks for the data pipeline and published records."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_site_data import split_flags, write_dated_json
from fetch_councilors import parse_as_of
from merge_summaries import validate_question


class VotingTests(unittest.TestCase):
    def test_unconfirmed_and_confirmed_without_dissent(self):
        session = {"id": "test", "bills": [{"title": "条例案"}]}
        self.assertEqual(split_flags(session, {}), [None])
        self.assertEqual(split_flags(session, {"split_titles": []}), [False])

    def test_ambiguous_or_missing_titles_fail(self):
        session = {
            "id": "test", "dayori_url": "example.pdf", "dayori_issue": "第1号",
            "bills": [{"title": "委員の任命"}, {"title": "委員の任命"}],
        }
        for title in ("委員の任命", "不明な議案"):
            with self.subTest(title=title), self.assertRaises(ValueError):
                split_flags(session, {"split_titles": [title]})

    def test_published_votes(self):
        data = json.loads((ROOT / "site/data/votes.json").read_text(encoding="utf-8"))
        sessions = {s["id"]: s["bills"] for s in data["sessions"]}
        self.assertEqual(len(sessions), data["total_sessions"])
        for key, count in (("r8_teireikai4", 29), ("r8_rinjikai1", 6), ("r5_rinjikai1", 4)):
            self.assertEqual(len(sessions[key]), count)
        bills = [b for group in sessions.values() for b in group]
        self.assertEqual(len(bills), data["total_bills"])
        self.assertEqual(len({b["id"] for b in bills}), len(bills))
        self.assertEqual(sum(b["is_split"] is True for b in bills), data["total_split"])
        for b in bills:
            if b["number"].startswith("発議第"):
                self.assertEqual(b["category"], "議員発議")
        appointments = [b for b in sessions["r7_teireikai1"] if "農業委員会の委員の任命" in b["title"]]
        self.assertEqual(len(appointments), 26)
        self.assertTrue(all(b["is_split"] is False for b in appointments))


class MetadataTests(unittest.TestCase):
    def test_date_tracks_content_changes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "votes.json"
            write_dated_json(path, {"updated_at": "2026-12-23", "total_bills": 485})
            write_dated_json(path, {"updated_at": "2026-12-24", "total_bills": 485})
            self.assertEqual(json.loads(path.read_text())["updated_at"], "2026-12-23")
            write_dated_json(path, {"updated_at": "2026-12-26", "total_bills": 524})
            self.assertEqual(json.loads(path.read_text())["updated_at"], "2026-12-26")

    def test_official_date_is_required(self):
        self.assertEqual(parse_as_of("<p>令和８年 11月13日現在</p>"), "2026-11-13")
        with self.assertRaises(ValueError):
            parse_as_of("<p>任期 令和9年4月30日まで</p>")

    def test_question_metadata(self):
        ref = {
            "meeting_title": "令和 8年第3回定例会（第5号 9月17日）",
            "date": "2026-09-17", "questioner": "議員", "source_url": "https://example.org",
        }
        question = {
            "id": "q1", "meeting": "令和8年第3回定例会（第5号）", "date": ref["date"],
            "councilor": ref["questioner"], "source_url": ref["source_url"],
            "topics": [{"item_number": 1, "title": "除雪", "themes": ["snow"],
                        "question_points": ["質問"], "city_answer_points": ["答弁"]}],
        }
        canonical = {"q1": ref}
        self.assertEqual(validate_question(question, {"snow"}, canonical)[0], [])
        for key in ("id", "date", "meeting", "councilor", "source_url"):
            wrong = "2026-09-18" if key == "date" else "誤記"
            with self.subTest(field=key):
                errors, _ = validate_question({**question, key: wrong}, {"snow"}, canonical)
                self.assertTrue(errors)

    def test_merge_rejects_missing_and_duplicate_ids_before_writing(self):
        with TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            output = Path(tmp) / "out.json"
            command = [sys.executable, str(ROOT / "scripts/merge_summaries.py"), "--out", str(output)]
            for entries, message in (([], "Missing summaries"), ([{"id": "q"}] * 2, "duplicate question ID")):
                (inbox / "test.json").write_text(json.dumps(entries), encoding="utf-8")
                result = subprocess.run(command + ["--inbox", str(inbox)], cwd=ROOT, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message.encode(), result.stderr)
                self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()

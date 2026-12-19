"""Reject altered copies of the published measurements without changing the files."""

import csv
import runpy
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "static" / "data"
LOG = ROOT / "static" / "logs" / "llama-cpp-mixed-kv-cache-rtx-5060-ti-20260825.txt"
verifier = runpy.run_path(str(ROOT / "scripts" / "verify_results.py"))


class PromptChecks(unittest.TestCase):
    def setUp(self):
        self.log = LOG.read_text(encoding="utf-8")
        self.enterContext(redirect_stdout(StringIO()))

    def test_changed_prompt_sample(self):
        # Change the same sample in both lists so the median must be recomputed.
        original = "132.415,133.251,131.581"
        self.assertEqual(self.log.count(original), 2)
        changed = self.log.replace(original, "132.000,133.251,131.581")
        with self.assertRaisesRegex(ValueError, "reported median"):
            verifier["check_kv"](changed)

    def test_unexpected_scheduler_assignment(self):
        changed = self.log.replace("CUDA=0 CPU=280", "CUDA=1 CPU=279", 1)
        with self.assertRaisesRegex(ValueError, "scheduler counts"):
            verifier["check_kv"](changed)


class StreamingChecks(unittest.TestCase):
    def setUp(self):
        with (DATA / "hf-streaming-20261002.csv").open(encoding="utf-8", newline="") as f:
            self.rows = list(csv.DictReader(f))
        self.records = self.enterContext(ZipFile(DATA / "hf-streaming-20261002-records.zip"))
        self.enterContext(redirect_stdout(StringIO()))

    def expect_rejection(self, reason):
        with self.assertRaisesRegex(ValueError, reason):
            verifier["check_streaming"](self.rows, self.records)

    def test_missing_process(self):
        self.rows.pop()
        self.expect_rejection("incomplete process matrix")

    def test_duplicate_process_with_unchanged_row_count(self):
        self.rows[1] = self.rows[0]
        self.expect_rejection("duplicate")

    def test_wrong_ordered_digest(self):
        self.rows[0]["ordered_sha256"] = "0" * 64
        self.expect_rejection("probe mismatch")

    def test_aborted_bytes_counted_as_completed(self):
        # Keep the server total unchanged while misclassifying the aborted bytes.
        row = next(r for r in self.rows if int(r["aborted_get_body_written"] or 0) > 0)
        row["completed_get_body_bytes"] = row["server_body_written"]
        row["aborted_get_body_written"] = "0"
        self.expect_rejection("HTTP accounting mismatch")


class ToolkitChecks(unittest.TestCase):
    def test_source_mirror_matches_published_zip(self):
        mirror = ROOT / "experiments" / "hf-streaming-20261002"
        paths = {p.relative_to(mirror).as_posix(): p for p in mirror.rglob("*")
                 if p.is_file() and "__pycache__" not in p.parts}
        with ZipFile(DATA / "hf-streaming-toolkit-20261002.zip") as archive:
            self.assertCountEqual(archive.namelist(), paths.keys())
            for name, path in paths.items():
                with self.subTest(name=name):
                    self.assertEqual(archive.read(name), path.read_bytes())


if __name__ == "__main__":
    unittest.main()

"""Data and safety regression tests; no real meeting data required."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dashboard_data import (
    DashboardDataError, aligned_to_source, discover_analyses, discover_runs,
    estimated_cost, evidence_state, filter_findings, filter_segments, load_report,
    load_transcript, local_file, output_root, recorded_tokens, warnings_count,
)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def fixture(root):
    run = root / "sample" / "20261217_010000"
    analysis = run / "intelligence" / "general_claude_demo"
    raw = [{"id": 1, "start": 0.0, "end": 4.0, "text": "Review the pilot next week."},
           {"id": 2, "start": 4.0, "end": 9.0, "text": "We should discuss costs."}]
    f = {"id": "F0001", "category": "action", "status": "proposed",
         "statement": "Review the pilot.", "owner": "", "due": "next week",
         "evidence": [{"segment_id": 1, "quote": "Review the pilot next week.",
                       "start": 0.0, "end": 4.0, "speaker": "Speaker 1"}]}
    meta = {"provider": {"provider": "claude", "model": "claude-sonnet-5-5"},
            "profile": "general", "source": "speakers", "preview": False,
            "chunks_processed": 1, "chunks_total": 1, "current_execution_seconds": 12.0,
            "extraction_tokens_current_execution": {"input_tokens": 1000, "output_tokens": 400},
            "ranking_tokens_current_execution": {"input_tokens": 200, "output_tokens": 100},
            "validation_warnings": {"unsupported_owner": 1}}
    write(run / "transcript.json", {"segments": raw})
    enriched = [{**row, "speaker_status": "assigned", "speaker_name": "Speaker 1"} for row in raw]
    write(run / "diarization" / "transcript_speakers.json", {"segments": enriched})
    report = {"metadata": meta, "executive_summary_ids": [f["id"]], "findings": [f]}
    write(analysis / "meeting_intelligence.json", report)
    write(analysis / "correction_suggestions.json", [
        {"segment_id": 1, "original": "pilot", "replacement": "Pilot"}])
    (analysis / "meeting_intelligence.md").write_text("# Sample report", encoding="utf-8")
    return run, analysis, report


class DashboardDataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "output"
        self.run, self.analysis, self.report = fixture(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_and_override_root(self):
        with patch.dict(os.environ, {"MEETINGLENS_OUTPUT_DIR": str(self.root)}):
            self.assertEqual(output_root(Path("/unused")), self.root.resolve())

    def test_discovery_and_loading(self):
        self.assertEqual([r.path for r in discover_runs(self.root)], [self.run])
        self.assertEqual(discover_analyses(self.run, self.root)[0].path, self.analysis)
        self.assertEqual(load_report(self.analysis / "meeting_intelligence.json", self.root), self.report)

    def test_report_only_and_preview_discovery(self):
        (self.run / "transcript.json").unlink()
        self.report["metadata"]["preview"] = True
        write(self.analysis / "meeting_intelligence.json", self.report)
        self.assertEqual(len(discover_runs(self.root)), 1)
        self.assertIn("Preview", discover_analyses(self.run, self.root)[0].label)

    def test_invalid_report_rejected(self):
        self.report["executive_summary_ids"] = ["missing"]
        write(self.analysis / "meeting_intelligence.json", self.report)
        with self.assertRaises(DashboardDataError):
            load_report(self.analysis / "meeting_intelligence.json", self.root)

    def test_transcript_alignment_and_evidence(self):
        raw = load_transcript(self.run / "transcript.json", self.root)
        enriched = load_transcript(self.run / "diarization" / "transcript_speakers.json", self.root)
        self.assertTrue(aligned_to_source(raw, enriched))
        idx = {s["segment_id"]: s for s in raw}
        ev = self.report["findings"][0]["evidence"][0]
        self.assertEqual(evidence_state(ev, idx), "Exact text match")
        self.assertEqual(evidence_state({**ev, "quote": "invented"}, idx), "Quote mismatch")
        self.assertEqual(evidence_state({**ev, "start": 1}, idx), "Timestamp mismatch")
        self.assertEqual(evidence_state(ev, None), "Source unavailable")
        enriched[0]["raw_text"] = "altered"
        self.assertFalse(aligned_to_source(raw, enriched))

    def test_unassigned_speaker(self):
        path = self.run / "diarization" / "transcript_speakers.json"
        data = json.loads(path.read_text())
        data["segments"][0]["speaker_status"] = "ambiguous"
        write(path, data)
        self.assertEqual(load_transcript(path, self.root)[0]["speaker"], "UNKNOWN")

    def test_filters(self):
        items = self.report["findings"]
        self.assertEqual(filter_findings(items, query="pilot next", categories=["action"]), items)
        self.assertEqual(filter_findings(items, query="missing"), [])
        self.assertEqual(filter_findings(items, statuses=["agreed"]), [])
        self.assertEqual(filter_findings(items, speakers=["Speaker 1"]), items)
        raw = load_transcript(self.run / "transcript.json", self.root)
        self.assertEqual(len(filter_segments(raw, "COSTS")), 1)

    def test_execution_metrics(self):
        meta = self.report["metadata"]
        self.assertEqual(recorded_tokens(meta), {"input_tokens": 1200, "output_tokens": 500})
        self.assertAlmostEqual(estimated_cost(meta, 2, 10), 0.0074)
        self.assertEqual(warnings_count(meta), 1)
        self.assertIsNone(estimated_cost({}, 2, 10))

    def test_scope_and_missing_file(self):
        outside = Path(self.tmp.name) / "secret.json"
        write(outside, {"secret": "not in output"})
        self.assertFalse(local_file(outside, self.root))
        self.assertFalse(local_file(self.root / "missing.json", self.root))


if __name__ == "__main__":
    unittest.main()

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from speaker_alignment import align_segments


class TestSpeakerAlignment(unittest.TestCase):
    def setUp(self):
        self.segments = [{"id": 1, "start": 0, "end": 10, "text": "Test"}]

    def test_single_speaker(self):
        result = align_segments(self.segments, [{"start": 0, "end": 10, "speaker": "SPEAKER_00"}])
        self.assertEqual(result[0]["speaker"], "SPEAKER_00")
        self.assertEqual(result[0]["speaker_overlap_ratio"], 1.0)
        self.assertEqual(result[0]["text"], "Test")
        self.assertNotIn("speaker", self.segments[0])

    def test_no_overlap(self):
        result = align_segments(self.segments, [])
        self.assertEqual(result[0]["speaker_status"], "no_overlap")

    def test_ambiguous(self):
        turns = [{"start": 0, "end": 5, "speaker": "A"}, {"start": 5, "end": 10, "speaker": "B"}]
        self.assertEqual(align_segments(self.segments, turns)[0]["speaker"], "UNKNOWN")

    def test_overlap_and_mapping(self):
        turns = [{"start": 0, "end": 8, "speaker": "A"}, {"start": 2, "end": 9, "speaker": "A"}, {"start": 8, "end": 10, "speaker": "B"}]
        result = align_segments(self.segments, turns, {"A": "Verified participant"})[0]
        self.assertEqual(result["speaker_overlap_ratio"], 0.9)
        self.assertEqual(result["speaker_name"], "Verified participant")

    def test_unknown_mapping(self):
        with self.assertRaises(ValueError):
            align_segments(self.segments, [], {"A": "Name"})

    def test_zero_duration(self):
        result = align_segments([{"start": 1, "end": 1, "text": ""}], [])
        self.assertEqual(result[0]["speaker"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()

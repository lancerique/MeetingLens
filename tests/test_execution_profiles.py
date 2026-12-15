
import sys
import unittest

from pathlib import Path
from dataclasses import FrozenInstanceError

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[1] / "src"
    )
)

from execution_profiles import resolve_profile


class TestExecutionProfiles(unittest.TestCase):

    def test_fast_profile(self):

        profile = resolve_profile("fast")

        self.assertEqual(profile.model, "small")
        self.assertEqual(profile.beam_size, 1)

    def test_balanced_profile(self):

        profile = resolve_profile("balanced")

        self.assertEqual(profile.model, "medium")
        self.assertEqual(profile.beam_size, 5)

    def test_high_accuracy_profile(self):

        profile = resolve_profile("high-accuracy")

        self.assertEqual(profile.model, "large-v3")
        self.assertEqual(profile.beam_size, 5)

    def test_model_override(self):

        profile = resolve_profile(
            "fast",
            model_override="tiny"
        )

        self.assertEqual(profile.model, "tiny")
        self.assertEqual(profile.beam_size, 1)

    def test_invalid_profile(self):

        with self.assertRaises(ValueError):
            resolve_profile("invalid")

    def test_invalid_model(self):

        with self.assertRaises(ValueError):
            resolve_profile("balanced", "invalid")

    def test_profile_immutability(self):

        profile = resolve_profile("balanced")

        with self.assertRaises(FrozenInstanceError):
            profile.model = "tiny"

    def test_override_does_not_change_default(self):

        resolve_profile("balanced", "tiny")

        profile = resolve_profile("balanced")

        self.assertEqual(profile.model, "medium")


if __name__ == "__main__":
    unittest.main()

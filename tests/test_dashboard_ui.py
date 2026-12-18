"""Streamlit integration smoke tests using a synthetic meeting."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

from test_dashboard_data import fixture, write


class DashboardUITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "output"
        self.run, self.analysis, self.report = fixture(self.root)
        self.env = patch.dict(os.environ, {"MEETINGLENS_OUTPUT_DIR": str(self.root)})
        self.env.start()
        self.app = AppTest.from_file(str(HERE.parent / "src" / "dashboard.py"), default_timeout=20)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def assert_healthy(self):
        self.assertEqual(len(self.app.exception), 0, [e.message for e in self.app.exception])

    def test_all_pages(self):
        self.app.run()
        self.assert_healthy()
        self.assertIn("Executive overview", [h.value for h in self.app.header])
        overview_metrics = {m.label: m.value for m in self.app.metric}
        self.assertEqual(overview_metrics["Findings"], "1")
        for page, header in [
            ("Findings", "Explore findings"),
            ("Actions & commitments", "Actions & commitments"),
            ("Transcript", "Transcript"),
            ("Corrections", "Correction suggestions"),
            ("Exports", "Exports"),
        ]:
            self.app.radio[0].set_value(page).run()
            self.assert_healthy()
            self.assertIn(header, [h.value for h in self.app.header])

    def test_search_and_preview(self):
        self.report["metadata"]["preview"] = True
        write(self.analysis / "meeting_intelligence.json", self.report)
        self.app.run()
        self.assert_healthy()
        self.assertTrue(any("Partial preview" in w.value for w in self.app.warning))
        self.app.radio[0].set_value("Findings").run()
        self.app.text_input(key="findings_query").set_value("missing term").run()
        self.assert_healthy()
        self.assertTrue(any("No findings match" in i.value for i in self.app.info))

    def test_empty_workspace(self):
        with patch.dict(os.environ, {"MEETINGLENS_OUTPUT_DIR": str(self.root / "not-found")}):
            self.app.run()
        self.assert_healthy()
        self.assertTrue(any("No completed runs" in i.value for i in self.app.info))


if __name__ == "__main__":
    unittest.main()

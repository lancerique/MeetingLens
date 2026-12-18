"""Streamlit integration tests against synthetic data and stub engine CLIs."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))
from test_dashboard_data import fixture
from test_workbench_jobs import wait_for
from workbench_jobs import TERMINAL, jobs_root


class WorkbenchUITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name)
        self.src = self.project / "src"
        self.src.mkdir()
        for filename in ("dashboard.py", "dashboard_data.py", "workbench_jobs.py", "workbench_ui.py"):
            shutil.copy2(HERE.parent / "src" / filename, self.src / filename)
        for filename in ("main.py", "diarize.py", "intelligence.py"):
            (self.src / filename).write_text("print('Synthetic CLI completed', flush=True)\n")
        self.output = self.project / "data" / "output"
        self.run, self.analysis, _ = fixture(self.output)
        inputs = self.project / "data" / "input"
        inputs.mkdir(parents=True)
        (inputs / "sample.mp3").write_bytes(b"synthetic")
        self.env = patch.dict(os.environ, {"MEETINGLENS_OUTPUT_DIR": str(self.output),
                                          "MEETINGLENS_ENGINE_PYTHON": sys.executable,
                                          "ANTHROPIC_API_KEY": ""})
        self.env.start()
        self.app = AppTest.from_file(str(self.src / "dashboard.py"), default_timeout=20)
        self.app.run()
        self.app.selectbox(key="app_mode").set_value("Processing workbench").run()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def healthy(self):
        self.assertEqual(len(self.app.exception), 0, [e.message for e in self.app.exception])

    def test_stage_navigation(self):
        self.healthy()
        self.assertIn("Transcribe a recording", [h.value for h in self.app.subheader])
        self.assertFalse(self.app.button(key="wb_start").disabled)
        self.app.radio(key="wb_phase").set_value("Diarization").run()
        self.healthy()
        self.assertIn("Assign speaker labels", [h.value for h in self.app.subheader])
        self.app.radio(key="wb_phase").set_value("Intelligence").run()
        self.healthy()
        self.assertIn("Generate meeting intelligence", [h.value for h in self.app.subheader])
        self.app.selectbox(key="wb_provider").set_value("claude").run()
        self.healthy()
        self.assertTrue(self.app.button(key="wb_start").disabled)
        self.assertTrue(any("external Anthropic API" in w.value for w in self.app.warning))
        self.app.selectbox(key="app_mode").set_value("Meeting library").run()
        self.healthy()
        self.assertIn("Executive overview", [h.value for h in self.app.header])

    def test_launch_and_completed_history(self):
        self.app.button(key="wb_start").click().run()
        self.healthy()
        job_id = self.app.selectbox(key="wb_job_selection").value
        state = wait_for(jobs_root(self.project), job_id, lambda s: s["status"] in TERMINAL)
        self.assertEqual(state["status"], "succeeded")
        self.app.run()
        self.healthy()
        self.assertTrue(any("CLI completed successfully" in s.value for s in self.app.success))


if __name__ == "__main__":
    unittest.main()

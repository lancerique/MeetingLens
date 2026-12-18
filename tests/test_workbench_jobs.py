"""No real recording, model or network call is used by these tests."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
from workbench_jobs import (
    TERMINAL, WorkbenchError, build_command, chunk_progress, discover_inputs,
    input_root, is_busy, job_state, jobs_root, list_jobs, log_tail, mark_interrupted,
    request_stop, single_job_lock, start_job, status_label,
)


def wait_for(root, jid, predicate, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = job_state(root, jid)
        if predicate(state):
            return state
        time.sleep(.15)
    raise AssertionError(f"Timed out: {job_state(root, jid)}")


class WorkbenchJobTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name) / "Meeting Lens"
        self.src = self.project / "src"
        self.src.mkdir(parents=True)
        self.inputs = input_root(self.project)
        self.inputs.mkdir(parents=True)
        self.audio = self.inputs / "test recording.mp3"
        self.audio.write_bytes(b"synthetic")
        self.context = self.inputs / "context.json"
        self.context.write_text("{}")
        self.output = self.project / "data" / "output"
        self.run = self.output / "test recording" / "run1"
        self.run.mkdir(parents=True)
        (self.run / "transcript.json").write_text('{"segments":[]}')
        self.jobs = jobs_root(self.project)
        self.transcribe = {"phase": "transcription", "recording": str(self.audio), "profile": "balanced",
                           "model": "small", "context": str(self.context)}
        self.intel = {"phase": "intelligence", "run": str(self.run), "source": "raw",
                      "provider": "ollama", "model": "qwen3:8b", "profile": "general",
                      "chunk_chars": 8500, "max_chunks": 1}
        self.diarize = {"phase": "diarization", "recording": str(self.audio), "run": str(self.run),
                        "threads": 4, "speakers": 3, "reuse": False}
        for filename in ("main.py", "diarize.py", "intelligence.py"):
            (self.src / filename).write_text("print('Synthetic CLI completed', flush=True)\n")
        self.active = []
        self.addCleanup(self.clean_jobs)

    def clean_jobs(self):
        for jid in self.active:
            state = job_state(self.jobs, jid)
            if state["status"] not in TERMINAL:
                request_stop(self.jobs, jid)
                wait_for(self.jobs, jid, lambda s: s["status"] in TERMINAL)

    def start(self, spec):
        jid = start_job(spec, self.project, self.output, sys.executable)
        self.active.append(jid)
        return jid

    def command(self, spec):
        return build_command(spec, self.project, self.output, sys.executable)

    def test_transcription_argv_preserves_spaces(self):
        command = self.command(self.transcribe)
        self.assertEqual(command[3:], ["--file", str(self.audio), "--profile", "balanced",
                                      "--model", "small", "--context", str(self.context)])
        self.assertEqual(command[2], str(self.src / "main.py"))

    def test_diarization_flags_and_existing_output_guard(self):
        command = self.command(self.diarize)
        self.assertEqual(command[-4:], ["--threads", "4", "--speakers", "3"])
        diar = self.run / "diarization"
        diar.mkdir()
        (diar / "diarization.json").write_text("{}")
        reuse = self.command(dict(self.diarize, reuse=True, speakers=None))
        self.assertIn("--reuse-diarization", reuse)
        (diar / "transcript_speakers.json").write_text("{}")
        with self.assertRaises(WorkbenchError):
            self.command(self.diarize)

    def test_intel_argv_and_cloud_gate(self):
        command = self.command(self.intel)
        self.assertIn("--max-chunks", command)
        self.assertNotIn("--allow-cloud", command)
        cloud = dict(self.intel, provider="claude", model="claude-sonnet-5-5")
        with self.assertRaises(WorkbenchError):
            self.command(cloud)
        cloud["allow_cloud"] = True
        self.assertIn("--allow-cloud", self.command(cloud))
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}):
            with self.assertRaises(WorkbenchError):
                self.start(cloud)

    def test_invalid_paths_and_values(self):
        outside = self.project / "outside.mp3"
        outside.write_bytes(b"x")
        for spec in (
            dict(self.transcribe, recording=str(outside)),
            dict(self.transcribe, profile="balanced; arbitrary command"),
            dict(self.intel, run=str(self.inputs)),
            dict(self.intel, source="speakers"),
            dict(self.intel, max_chunks=0),
            dict(self.diarize, threads=0),
        ):
            with self.subTest(spec=spec), self.assertRaises(WorkbenchError):
                self.command(spec)

    def test_verified_speakers_required(self):
        diar = self.run / "diarization"
        diar.mkdir()
        (diar / "transcript_speakers.json").write_text("{}")
        with self.assertRaises(WorkbenchError):
            self.command(dict(self.intel, source="speakers"))
        self.assertIn("speakers", self.command(dict(self.intel, source="speakers", speaker_verified=True)))

    def test_input_discovery(self):
        self.assertEqual(discover_inputs(self.inputs, {".mp3"}), [self.audio])
        self.assertEqual(discover_inputs(self.inputs, {".json"}), [self.context])

    def test_success_process_logs_and_history(self):
        # Local jobs must not inherit the cloud key.
        (self.src / "main.py").write_text("import os\nassert not os.getenv('ANTHROPIC_API_KEY')\nprint('CLI success', flush=True)\n")
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-secret-not-real"}):
            jid = self.start(self.transcribe)
        state = wait_for(self.jobs, jid, lambda s: s["status"] in TERMINAL)
        self.assertEqual(state["status"], "succeeded")
        self.assertEqual(state["exit_code"], 0)
        self.assertIn("CLI success", log_tail(self.jobs, jid))
        self.assertNotIn("test-secret-not-real", json.dumps(list_jobs(self.jobs)))
        self.assertEqual(list_jobs(self.jobs)[0]["id"], jid)

    def test_failed_process_nonzero(self):
        (self.src / "intelligence.py").write_text("import sys\nprint('Synthetic failure')\nsys.exit(7)\n")
        jid = self.start(self.intel)
        state = wait_for(self.jobs, jid, lambda s: s["status"] in TERMINAL)
        self.assertEqual(state["status"], "failed")
        self.assertEqual(state["exit_code"], 7)
        self.assertIn("Synthetic failure", log_tail(self.jobs, jid))

    def test_active_lock_and_stop(self):
        (self.src / "main.py").write_text("import time\nprint('Started', flush=True)\ntime.sleep(60)\n")
        jid = self.start(self.transcribe)
        wait_for(self.jobs, jid, lambda s: s["status"] == "running")
        self.assertTrue(is_busy(self.jobs))
        with self.assertRaises(WorkbenchError):
            self.start(self.intel)
        request_stop(self.jobs, jid)
        state = wait_for(self.jobs, jid, lambda s: s["status"] in TERMINAL)
        self.assertEqual(state["status"], "cancelled")

    def test_job_lock_released(self):
        with single_job_lock(self.jobs) as acquired:
            self.assertTrue(acquired)
            self.assertTrue(is_busy(self.jobs))
        self.assertFalse(is_busy(self.jobs))

    def test_stale_jobs_require_reconciliation(self):
        jid = "a" * 32
        folder = self.jobs / jid
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps({"id": jid, "status": "running",
            "heartbeat": "2000-01-01T00:00:00+00:00", "created": "2000-01-01T00:00:00+00:00"}))
        with self.assertRaises(WorkbenchError):
            self.start(self.transcribe)
        with self.assertRaises(WorkbenchError):
            mark_interrupted(self.jobs, jid)
        mark_interrupted(self.jobs, jid, confirmed_stopped=True)
        self.assertEqual(job_state(self.jobs, jid)["status"], "interrupted")

    def test_unreviewed_corrections_not_applied(self):
        with self.assertRaises(WorkbenchError):
            self.command(dict(self.intel, corrections=str(self.context)))
        self.assertIn("--corrections", self.command(dict(self.intel, corrections=str(self.context), corrections_verified=True)))

    def test_progress_only_completed_chunks_and_stale_status(self):
        self.assertIsNone(chunk_progress("Chunk 1/5 — requesting model..."))
        self.assertEqual(chunk_progress("Chunk 1/5 — new: 5 accepted\nChunk 2/5 — requesting model..."), (1, 5))
        self.assertEqual(chunk_progress("Chunk 2/5 — cached: 3 accepted"), (2, 5))
        self.assertTrue(status_label({"status": "running", "heartbeat": "2000-01-01T00:00:00+00:00"}).startswith("Unconfirmed"))


if __name__ == "__main__":
    unittest.main()

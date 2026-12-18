"""MeetingLens desktop job launcher. Standard-library only; no engine imports."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid


class WorkbenchError(ValueError):
    pass


PROFILES = ("fast", "balanced", "high-accuracy")
INTELLIGENCE_PROFILES = ("general", "strategic-partnership", "architecture", "discovery", "project-review")
OLLAMA_MODELS = ("qwen3:4b", "qwen3:8b", "qwen3:14b")
RECORDING_SUFFIXES = {".mp3", ".mp4", ".wav", ".m4a", ".flac", ".ogg", ".webm"}
TERMINAL = {"succeeded", "failed", "cancelled", "rejected", "interrupted"}
JOB_ID = re.compile(r"^[a-f0-9]{32}$")
STALE_AFTER = 45


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def input_root(project):
    return (Path(project) / "data" / "input").resolve()


def jobs_root(project):
    return (Path(project) / "data" / "workbench").resolve()


def engine_python():
    configured = os.environ.get("MEETINGLENS_ENGINE_PYTHON")
    return str(Path(configured or sys.executable).expanduser().absolute())


def confined_file(value, root, suffixes=None):
    try:
        path = Path(value).expanduser().resolve()
        if not path.is_relative_to(Path(root).resolve()) or not path.is_file():
            raise WorkbenchError("Select an existing file within the approved input or output directory.")
        if suffixes and path.suffix.lower() not in suffixes:
            raise WorkbenchError("Unsupported file extension.")
        return path
    except (OSError, TypeError, RuntimeError) as exc:
        raise WorkbenchError("Unable to resolve selected file.") from exc


def discover_inputs(root, suffixes):
    root = Path(root)
    if not root.is_dir():
        return []
    found = []
    for current, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not (Path(current) / d).is_symlink()]
        for name in files:
            path = Path(current) / name
            if path.suffix.lower() in suffixes:
                try:
                    found.append(confined_file(path, root, suffixes))
                except WorkbenchError:
                    continue
    return sorted(set(found), key=lambda p: str(p).lower())


def completed_run(value, root):
    try:
        run = Path(value).resolve()
        confined_file(run / "transcript.json", root, {".json"})
        return run
    except (TypeError, OSError, WorkbenchError) as exc:
        raise WorkbenchError("Select a run containing a completed transcript.json under the output folder.") from exc


def bounded_int(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise WorkbenchError(f"{label} must be between {low} and {high}.")
    return value


def require_choice(value, options, label):
    if value not in options:
        raise WorkbenchError(f"Invalid {label}.")
    return value


def build_command(spec, project, output, python):
    """Build a fixed argv vector for known engine CLIs; never accept shell commands."""
    project, output = Path(project).resolve(), Path(output).resolve()
    inputs = input_root(project)
    py = Path(python)
    if not py.is_absolute() or not py.is_file():
        raise WorkbenchError("Engine Python not found. Set MEETINGLENS_ENGINE_PYTHON to your engine virtual environment's executable.")
    phase = require_choice(spec.get("phase"), ("transcription", "diarization", "intelligence"), "processing phase")
    script = project / "src" / {"transcription": "main.py", "diarization": "diarize.py",
                                "intelligence": "intelligence.py"}[phase]
    if not script.is_file():
        raise WorkbenchError(f"Existing engine script missing: src/{script.name}. Install the earlier MeetingLens phases first.")
    command = [str(py), "-u", str(script)]
    if phase == "transcription":
        audio = confined_file(spec.get("recording"), inputs, RECORDING_SUFFIXES)
        profile = require_choice(spec.get("profile"), PROFILES, "transcription profile")
        command += ["--file", str(audio), "--profile", profile]
        if spec.get("model"):
            command += ["--model", require_choice(spec["model"], ("tiny", "base", "small", "medium", "large-v3"), "Whisper model")]
        if spec.get("context"):
            command += ["--context", str(confined_file(spec["context"], inputs, {".json"}))]
    elif phase == "diarization":
        run = completed_run(spec.get("run"), output)
        audio = confined_file(spec.get("recording"), inputs, RECORDING_SUFFIXES)
        # Preserve existing reviewed speaker output: mapping changes belong to a later phase.
        if (run / "diarization" / "transcript_speakers.json").exists():
            raise WorkbenchError("Speaker-aligned output already exists. Use the existing CLI for reviewed mapping changes.")
        command += ["--file", str(audio), "--run", str(run),
                    "--threads", str(bounded_int(spec.get("threads"), 1, 64, "Threads"))]
        if spec.get("reuse"):
            if not (run / "diarization" / "diarization.json").is_file():
                raise WorkbenchError("No saved diarization turns are available to reuse.")
            if spec.get("speakers") is not None:
                raise WorkbenchError("Speaker count cannot be changed while reusing diarization.")
            command += ["--reuse-diarization"]
        elif spec.get("speakers") is not None:
            command += ["--speakers", str(bounded_int(spec["speakers"], 1, 30, "Speaker count"))]
    else:
        run = completed_run(spec.get("run"), output)
        source = require_choice(spec.get("source"), ("raw", "speakers"), "transcript source")
        if source == "speakers":
            confined_file(run / "diarization" / "transcript_speakers.json", output, {".json"})
            if spec.get("speaker_verified") is not True:
                raise WorkbenchError("Verify the speaker-aligned transcript before selecting it.")
        provider = require_choice(spec.get("provider"), ("ollama", "claude"), "provider")
        profile = require_choice(spec.get("profile"), INTELLIGENCE_PROFILES, "intelligence profile")
        model = spec.get("model")
        if provider == "ollama":
            require_choice(model, OLLAMA_MODELS, "local model")
        else:
            if spec.get("allow_cloud") is not True:
                raise WorkbenchError("Explicit approval is required for external processing.")
            if not isinstance(model, str) or not re.fullmatch(r"claude-[a-zA-Z0-9._-]{1,100}", model):
                raise WorkbenchError("Enter a valid Claude model identifier.")
        command += ["--run", str(run), "--source", source, "--provider", provider,
                    "--model", model, "--profile", profile]
        if provider == "claude":
            command += ["--allow-cloud"]
        elif spec.get("gpu_auto"):
            command += ["--gpu-auto"]
        if spec.get("corrections") and spec.get("corrections_verified") is not True:
            raise WorkbenchError("Confirm that the selected correction list has been reviewed and approved.")
        for key, flag in (("context", "--context"), ("corrections", "--corrections")):
            if spec.get(key):
                command += [flag, str(confined_file(spec[key], inputs, {".json"}))]
        command += ["--chunk-chars", str(bounded_int(spec.get("chunk_chars", 8500), 1500, 10000, "Chunk size"))]
        if spec.get("max_chunks") is not None:
            command += ["--max-chunks", str(bounded_int(spec["max_chunks"], 1, 10000, "Preview chunks"))]
    return command


def atomic_json(path, value):
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        # Small retry for transient Windows file-sharing violations.
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(.05)
    finally:
        tmp.unlink(missing_ok=True)


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


@contextmanager
def single_job_lock(root):
    """Kernel-backed lock; automatically released after worker exits, even on crashes."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with (root / "worker.lock").open("a+b") as file:
        file.seek(0, os.SEEK_END)
        if file.tell() == 0:
            file.write(b"0")
            file.flush()
        file.seek(0)
        locked = False
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except OSError:
            pass
        try:
            yield locked
        finally:
            if locked:
                file.seek(0)
                if os.name == "nt":
                    msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(file.fileno(), fcntl.LOCK_UN)


def is_busy(root):
    with single_job_lock(root) as acquired:
        return not acquired


def job_folder(root, job_id):
    if not isinstance(job_id, str) or not JOB_ID.fullmatch(job_id):
        raise WorkbenchError("Invalid job ID.")
    root = Path(root).resolve()
    folder = root / job_id
    if folder.is_symlink():
        raise WorkbenchError("Invalid job directory.")
    return folder


def start_job(spec, project, output, python=None):
    project, output = Path(project).resolve(), Path(output).resolve()
    root = jobs_root(project)
    python = python or engine_python()
    build_command(spec, project, output, python)
    if spec.get("provider") == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
        raise WorkbenchError("ANTHROPIC_API_KEY is not set in the dashboard's environment. Restart the dashboard after setting it securely.")
    if is_busy(root) or has_unfinished_jobs(root):
        raise WorkbenchError("A workbench job is active or unconfirmed. Wait for it or reconcile its status.")
    job_id = uuid.uuid4().hex
    folder = job_folder(root, job_id)
    folder.mkdir()
    state = {"id": job_id, "phase": spec["phase"], "status": "queued",
             "created": utc_now(), "heartbeat": utc_now(), "spec": spec}
    atomic_json(folder / "job.json", state)
    atomic_json(folder / "config.json", {"project": str(project), "output": str(output),
                                        "python": str(python)})
    argv = [sys.executable, "-u", str(Path(__file__).resolve()), "--worker", str(folder)]
    kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    try:
        process = subprocess.Popen(argv, cwd=project, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)
        # Reap the worker when the dashboard stays open; it remains independent if it closes.
        threading.Thread(target=process.wait, daemon=True).start()
    except OSError as exc:
        state.update(status="failed", ended=utc_now(), message=f"Unable to start worker: {exc}")
        atomic_json(folder / "job.json", state)
        raise WorkbenchError(state["message"]) from exc
    return job_id


def write_state(folder, state, **updates):
    state.update(updates, heartbeat=utc_now())
    atomic_json(folder / "job.json", state)


def terminate_child(proc, log):
    """Stop the launched CLI process tree, not the dashboard or unrelated jobs."""
    if proc.poll() is not None:
        return True
    if os.name == "nt":
        # taskkill targets the PID launched by this worker and its descendants.
        result = subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                                stdout=log, stderr=log, check=False)
        return result.returncode == 0 or proc.poll() is not None
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
        # Descendants can survive SIGTERM after the parent exits.
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        return True
    except ProcessLookupError:
        return True


def worker(folder):
    folder = Path(folder).resolve()
    state = load_json(folder / "job.json")
    config = load_json(folder / "config.json")
    project = Path(config["project"]).resolve()
    if folder != job_folder(jobs_root(project), state["id"]):
        raise WorkbenchError("Job folder does not match configuration.")
    with single_job_lock(folder.parent) as acquired:
        if not acquired:
            write_state(folder, state, status="rejected", ended=utc_now(),
                        message="Another workbench job already owns the processing lock.")
            return 1
        proc = None
        with (folder / "job.log").open("ab", buffering=0) as log:
            try:
                # Revalidate paths and all options immediately before execution.
                argv = build_command(state["spec"], project, config["output"], config["python"])
                env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
                if state["spec"].get("provider") != "claude":
                    env.pop("ANTHROPIC_API_KEY", None)
                elif not env.get("ANTHROPIC_API_KEY"):
                    raise WorkbenchError("Claude API key is missing.")
                if (folder / "cancel.request").exists():
                    write_state(folder, state, status="cancelled", ended=utc_now())
                    return 0
                log.write(f"MeetingLens {state['phase']} started {utc_now()}\n".encode())
                kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
                proc = subprocess.Popen(argv, cwd=project, env=env, stdin=subprocess.DEVNULL,
                                        stdout=log, stderr=subprocess.STDOUT, **kwargs)
                write_state(folder, state, status="running", started=utc_now())
                cancel_attempted = False
                cancelled = False
                while proc.poll() is None:
                    if not cancel_attempted and (folder / "cancel.request").exists():
                        cancel_attempted = True
                        log.write(b"\nStop requested. Terminating launched process tree.\n")
                        cancelled = terminate_child(proc, log)
                        write_state(folder, state, status="stopping" if cancelled else "running",
                                    message="Stop requested." if cancelled else "Unable to stop process tree; waiting for CLI exit.")
                    write_state(folder, state)
                    time.sleep(1)
                code = proc.wait()
                final = "cancelled" if cancelled else "succeeded" if code == 0 else "failed"
                log.write(f"\nCLI exited with code {code}; workbench status: {final}.\n".encode())
                write_state(folder, state, status=final, exit_code=code, ended=utc_now())
                return 0 if final == "succeeded" else 1
            except Exception as exc:
                if proc is not None and proc.poll() is None:
                    terminate_child(proc, log)
                    proc.wait()
                # Avoid serializing environment variables or model payloads.
                log.write(f"\nWorker error: {type(exc).__name__}: {exc}\n".encode("utf-8", errors="replace"))
                write_state(folder, state, status="failed", ended=utc_now(),
                            message=f"{type(exc).__name__}: {exc}")
                return 1


def list_jobs(root):
    root = Path(root)
    if not root.is_dir():
        return []
    results = []
    for folder in root.iterdir():
        if not JOB_ID.fullmatch(folder.name) or not folder.is_dir() or folder.is_symlink():
            continue
        try:
            state = load_json(folder / "job.json")
            if isinstance(state, dict) and state.get("id") == folder.name:
                results.append(state)
        except (OSError, ValueError):
            continue
    return sorted(results, key=lambda s: (s.get("created", ""), s["id"]), reverse=True)


def has_unfinished_jobs(root):
    return any(s.get("status") not in TERMINAL for s in list_jobs(root))


def job_state(root, job_id):
    return load_json(job_folder(root, job_id) / "job.json")


def status_label(state):
    status = state.get("status", "unknown")
    if status not in TERMINAL:
        try:
            heartbeat = datetime.fromisoformat(state["heartbeat"])
            if (datetime.now(timezone.utc) - heartbeat).total_seconds() > STALE_AFTER:
                return "Unconfirmed (worker heartbeat stale)"
        except (KeyError, TypeError, ValueError):
            return "Unconfirmed"
    return status.replace("_", " ").title()


def request_stop(root, job_id):
    folder = job_folder(root, job_id)
    state = job_state(root, job_id)
    if state.get("status") in TERMINAL or status_label(state).startswith("Unconfirmed"):
        raise WorkbenchError("Job is no longer confirmed active.")
    (folder / "cancel.request").touch(exist_ok=True)


def mark_interrupted(root, job_id, *, confirmed_stopped=False):
    """Acknowledge stale metadata, only after the operator checks OS processes."""
    if not confirmed_stopped:
        raise WorkbenchError("Confirm that the old worker and engine process have stopped.")
    folder = job_folder(root, job_id)
    with single_job_lock(root) as acquired:
        if not acquired:
            raise WorkbenchError("A worker still holds the processing lock.")
        state = job_state(root, job_id)
        if state.get("status") in TERMINAL or not status_label(state).startswith("Unconfirmed"):
            raise WorkbenchError("Only stale, unconfirmed jobs can be reconciled.")
        write_state(folder, state, status="interrupted", ended=utc_now(),
                    message="Operator confirmed prior process stopped; partial outputs may remain.")


def log_tail(root, job_id, max_bytes=48000):
    path = job_folder(root, job_id) / "job.log"
    if not path.is_file():
        return ""
    with path.open("rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - max_bytes))
        text = f.read().decode("utf-8", errors="replace")
    return ("[Earlier log omitted]\n" if size > max_bytes else "") + text


def chunk_progress(log):
    """Only count explicitly completed extraction chunks, not requests or ranking."""
    matches = re.findall(r"Chunk (\d+)/(\d+)\s+[^\r\n]*?\b(?:cached|new):", log)
    if not matches:
        return None
    done, total = map(int, matches[-1])
    return (done, total) if 0 < done <= total else None


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        raise SystemExit(worker(sys.argv[2]))
    raise SystemExit("Launch jobs through the MeetingLens processing workbench.")

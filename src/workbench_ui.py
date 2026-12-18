"""Streamlit processing workbench for the existing MeetingLens engine CLIs."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import os
import subprocess

import streamlit as st

from dashboard_data import discover_runs, local_file
from workbench_jobs import (
    PROFILES, INTELLIGENCE_PROFILES, OLLAMA_MODELS, RECORDING_SUFFIXES,
    TERMINAL, WorkbenchError, build_command, chunk_progress, discover_inputs,
    engine_python, input_root, is_busy, has_unfinished_jobs, jobs_root, list_jobs, log_tail, mark_interrupted, request_stop,
    start_job, status_label,
)


def choice_path(label, paths, base, key, optional=False):
    if not paths and not optional:
        st.info(f"No files available for {label.lower()}.")
        return None
    choices = ([None] if optional else []) + paths
    return st.selectbox(label, choices, key=key,
                        format_func=lambda p: str(p.relative_to(base)) if p is not None else "None")


def optional_file(label, files, base, key):
    path = choice_path(label, files, base, key, optional=True)
    return str(path) if path is not None else None


def elapsed(state):
    try:
        start = datetime.fromisoformat(state.get("started", state["created"]))
        end = datetime.fromisoformat(state["ended"]) if state.get("ended") else datetime.now(timezone.utc)
        seconds = max(0, int((end - start).total_seconds()))
        hours, remain = divmod(seconds, 3600)
        minutes, seconds = divmod(remain, 60)
        return f"{hours:d}:{minutes:02d}:{seconds:02d}"
    except (KeyError, ValueError, TypeError):
        return "—"


@st.fragment(run_every=2)
def job_monitor(project):
    root = jobs_root(project)
    st.subheader("Processing jobs")
    try:
        history = list_jobs(root)
    except OSError as exc:
        st.error(f"Cannot read job history: {exc}")
        return
    if not history:
        st.info("No jobs have been started from the workbench.")
        return
    history = history[:50]
    by_id = {j["id"]: j for j in history}
    selected = st.selectbox("Job history (latest 50)", list(by_id),
                            format_func=lambda jid: f"{by_id[jid]['phase'].title()} · {by_id[jid]['created']} · {status_label(by_id[jid])}",
                            key="wb_job_selection")
    state = by_id[selected]
    status = status_label(state)
    a, b, c = st.columns(3)
    a.metric("Status", status)
    b.metric("Elapsed", elapsed(state))
    c.metric("Exit code", str(state.get("exit_code", "—")))
    spec = state.get("spec", {})
    target = spec.get("recording") or spec.get("run")
    if target:
        st.text(str(target), wrap=True)
    if spec.get("provider"):
        st.caption(f"{spec['provider']} · {spec.get('model')} · {spec.get('profile')}")
    if state.get("message"):
        st.text(str(state["message"]), wrap=True)
    if state.get("status") == "succeeded":
        st.success("CLI completed successfully. Switch to Meeting library and refresh to see generated outputs.")
    elif state.get("status") == "failed":
        st.error("Processing failed. Inspect the log before retrying.")
    elif state.get("status") in ("cancelled", "interrupted"):
        st.warning("Processing was stopped. Outputs may be partial; existing checkpoint support remains in the engine.")
    elif status.startswith("Unconfirmed"):
        st.warning("Worker heartbeat is stale. Check OS processes before starting any replacement job; an orphaned engine process may still be running.")
        confirmed = st.checkbox("I checked that the old worker and its engine processes have stopped", key=f"wb_reconcile_{selected}")
        if st.button("Mark interrupted", disabled=not confirmed, key=f"wb_reconcile_btn_{selected}"):
            try:
                mark_interrupted(root, selected, confirmed_stopped=confirmed)
                st.rerun()
            except (OSError, WorkbenchError) as exc:
                st.error(str(exc))
    elif state.get("status") not in TERMINAL:
        confirmed = st.checkbox("Confirm stop of this job (may leave partial outputs)", key=f"wb_stop_{selected}")
        if st.button("Request stop", disabled=not confirmed, key=f"wb_stop_btn_{selected}"):
            try:
                request_stop(root, selected)
                st.info("Stop requested. Waiting for the worker to confirm.")
            except (OSError, WorkbenchError) as exc:
                st.error(str(exc))
    try:
        log = log_tail(root, selected)
    except OSError as exc:
        st.error(f"Unable to read job log: {exc}")
        return
    if state["phase"] == "intelligence":
        progress = chunk_progress(log)
        if progress:
            n, total = progress
            st.progress(n / total, text=f"Extraction chunks completed: {n}/{total} (ranking may still be running)")
    if state["phase"] != "intelligence":
        st.caption("Live engine logs show progress when emitted; no estimated percentage is invented.")
    st.caption("Latest log excerpt · refreshes every 2 seconds while this page is open")
    if log:
        st.code(log, language=None, wrap_lines=True, height=300)
    else:
        st.info("Waiting for CLI output.")


def workbench(project, output):
    project, output = Path(project).resolve(), Path(output).resolve()
    inputs = input_root(project)
    root = jobs_root(project)
    python = engine_python()
    st.title("Processing workbench")
    st.caption("Launch the existing MeetingLens engines from one local interface. Jobs continue independently of dashboard reruns.")
    with st.expander("Local environment"):
        st.text(f"Input: {inputs}", wrap=True)
        st.text(f"Output: {output}", wrap=True)
        st.text(f"Engine Python: {python}", wrap=True)
        st.text(f"Job logs: {root}", wrap=True)
        st.caption("If the UI uses a separate virtual environment, set MEETINGLENS_ENGINE_PYTHON to the original engine's Python executable before launching.")
    if not inputs.is_dir():
        st.info("Create data/input and place approved recordings there. No upload or external storage is used by the workbench.")
    recordings = discover_inputs(inputs, RECORDING_SUFFIXES)
    json_files = discover_inputs(inputs, {".json"})
    runs = [r.path for r in discover_runs(output) if local_file(r.path / "transcript.json", output)]
    try:
        busy = is_busy(root) or has_unfinished_jobs(root)
    except OSError as exc:
        st.error(f"Cannot initialize local job storage: {exc}")
        return
    phase = st.radio("Processing stage", ("Transcription", "Diarization", "Intelligence"),
                     horizontal=True, key="wb_phase")
    spec = {"phase": phase.lower()}
    approval_key = None
    valid = True
    if phase == "Transcription":
        st.subheader("Transcribe a recording")
        recording = choice_path("Recording", recordings, inputs, "wb_transcribe_recording")
        if recording is None:
            valid = False
        profile = st.selectbox("Execution profile", PROFILES, index=1, key="wb_transcribe_profile",
                               format_func=lambda s: {"fast": "Fast · small", "balanced": "Balanced · medium",
                                                      "high-accuracy": "High accuracy · large-v3"}[s])
        model = st.selectbox("Whisper model override", ("Profile default", "tiny", "base", "small", "medium", "large-v3"), key="wb_transcribe_model")
        context = optional_file("Meeting context JSON (optional)", json_files, inputs, "wb_transcribe_context")
        spec.update(recording=str(recording) if recording else None, profile=profile,
                    model=None if model == "Profile default" else model, context=context)
        if output != (project / "data" / "output").resolve():
            st.warning("Transcription uses the engine's configured output directory; the custom dashboard output path is only for browsing/selection.")
        st.caption("Starts a new transcription. For an interrupted transcription, use the existing CLI resume workflow.")
    elif phase == "Diarization":
        st.subheader("Assign speaker labels")
        run = choice_path("Completed transcription run", runs, output, "wb_diarize_run")
        if run is None:
            valid = False
        recording = choice_path("Original recording (must match the transcript)", recordings, inputs, "wb_diarize_recording")
        if recording is None:
            valid = False
        reuse = False
        if run and (run / "diarization" / "diarization.json").is_file():
            reuse = True
            st.info("Saved speaker turns exist. This job will reuse them.")
        if run and (run / "diarization" / "transcript_speakers.json").is_file():
            valid = False
            st.warning("This run already has speaker-aligned output. Use the existing CLI for reviewed speaker mapping changes.")
        known = st.checkbox("Known speaker count", disabled=reuse, key="wb_speakers_known")
        speakers = int(st.number_input("Speaker count", min_value=1, max_value=30, value=2, step=1, key="wb_speaker_count")) if known and not reuse else None
        threads = int(st.number_input("CPU threads", min_value=1, max_value=64, value=4, step=1, key="wb_threads"))
        spec.update(recording=str(recording) if recording else None, run=str(run) if run else None,
                    speakers=speakers, threads=threads, reuse=reuse)
        st.caption("Speaker labels are estimated; verify them against the recording. Existing verified mapping files are not overwritten by this UI.")
    else:
        st.subheader("Generate meeting intelligence")
        run = choice_path("Completed transcription run", runs, output, "wb_intel_run")
        if run is None:
            valid = False
        sources = ["raw"]
        if run and local_file(run / "diarization" / "transcript_speakers.json", output):
            sources.append("speakers")
        source = st.selectbox("Transcript source", sources, key="wb_source")
        verified = False
        if source == "speakers":
            scope = hashlib.sha256(str(run).encode()).hexdigest()[:16]
            verified = st.checkbox("I have verified the speaker-aligned transcript", key=f"wb_verified_{scope}")
            valid &= verified
        left, right = st.columns(2)
        profile = left.selectbox("Analysis profile", INTELLIGENCE_PROFILES, key="wb_intel_profile")
        provider = right.selectbox("Model provider", ("ollama", "claude"), key="wb_provider",
                                   format_func=lambda p: "Ollama (local)" if p == "ollama" else "Claude (external API)")
        gpu = False
        if provider == "ollama":
            model = st.selectbox("Local model", OLLAMA_MODELS, index=1, key="wb_local_model")
            gpu = st.checkbox("Allow automatic GPU offload", key="wb_gpu")
            st.caption("Start Ollama in local-only mode (OLLAMA_NO_CLOUD=1) and pull the selected model first. There is no cloud fallback.")
        else:
            model = st.text_input("Claude model identifier", value="claude-sonnet-5-5", key="wb_claude_model")
            st.warning("Claude sends transcript excerpts and meeting context to the external Anthropic API. Use only data approved for this endpoint; charges may apply.")
            if not os.environ.get("ANTHROPIC_API_KEY"):
                st.error("ANTHROPIC_API_KEY is unavailable. Set it securely in the environment and restart the dashboard.")
                valid = False
        context = optional_file("Meeting context JSON (optional)", json_files, inputs, "wb_intel_context")
        corrections = optional_file("Human-approved corrections JSON (optional)", json_files, inputs, "wb_intel_corrections")
        corrections_verified = False
        if corrections:
            correction_scope = hashlib.sha256((str(run) + corrections).encode()).hexdigest()[:16]
            corrections_verified = st.checkbox("I have reviewed and approved this correction list", key=f"wb_corrections_{correction_scope}")
            valid &= corrections_verified
        preview = st.checkbox("Preview only", key="wb_preview")
        max_chunks = int(st.number_input("Maximum chunks", min_value=1, max_value=10000, value=1,
                                         step=1, key="wb_preview_chunks")) if preview else None
        with st.expander("Advanced settings"):
            chunk_chars = int(st.number_input("Chunk characters", min_value=1500, max_value=10000,
                                              value=8500, step=500, key="wb_chunk_chars"))
        spec.update(run=str(run) if run else None, source=source, speaker_verified=verified,
                    profile=profile, provider=provider, model=model, gpu_auto=gpu,
                    context=context, corrections=corrections, corrections_verified=corrections_verified,
                    max_chunks=max_chunks, chunk_chars=chunk_chars)
        if provider == "claude":
            scope = hashlib.sha256(repr(sorted(spec.items())).encode()).hexdigest()[:20]
            approval_key = f"wb_cloud_approval_{scope}"
            if st.session_state.pop("wb_clear_approval", None) == approval_key:
                st.session_state.pop(approval_key, None)
            approved = st.checkbox("I confirm approval to send this selected meeting data to Claude", key=approval_key)
            spec["allow_cloud"] = approved
            valid &= approved
        if preview:
            st.info("Preview uses only selected extraction chunks and a separate analysis checkpoint.")
        st.caption("Repeat identical analysis settings to reuse the intelligence engine's saved chunks. Correction suggestions are not automatically applied.")
    if valid:
        try:
            command = build_command(spec, project, output, python)
            with st.expander("CLI command preview"):
                st.code(subprocess.list2cmdline(command), language=None, wrap_lines=True)
                st.caption("Shown for transparency; executed as a fixed argument list, not through a shell.")
        except (OSError, WorkbenchError) as exc:
            st.warning(str(exc))
            valid = False
    if busy:
        st.info("Another workbench job is active or unconfirmed. Refresh after it completes or reconcile the stale job below.")
    label = "Start approved Claude analysis" if spec.get("provider") == "claude" else f"Start {phase.lower()}"
    if st.button(label, type="primary", disabled=not valid or busy, key="wb_start"):
        try:
            jid = start_job(spec, project, output, python)
            st.session_state["wb_job_selection"] = jid
            if approval_key:
                st.session_state["wb_clear_approval"] = approval_key
            st.rerun()
        except (OSError, WorkbenchError) as exc:
            st.error(str(exc))
    st.button("Refresh available recordings and runs", key="wb_refresh")
    st.divider()
    job_monitor(project)

# MeetingLens — Phase 6B: Processing Workbench

An incremental local Streamlit release on top of Phase 6A. It makes the existing
CLI engines available from one interface, without rewriting transcription,
diarization, or intelligence processing.

## Install

Stop the existing dashboard with Ctrl+C. Extract this ZIP into the existing
MeetingLens **project root** (merge the src and tests directories, do not replace
the directories themselves). Accept replacement of src/dashboard.py only.
The remaining files are additions. Phase 6A's dashboard_data.py,
requirements-ui.txt, dashboard tests and all engine code stay unchanged.

From your activated engine virtual environment:

```powershell
python -m pip install -r requirements-ui.txt
python -m pip check
python -m unittest discover -s tests -p "test_dashboard*.py" -v
python -m unittest discover -s tests -p "test_workbench*.py" -v
python -m streamlit run src/dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

If Phase 6A was installed in a separate UI virtual environment, set the engine
Python path before launching Streamlit. Replace the example with your *actual*
engine virtual environment executable:

```powershell
$env:MEETINGLENS_ENGINE_PYTHON = "C:\path\to\MeetingLens\.venv\Scripts\python.exe"
.\.venv-ui\Scripts\python.exe -m unittest discover -s tests -p "test_workbench*.py" -v
.\.venv-ui\Scripts\python.exe -m streamlit run src/dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

The workbench uses the existing Python scripts from the project. No new model
dependencies are installed by the UI. The user is responsible for previously
configured Whisper, diarization, FFmpeg, Ollama and/or Claude prerequisites.

## First walkthrough

1. Open the local URL shown in the terminal; select **Processing workbench** from
   the sidebar Mode dropdown. The default **Meeting library** retains Phase 6A.
2. Place an approved recording in `data/input/` (subdirectories are scanned).
   Click **Refresh available recordings and runs** if needed.
3. Select **Transcription**. Select the recording, profile (Fast, Balanced,
   High accuracy), optional model override and context JSON. Expand CLI command
   preview to see the exact argument list. Click Start transcription.
4. Follow the persistent job status, elapsed time and live log. Use the refresh
   button after completion.
5. Select **Diarization**. Choose the completed transcription run and the original
   recording; its fingerprint and duration are checked by the existing engine.
   Supply a known speaker count only when appropriate. If speaker turns exist but
   aligned output does not, the workbench can reuse those turns. The UI does not
   overwrite an existing speaker-aligned file; reviewed mapping remains CLI-only.
6. Select **Intelligence**. Choose the completed run and analysis profile. Use raw
   transcript or a human-verified speaker-aligned transcript. Choose local Ollama
   by default, or explicitly approved Claude. A one-chunk preview is a quick smoke
   test; choose full analysis for the whole meeting. Select a separate human-approved
   corrections JSON only when ready; do not use unreviewed suggestions.
7. After successful completion, return to **Meeting library** and refresh to browse
   the existing output formats, summaries, actions, source evidence and exports.

A job may take a long time on CPU. The monitor polls every two seconds while open.
The intelligence progress bar counts completed extraction chunks only; ranking can
continue after extraction reaches 100%. Other phases expose the engine's original
logs, not invented progress percentages or ETAs.

### Optional Claude

The UI defaults to Ollama (local mode). Run Ollama in local-only mode per the
Phase 4 README; pull the selected model first. The workbench does not start Ollama
or change the server's configuration. No automatic external fallback.

Claude requires an existing ANTHROPIC_API_KEY environment variable, an explicit
approval checkbox for the selected configuration and a separate start action.
The existing Claude adapter sends transcript excerpts and context to the public
Anthropic API and may incur charges; only use data approved for that endpoint.
Set keys securely outside the UI and restart the dashboard to inherit them.
Do not enter API keys in the model field, context or command line. Local jobs
do not pass the Anthropic key to the engine process.

### Local job management

- One workbench-managed engine job at a time, using a kernel-backed interprocess
  lock. This does not coordinate with manually launched CLI jobs. Do not run a
  CLI job in parallel with the workbench against the same outputs.
- Status and recent logs live under `data/workbench/<job-id>/`. Jobs run
  independently of Streamlit reruns or browser closure; reopening the UI displays
  stored history. Reboot/forced termination can interrupt processing.
- Confirm and request stop to terminate the launched CLI process tree. This is
  best effort: partial work may remain and a previously submitted model request
  cannot be recalled. An unconfirmed stale worker blocks further jobs; check
  Task Manager (including any orphaned engine processes) before marking it
  interrupted. Do not mark a still-running job interrupted.
- Intelligence engine checkpoint reuse works by repeating an identical configuration
  (same model, source, context, corrections and chunk settings). Transcription
  resume remains through the existing CLI; Phase 2's current resume syntax was
  not available in the supplied code. This UI starts new transcription runs.
- Job exit code 0 indicates CLI success, not independent artifact or accuracy
  validation. Inspect outputs in Meeting library.

Keep the dashboard bound to 127.0.0.1 with telemetry disabled as shown above.
There is no login or multi-user isolation. No public or network deployment.
Job metadata and logs may contain confidential recording paths and excerpts.
Store on approved local storage, review ignore rules before committing, and
exclude `data/input/`, `data/output/`, `data/workbench/`, virtual environments,
and secrets from Git and unapproved sync.

## Commit

```powershell
git status --short
git add src/dashboard.py src/workbench_jobs.py src/workbench_ui.py tests/test_workbench_jobs.py tests/test_workbench_ui.py README_WORKBENCH.md
git commit -m "Add local MeetingLens processing workbench"
```

## Verification and limitations

Regression and workbench tests use synthetic fixtures, including actual child
process launch, failure, process cancellation, job locking, approval controls,
scope validation, stale status and Streamlit AppTest navigation. Real model
inference, Windows-specific cancellation/locking, and the user's installed
Phase 2 transcription CLI have not been executed in the development environment;
validate with a short approved local recording first. The Phase 3 and Phase 4/5
CLI argument contracts were inspected from their prior releases. The Phase 2
flags used were recovered from the project's earlier documented commands.

The next increment, **Phase 6C: Meeting workspace**, will focus on reviewed
speaker mappings, corrections and meeting-level artifact management. It should
not be started until this workbench is validated on the user's machine.

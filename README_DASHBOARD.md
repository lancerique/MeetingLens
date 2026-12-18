# MeetingLens — Phase 6A: Meeting Intelligence Dashboard

A local, read-only Streamlit interface for MeetingLens v0.4.0 output files.
This is an additive dashboard increment, not a replacement of the transcription,
diarization or intelligence engines.

## 1. Install

Extract the ZIP **into the existing MeetingLens project root**, so that the
folders merge (do not replace the whole `src` or `tests` directory). The ZIP
contains no meeting data, secrets or previous engine files.

From your existing activated virtual environment, in PowerShell:

```powershell
python -m pip install -r requirements-ui.txt
python -m pip check
python -m unittest discover -s tests -p "test_dashboard*.py" -v
```

If installing UI dependencies into your existing environment causes dependency
conflicts, keep the dashboard isolated. It does not import the existing engines:

```powershell
python -m venv .venv-ui
.\.venv-ui\Scripts\python.exe -m pip install -r requirements-ui.txt
.\.venv-ui\Scripts\python.exe -m unittest discover -s tests -p "test_dashboard*.py" -v
.\.venv-ui\Scripts\python.exe -m streamlit run src/dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

## 2. Launch

```powershell
python -m streamlit run src/dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

Open the local URL printed by Streamlit (usually http://localhost:8501).
Keep the terminal running while you use the dashboard. Press Ctrl+C to stop it.

Keep the explicit loopback address and telemetry flag. This initial dashboard
has no login or authorization layer; do not expose it to your network, use
Streamlit Community Cloud, or publicly deploy it. The dashboard never invokes
Claude or Ollama, reads no API keys, and makes no changes to meeting files.
As with the CLI, keep the local files on approved storage.

## 3. Browse existing outputs

The default directory is `<project>/data/output`, independent of your working
directory. The dashboard detects transcript runs and completed intelligence
reports stored inside their run directories.

```text
data/output/
└── recording_name/
    └── timestamped_run/
        ├── transcript.json
        ├── diarization/
        │   └── transcript_speakers.json
        └── intelligence/
            └── strategic-partnership_claude_<signature>/
                ├── meeting_intelligence.json
                ├── meeting_intelligence.md
                ├── correction_suggestions.json
                ├── corrected_transcript.json
                └── correction_audit.json
```

You can optionally point the dashboard at a different approved directory
before starting it:

```powershell
$env:MEETINGLENS_OUTPUT_DIR = "C:\path\to\output"
```

The default can be restored with
`Remove-Item Env:MEETINGLENS_OUTPUT_DIR -ErrorAction SilentlyContinue`.

Select a meeting run, then the desired intelligence analysis. Full and preview
runs are identified separately. Each analysis has independent findings and
provenance; the dashboard does not merge them. A refresh rescans the output tree.
Only final intelligence JSON files are selectable, not in-progress checkpoints.

### Workspace views

- **Overview:** executive findings, category breakdown, execution time,
  validation warnings, token counts and optional estimated API cost.
- **Findings:** search statements, raw evidence quotes, speaker labels and IDs;
  filter by category, status and evidence speaker; inspect exact timestamps and
  quotes.
- **Actions & commitments:** separate reported, proposed and agreed items;
  see owners and deadlines only as recorded by the engine.
- **Transcript:** search raw Whisper, verified speaker-aligned or
  analysis-corrected transcript; page through segments and timestamps.
- **Corrections:** inspect proposed corrections against their source segment.
  No automatic approval, editing or application.
- **Exports:** download original JSON and Markdown artifacts from local storage.

Where a raw transcript is available, the dashboard independently compares
evidence text and timestamps against that source. Exact transcript matching
does not establish the truth of claims, audio fidelity or speaker identity.
If the raw source is missing, the dashboard says so and does not claim a match.
A separate approved corrections review and job processing workbench are future
increments.

The cost estimator uses recorded extraction and ranking tokens for the current
execution, with editable illustrative rates. It does not reconstruct earlier
costs for resumed runs or account for billing adjustments/retries. It does not
query a live pricing endpoint.

## 4. Test and commit

Run the dashboard-specific tests after installation:

```powershell
python -m unittest discover -s tests -p "test_dashboard*.py" -v
git status --short
```

The tests include synthetic meeting fixtures and Streamlit AppTest integration
checks. No real transcript or API key is included in the package.

Commit only the six new code/documentation files:

```powershell
git add src/dashboard.py src/dashboard_data.py tests/test_dashboard_data.py tests/test_dashboard_ui.py requirements-ui.txt README_DASHBOARD.md
git commit -m "Add local read-only MeetingLens intelligence dashboard"
```

Ensure private inputs, outputs, credentials and virtual environments are excluded
from Git. Check existing ignore rules and tracked files rather than blindly
overwriting `.gitignore`. Never commit client recordings, transcript JSON,
report artifacts or `.env` credentials. Git ignore rules do not stop OneDrive
synchronization.

## 5. Scope and known limitations

- The dashboard is an optional local viewer. It does not yet accept recordings,
  run processing jobs, stream job progress, change speaker mappings or write
  correction approvals.
- Transcript JSON must follow the existing MeetingLens schema. A mismatched
  speaker or corrected transcript is withheld rather than shown as verified.
- Only output-root files up to 128 MB are loaded. This dashboard targets
  individual desktop use, not a multi-user or large-scale repository.
- Reported actions and status labels are model-extracted estimates requiring
  human review. This is not a task management system.

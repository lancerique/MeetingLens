# MeetingLens v0.4.0 — intelligence engine (candidate)

Extract these files into the existing MeetingLens root. No previous Python file needs replacement.

## Install and test

```powershell
python -m pip install -r requirements-intelligence.txt
python -m pip check
python -m unittest discover -s tests -v
python src/intelligence.py --help
```

Install Ollama for Windows from https://ollama.com/download/windows. Quit the tray application before starting a local-only server. In a separate PowerShell terminal:

```powershell
$env:OLLAMA_NO_CLOUD = "1"
ollama serve
```

Confirm the server log says `Ollama cloud disabled: true`. Keep it running. In the project terminal:

```powershell
ollama pull qwen3:8b
ollama list
$run = (Get-ChildItem "data/output/databricks_sample" -Recurse -Filter "transcript.json" -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1).DirectoryName
Test-Path "$run/transcript.json"
python src/intelligence.py --run "$run" --profile strategic-partnership --context data/input/databricks_context.json --max-chunks 1
```

The default provider is local Ollama with CPU inference. `--gpu-auto` explicitly enables automatic GPU offload. `--model qwen3:4b` or `qwen3:14b` select other supported local models, after pulling them. For full analysis omit `--max-chunks`. Preview and full runs are isolated, so their checkpoints are not shared. Repeating an identical command reuses cached chunks and summary ranking. One writer per run only.

Use `--source speakers` only after verifying diarization and speaker mapping. The script checks the speaker transcript against the raw transcript, including exact segment IDs, timestamps and text. Names and speaker labels remain upstream estimates; do not assume that five clusters mean five accurate identities.

## Corrections

The engine writes `correction_suggestions.json`. Review against the original recording. Copy the accepted entries (a JSON list with `segment_id`, `original`, `replacement`) to a separate local file, then pass `--corrections path/to/approved.json`. No model-generated correction is automatically applied. The source transcript and speaker transcript are never overwritten. The engine makes a new corrected transcript plus a separate audit log. Corrections do not change timestamps or speaker labels.

## Optional Claude

Only use data approved for the specific external endpoint, including any required client and organisational approval. Set `ANTHROPIC_API_KEY` via a secure environment variable or secret manager, never in source code. `--provider claude --allow-cloud --model claude-sonnet-5-5` switches providers. There is no automatic fallback. Actual cloud authentication and inference have not been tested. A corporate managed endpoint may be required; the bundled adapter targets the public Anthropic API, not Bedrock or Vertex.

## Output and limitations

Each analysis has a deterministic directory under `<run>/intelligence/`. Review the Markdown report, structured JSON, correction suggestions, correction audit, and corrected transcript. Checkpoints and manifest also contain sensitive material. Store them only on approved storage and exclude them from Git and unapproved sync. `--max-chunks 1` is a preview, not a whole-meeting analysis (the corrected transcript itself still includes all source segments).

The engine validates exact evidence quotes and IDs against the Whisper transcript. This proves only text provenance, not the truth of a claim or accuracy of the recording/transcription. Human review remains necessary. Owners and due dates are retained only when literal text appears in cited evidence; contextual or implicit ownership can be missed. Chunk boundaries can miss cross-chunk relationships. Summary ranking selects existing findings instead of generating new claims. Exact duplicates are merged but semantic duplicates and contradictions may remain. No automatic external actions. No measured real-world local or cloud model performance yet. The 12 tests cover deterministic logic and an end-to-end fake-provider run, including resume, not real model inference.

# MeetingLens

Turn a meeting recording into a timestamped transcript, a Teams update or meeting minutes. **MeetingLens Studio** runs in your browser and transcribes audio on your computer. You can correct the transcript, create several versions of your notes and download each result as TXT or Word (.docx).

[Quick start](#quick-start-on-windows) · [Create notes](#create-notes) · [Architecture](#architecture) · [Privacy](#privacy-and-storage) · [Troubleshooting](#troubleshooting) · [Roadmap](#proposed-roadmap)

## Quick start on Windows

Install 64-bit Python 3.11 or 3.12. You'll need internet access to install the dependencies and download each speech model the first time you use it. Local transcription and excerpt-based notes work without an API key.

If you already have the project, open its root folder in VS Code. For a fresh checkout, run these commands in PowerShell.

```powershell
git clone https://github.com/lancerique/MeetingLens.git
Set-Location .\MeetingLens
```

Double-click **Start MeetingLens.bat** or run it from the project root.

```powershell
& ".\Start MeetingLens.bat"
```

The launcher creates a dedicated `.venv-lens` environment and installs the [Studio dependencies](requirements-studio.txt) on first use. Keep the terminal open. If the browser doesn't open automatically, visit [127.0.0.1:8765](http://127.0.0.1:8765). Press **Ctrl+C** in the terminal after processing finishes to stop Studio.

### Try it with a sample meeting

Open **Product pilot review** in **Meetings**. Choose **Create notes → Teams summary**, select **On this device · Extract excerpts** and click **Generate notes**. The bundled example produces this draft.

> **Quick recap — Product pilot review**
>
> - We agreed to start the pilot on Monday with the support team.
> - Sam will prepare the training guide by Friday.
> - Maya will collect feedback after the first week.
> - The main risk is a delay in access to the test system.

To test transcription too, choose **Help → Download practice recording** and convert the synthetic WAV file. The wording may differ from the scripted example.

## Convert a recording

1. On **Home**, click **Choose file** or drop a recording into the upload area.
2. Select **Convert**. Studio copies the file to local storage, detects the language and transcribes one recording at a time.
3. Review names, figures and commitments. Click a timestamp to listen where playback is supported. Use the pencil to correct a line. Studio keeps the original wording.
4. Select **Download TXT** or **Word** for the transcript, or continue to **Create notes**.

Studio accepts **MP3, WAV, M4A, MP4, WebM, OGG, FLAC, MOV and AAC** files up to **2 GB**. Conversion depends on the audio codec. A recording can be transcribable even when the browser cannot play it.

## Create notes

| Choose | What you get | Available processing |
| --- | --- | --- |
| **Teams summary** | A short draft with decisions and follow-ups | On device, Claude or OpenAI |
| **Minutes of meeting** | Discussion, decisions, actions, risks and open questions | On device, Claude or OpenAI |
| **Ask Claude or ChatGPT** | An answer to your own question about the meeting | Claude or OpenAI |

Local notes select transcript excerpts using English keywords. For a rewritten summary or a custom analysis, choose an approved provider under **Generate with**. Try this prompt for a handover.

> Separate agreed actions from proposals. For each action, include the owner, due date and supporting timestamp. Mark missing details as unspecified. End with the questions we still need to resolve.

Each result opens in its own tab. Review and edit it before copying or downloading. If you correct the transcript later, generate fresh notes to include those changes.

**Sharing in Teams** — Select **Open in Teams**, enter the recipient's work email and select **Open draft**. Review the text, confirm the recipient and press **Send** in Teams. The draft link contains the message and may appear in browser history. Use **Copy** for sensitive or lengthy drafts.

## Optional AI integrations

Open **Settings → Claude API** or **Settings → OpenAI API**. For Claude, select a **Key source** and use **Test connection** to check model access. For OpenAI, enter a session key or use a configured key. Choose a model available to your API account and click **Save settings**. Studio keeps manually entered keys in memory until the server stops.

For repeat use, Studio reads `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` from the environment or a private `.env` beside the launcher. Inherited environment values take precedence. Restart Studio after changing them.

> [!IMPORTANT]
> Each cloud generation requires approval. Studio sends the **full timestamped transcript and request** to the selected provider in one call. The recording stays on your computer. Check permission to share meeting content before approving. API charges and model context limits apply.

## Architecture

```mermaid
flowchart TD
    UI["Studio in the browser"] <-->|"Upload, review and export"| API["Local FastAPI server"]
    API <-->|"Audio and transcript"| ASR["faster-whisper on CPU"]
    API -->|"Save"| Disk["Local recordings, transcripts and notes"]
    API <-->|"Transcript excerpts"| Local["Local notes"]
    API <-->|"Only with approval"| Cloud["Anthropic or OpenAI API"]
```

[Studio](src/meetinglens.py) serves [HTML, CSS and JavaScript](src/lens_ui/) through FastAPI and Uvicorn. It runs faster-whisper on the CPU with 8-bit computation and the `small` model by default. [The notes module](src/lens_notes.py) handles local extraction, provider requests and document exports. Studio needs no Node.js build step.

### Other tools in this repository

| Guide | When to use it |
| --- | --- |
| [Studio](README_STUDIO.md) | Change the speech model, port or storage paths, or install manually. |
| [Claude connection](CLAUDE_CONNECTION.md) | Select and test a credential source, including a Windows user variable. |
| [Dashboard](README_DASHBOARD.md) | Browse previous meeting reports and supporting evidence in Streamlit. |
| [Processing workbench](README_WORKBENCH.md) | Run advanced transcription profiles, speaker diarisation and analysis jobs. |
| [Intelligence engine](README_INTELLIGENCE.md) | Analyse long transcripts in chunks with local Ollama or approved Claude access and reuse checkpoints. |

## Privacy and storage

Studio is a single-user app. Keep it bound to `127.0.0.1`. Studio does not encrypt or automatically delete meeting files.

| Default location | Contents |
| --- | --- |
| `data/studio/` | Uploaded recordings, edits, notes and job state |
| `data/output/_studio/` | New transcript JSON files |
| `data/output/` | Studio also discovers earlier runs containing `transcript.json` |

Keep `.env`, `data/`, virtual environments and exported meeting files out of Git. **Git ignore rules do not prevent OneDrive synchronisation.** If the project is in a synced folder, set `MEETINGLENS_DATA_DIR` and `MEETINGLENS_OUTPUT_DIR` to approved absolute paths outside it before processing sensitive recordings.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Claude returns HTTP 401 | Choose **Check Claude settings**, select the intended key source, then **Test connection → Save settings**. The test checks model access without sending meeting content. Review and approve the request again. |
| The first conversion takes time | Check the terminal for model download activity. Try a smaller model under **Settings** for a short test. |
| A conversion was interrupted | Retry it from the beginning in Studio. Use the transcription CLI for checkpoint-based recovery. |
| A long transcript exceeds the provider limit | Try local excerpts or use the [intelligence engine](README_INTELLIGENCE.md) for chunked analysis. |

## Development checks

After the first launch, run the Studio checks from the repository root in PowerShell.

```powershell
$python = ".\.venv-lens\Scripts\python.exe"
& $python -m pip check
& $python -m unittest discover -s tests -p "test_lens_studio.py" -v
& $python -m unittest discover -s tests -p "test_claude_connection.py" -v
```

The tests use synthetic data and simulated provider responses. For an end-to-end local check, convert the practice WAV, generate minutes and open the downloaded Word document.

## Proposed roadmap

- [ ] Bring speaker review into Studio so users can confirm names before generating minutes.
- [ ] Add resumable Studio conversions for long recordings.
- [ ] Flag notes that need refreshing after transcript edits.
- [ ] Run the offline regression tests on pull requests with GitHub Actions.

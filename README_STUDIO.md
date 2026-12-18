# MeetingLens • quick start

Extract the ZIP into a writable folder. Use the existing MeetingLens project root if you want to see its previous transcripts. Merge the src and tests folders. This package uses new filenames. It leaves the Streamlit dashboard and advanced workbench available through their previous launch command.

## Windows

1. Install 64-bit Python 3.11 or 3.12 if you don't have either.
2. Double-click **Start MeetingLens.bat**. It creates a dedicated environment called .venv-lens, installs the dependencies once and launches the local app. Leave its console open. If the browser doesn't open, visit http://127.0.0.1:8765.
3. Choose a recording or drag it onto Home, then click **Convert**. The first conversion downloads the selected speech model if needed. Internet access is needed for setup and uncached models. After setup the local modes work with cached files.
4. Click a timestamp to listen where supported. Use the pencil next to a line to correct it. Download TXT or Word. The original text remains available.
5. Click **Create notes** and select Teams summary, Minutes of meeting or Ask Claude or ChatGPT. Each result gets a tab. Review or edit the text before copying, downloading or sharing.
6. Close the server with Ctrl+C after jobs finish. Relaunch with the same batch file.

To try the interface immediately, open the clearly labelled Product pilot review example. To test a conversion, choose Help → Download practice recording and convert the WAV file. It is a short synthetic conversation. The bundled example transcript uses the script, so a real conversion may have different wording.

## Generating and sharing notes

- Local mode for Teams and minutes selects original excerpts using English keywords. It can miss important actions or include irrelevant lines. For polished, rewritten minutes, choose Claude or OpenAI in Generate with. Check any names, statements, dates and assignments against the recording.
- For direct AI output, open Settings, expand Claude API or OpenAI API, enter the corresponding provider key and save. Existing ANTHROPIC_API_KEY and OPENAI_API_KEY values in the project .env or process environment are also read at launch. No API keys are included. The selected model ID is editable. Use one available to your API account.
- Keys supplied in the interface live in the local server process until stopped. The web app shows whether a key is configured. It does not check the key with the provider until you generate notes. This app uses provider APIs and does not sign into the consumer chat websites.
- Every external generation requires approval. It sends your request and the entire timestamped transcript to the selected API in a single request. Audio stays on your machine. Only use approved data. API charges may apply. Text exceeding a provider's context limit can fail. The app does not silently truncate or switch providers.
- To share a Teams summary, choose Open in Teams, enter the recipient's work email and check the draft. The app opens a Teams chat link containing the message. Review the recipient and select Send inside Teams. Draft links can appear in browser history. For sensitive messages, long links or clients that don't prefill the text, use Copy and paste it into the chat.
- Notes reflect the transcript as it was when they were created. Generate fresh notes after a correction. Downloads use the currently saved wording.

## Storage and compatibility

Local, single-user app. Keep it on loopback. Audio and video files up to 2 GB are copied to data/studio, alongside original filenames, notes, edits and job state. New transcript JSON lives under data/output/_studio. Earlier transcript.json files under data/output can be opened without copying the recordings. Playback for those earlier transcripts stays in the original tools. The app has no automatic deletion or encryption. Use approved storage and exclude data/, .env and .venv-lens/ from Git and unwanted sync.

Direct local conversion uses faster-whisper on CPU (int8, default small), one recording at a time, with language detection. Decoder version 16.1.0 is pinned for compatibility. Media support depends on the codec, and browser playback support can differ from decoder support. Long meetings may require substantial RAM. Model and processing time vary by device. Interrupted conversions can be retried from the beginning. Use the previous workbench for advanced profiles, diarization, previous analysis reports and checkpoint workflows.

Optional .env values include MEETINGLENS_MODEL, ANTHROPIC_MODEL, OPENAI_MODEL, MEETINGLENS_PORT, MEETINGLENS_OUTPUT_DIR and MEETINGLENS_DATA_DIR. Use a full path for directory settings. Set MEETINGLENS_NO_BROWSER=1 to start without opening a browser. If a managed network blocks direct provider requests, consult your IT team. The API adapters use direct connections without automatic proxy or redirect handling.

## Manual setup and checks

From the extracted project root, using a separate Python 3.11 or 3.12 environment:

    python -m pip install -r requirements-studio.txt
    python -m pip check
    python -m unittest discover -s tests -p "test_lens_studio.py" -v
    python src/meetinglens.py

Run the previous dashboard separately with its original environment and command if desired. No Node.js, Streamlit or Ollama installation is needed for the new interface.

## Verification

The app was tested under Linux and Chromium using a clean environment, a synthetic WAV and an MP4 with the tiny.en model. Tests also cover edits, downloads, local notes, old transcripts, cloud consent, simulated Claude/OpenAI responses and incomplete output. The Windows batch launcher, live provider billing/credentials and actual Teams delivery were not exercised. No user recording is included.

The interface uses Inter and Lucide. The applicable licence texts are in src/lens_ui. The practice recording was synthesised with Flite. The app uses the OpenAI Responses API, Anthropic Messages API and Microsoft Teams chat deep links.

# MeetingLens Studio • Claude connection update

Before restarting, copy any unsaved prompt to a private location. Stop the server with Ctrl+C. Extract this patch into the existing MeetingLens project root. Merge folders and replace the four supplied source files. Restart Start MeetingLens.bat and refresh the browser. No reinstall is needed. The patch does not contain credentials or touch meeting data.

1. Open Settings → Claude API. If a Claude request fails with HTTP 401, Check Claude settings opens the same panel and preserves the prompt.
2. Choose a key source. For a Windows user-level ANTHROPIC_API_KEY, select Windows user variable. If your working key lives in the .env file beside the launcher, select Project .env. To try a different key just for this session, select Enter a key for this session and paste only the key.
3. Choose Test connection. This checks the selected model through Anthropic’s GET /v1/models/{model_id} endpoint. It sends the selected credential and model ID to Anthropic without a transcript, audio, prompt or generation request. A successful lookup does not verify billing or generation limits.
4. Choose Save settings after a successful test. Open the existing meeting, review the request, check the approval box again and choose Generate notes. A failed request is never retried automatically.

The app reads each source at launch. The inherited environment has priority over the project .env by default. The Windows user setting can differ from what a running terminal or Explorer session inherited. No alternate key is tried automatically. Source selections and manually entered keys apply only until the server stops. To refresh a stale inherited variable in PowerShell, run the following from your project folder if your Windows user variable contains the working key.

    $env:ANTHROPIC_API_KEY = [Environment]::GetEnvironmentVariable("ANTHROPIC_API_KEY", "User")
    & ".\Start MeetingLens.bat"

If HTTP 401 persists, confirm that the credential is a current Claude Developer API key for the direct Anthropic API. Use https://platform.claude.com/keys/api-keys to manage keys. Use an approved key for the meeting. Do not share keys or .env files. A 403 can indicate access restrictions and a 404 can indicate a model availability issue. A network error can mean that an approved network connection is needed.

The regression tests use simulated responses. Real Windows key contents and provider account status were not accessed.

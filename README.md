# Prosody Lab

Prosody Lab is an English voice agent for one speaker at a time. It uses pitch, energy, pauses and conversation history to decide when to listen, acknowledge or answer. You can interrupt a spoken reply or run the acoustic dashboard locally without a Groq account.

## Quick start on Windows

If the project is already set up, open PowerShell in the folder containing `main.py` and run `.\start-groq.ps1`. Open [Prosody Lab on port 8011](http://127.0.0.1:8011), click **Start voice chat with Groq**, and allow microphone access. Ask a question and **pause with the microphone still on**. Pressing **Stop** cancels the reply.

## First-time setup

Use Windows PowerShell, Python 3.11, Chrome and a microphone. Headphones help prevent speaker audio from triggering interruptions. The project was tested with Python 3.11.5. Node.js is only needed for JavaScript tests. The browser loads the frontend directly from FastAPI.

### 1. Install the application

Open the project folder in PowerShell. Confirm that it contains `main.py`, `requirements.txt` and `web\`. Run these commands once on a fresh checkout.

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

If `.venv` already exists, skip its creation. The commands use the environment's Python directly, so activation is optional. If `python` is unavailable and the Windows Python launcher is installed, use `py -3.11 -m venv .venv`.

### 2. Configure Groq for spoken conversations

Create a [Groq API key](https://console.groq.com/keys). Copy the template only if you do not already have a private `.env` file.

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
notepad .env
```

Replace the placeholder below with your key in `.env`, save the file and close the editor.

```dotenv
GROQ_API_KEY=replace_with_your_key
```

Keep the real key out of [`.env.example`](.env.example) and source control. [config.py](config.py) checks the process environment first, then the project’s `.env`. A nonempty `GROQ_API_KEY` in PowerShell takes precedence. The launcher also offers a private prompt if neither source contains a key.

### 3. Start the server

```powershell
.\start-groq.ps1
```

Leave the terminal running. Open [http://127.0.0.1:8011](http://127.0.0.1:8011) in Chrome. If a verified Prosody Lab instance already owns the port, the launcher prints its URL and exits. To stop the server, press **Ctrl+C** in the terminal that started it.

If PowerShell blocks the launcher, start the server directly after configuring `.env`.

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8011
```

### 4. Make your first call

1. Check **Use Groq for microphone speech** and **Speak answers**. Both are selected by default when a key is configured, unless this browser remembers local mode.
2. Optionally check **Play backchannels** to hear short listening cues such as “Mm-hmm” during longer stories.
3. Click **Start voice chat with Groq** and grant microphone permission.
4. Ask “What is the capital of Japan?” Pause until the agent answers. Then ask “What country is that city in?” to check conversation memory.
5. Click **Stop** when finished. Starting again clears conversation history and speaker calibration.

### Run locally without a key

Skip the Groq configuration and launch FastAPI directly.

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8010
```

Open [http://127.0.0.1:8010](http://127.0.0.1:8010). Both ports run the same app. If a key is present, **uncheck Use Groq for microphone speech** to keep speech local. The browser remembers this choice.

- **Run demo** sends a synthetic signal to the local analyzer. Watch for a higher, louder, faster signal after ten seconds. The demo produces no spoken answer.
- **Start local microphone** displays pitch, energy, pauses and rhythm. Sustain a vowel, raise your pitch, pause for one second and speak again.
- **Compare sample delivery plans** shows how preset acoustic inputs change the recommended response.
- **Preview acknowledgment** cycles through three cached clips without sending microphone audio.

### Enable expressive speech and regenerate clips

The app tries Groq Orpheus for replies. If synthesis fails, the Windows worker uses an installed System.Speech voice for the rest of that microphone session. Restart the microphone to retry Orpheus. The fallback changes speed and pauses but has less control over vocal expression.

If Groq reports that Orpheus requires acceptance, an organization administrator can review the [Orpheus terms](https://console.groq.com/playground?model=canopylabs%2Forpheus-v1-english). Once access is enabled, run the following command with the key in `.env` or the shell environment.

```powershell
.\.venv\Scripts\python.exe prepare_clips.py
```

Refresh the dashboard. [prepare_clips.py](prepare_clips.py) generates missing Orpheus clips for three fixed phrases. The browser uses the bundled Windows Zira recordings until the entire Orpheus set is available. This step is optional for full spoken answers.

## How the agent is built

The browser controls turn timing and playback. FastAPI analyzes audio continuously on the local machine and sends selected segments to Groq when enabled.

```mermaid
flowchart TD
    Mic[Browser microphone] --> Capture[AudioWorklet]
    Capture -->|WebSocket /audio| DSP[Local pitch, energy and speech detection]
    DSP --> Profile[Rhythm and speaker profile]
    Profile --> Turns[Browser turn controller]
    Capture --> Turns
    Turns -->|POST /api/turn| Whisper[Groq Whisper]
    Whisper --> Fusion[Align words and acoustic measurements]
    Turns --> Fusion
    Fusion --> Model[Groq GPT OSS 20B]
    Model --> Decision{Wait, acknowledge or answer}
    Decision -->|Wait| Turns
    Decision -->|Acknowledge| Clips[Cached audio]
    Decision -->|Answer| Voice[Orpheus or Windows speech]
    Clips --> Player[Browser playback]
    Voice --> Player
    Turns -->|Lower volume or cancel| Player
```

### Build and verify each component in order

1. **Capture audio.** [web/app.js](web/app.js) requests mono input with echo cancellation and automatic gain control disabled. [web/capture.js](web/capture.js) converts samples into 16 kHz signed PCM16. Send 1,600 samples per WebSocket message. Each 100 ms packet must contain 3,200 bytes. Check that the waveform moves while speaking.
2. **Measure speech.** [main.py](main.py) creates an [Analyzer](prosody.py) per WebSocket. Split each packet into five 20 ms frames for WebRTC voice detection. Use Praat to estimate pitch from 65–500 Hz and NumPy to calculate RMS energy in dBFS. Confirm that silence shows no stable pitch and that pitch rises with a spoken slide.
3. **Learn a baseline.** [speaker.py](speaker.py) uses rolling medians over 60 seconds. Calibration needs 50 usable blocks with valid pitch, at least four speech frames, energy above −55 dBFS and no near-clipping. Compare the most recent second with the baseline. Pitch changes use semitones and energy changes use dB. Long silence can return the profile to calibration.
4. **Detect turns.** [web/turns.js](web/turns.js) retains up to 300 ms before speech onset. [web/duplex.js](web/duplex.js) starts with 560 ms of silence and adjusts to typical pauses within speech plus 180 ms, bounded to 480–1,100 ms. Segments also close at 30 seconds or on Stop. Only eligible completed turns trigger playback.
5. **Transcribe and align.** [language.py](language.py) wraps audio in an in-memory WAV and requests English word timestamps from [Whisper Large V3 Turbo](https://console.groq.com/docs/speech-to-text) using `whisper-large-v3-turbo`. [fusion.py](fusion.py) aligns each word with 100 ms acoustic blocks. Keep empty slots for unreliable readings so timestamps stay aligned. Words at least 4 dB above the segment median are possible emphasis candidates.
6. **Interpret and answer.** Send the transcript, acoustic summary and recent context to [GPT OSS 20B](https://console.groq.com/docs/structured-outputs) using `openai/gpt-oss-20b`. Validate intent, completeness, possible tone and pace requests with Pydantic. For spoken turns, the same model call normally returns a short answer. Local rules wait on unfinished thoughts, favor calm delivery for frustration and prioritize explicit speed requests.
7. **Play listening cues.** [web/backchannels.js](web/backchannels.js) can request a provisional interpretation after 2.4 seconds of usable speech. It considers a cached cue after three seconds if the statement is unfinished and a suitable 250–450 ms gap appears. Suppress questions, stale results and unsuitable cues. Leave at least eight seconds between acknowledgments. Partial results stay out of conversation history.
8. **Synthesize phrases.** [replies.py](replies.py) splits answers into phrases of up to 180 characters. Use [Orpheus](https://console.groq.com/docs/text-to-speech/orpheus) with `canopylabs/orpheus-v1-english` or the reusable [Windows voice worker](speak.ps1). [web/replies.js](web/replies.js) prepares the next phrase during playback. Slow, normal and fast delivery use 0.90×, 1.00× and 1.07× playback with planned gaps of 420, 240 and 150 ms respectively.
9. **Handle interruptions.** Keep the microphone active. When speech overlaps an answer, reduce playback volume to 12%. Four qualifying speech blocks in one overlap cancel the reply. Short recognized listener cues stay out of conversation history. Ignore obsolete response revisions and retain only fully played assistant phrases in dialogue context.

### API reference

| Route | Purpose |
| --- | --- |
| `GET /api/config` | Reports key presence and availability of the complete Orpheus clip set. It does not validate the key or model permissions. |
| `GET /api/examples` | Returns sample delivery recommendations without inference. |
| `WS /audio` | Receives binary PCM packets and returns local acoustic measurements. |
| `POST /api/turn` | Receives base64 audio, aligned readings and context. Returns a transcript, interpretation and optional answer. |
| `POST /api/reply` | Generates an answer separately if the combined response lacks one. |
| `POST /api/speech` | Returns WAV audio and identifies the provider in the `X-Voice` header. |

## Privacy, usage and measurement limits

- In local mode and demo mode, microphone audio stays on the computer. With Groq enabled, selected speech segments, delivery measurements and recent context go to Groq. The API key stays on the server. Keep the server bound to `127.0.0.1`.
- The app keeps up to three recent user segments for interpretation and sends up to six prior dialogue messages for replies. It displays ten recent results. It does not save microphone recordings or transcripts to disk. Cached acknowledgment WAVs contain fixed phrases.
- Early analysis can start once per turn after 220 ms of silence. Resuming speech discards the provisional result. Backchannels can submit up to six seconds of recent audio per check. Both features can increase Groq usage, even when a request is canceled.
- Acoustic pace estimates energy pulses per active second. Speaking WPM uses the interval from the first word to the last, while articulation WPM excludes gaps between words. A speech burst ends after 200 ms of quiet. The dashboard compares it with the last 30 completed bursts.
- Tone and emphasis are estimates. Noise, microphone placement and speech detection delays affect measurements. Restart when changing speakers. The agent adapts delivery without cloning the speaker’s voice.
- **First audio** measures from the estimated end of speech to the browser’s first playback event. It excludes hardware delay. Model work can overlap with pause detection, so the displayed stage times need not add up to the total.

## Testing

Install the test dependencies in the same virtual environment. The test requirements include the application dependencies. Use Chrome and Node.js for the browser and JavaScript checks. Node.js 24 was used during development.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m unittest -v
node --test test_backchannels.mjs test_duplex.mjs
```

The browser test expects **port 8010**. Start the local server on that port as shown above if it is not running. In a second PowerShell terminal, run the following command from the project directory.

```powershell
.\.venv\Scripts\python.exe browser_check.py
```

Automated checks use synthetic input and mocked Groq responses. They require no live credentials. Use the following checks to evaluate real conversations separately.

| Try this | What to watch for |
| --- | --- |
| Speak naturally for five voiced seconds, then say “That’s amazing” softly and again with excitement. | The profile reaches Tracking. Pitch and energy changes reflect your delivery. |
| Tell a story for 15 seconds with brief pauses between clauses. | Acknowledgments are occasional and stop when you resume. Some pauses will be skipped. |
| Pause after “I was thinking that…” and finish the sentence. | The agent should give you time to finish. Record any premature reply. |
| Say “Please speak slowly. What is the capital of Japan?” | The answer should identify Tokyo and use slower playback if the request is recognized. |
| Say “Mm-hmm” during an answer, then interrupt a later answer with “Wait, explain that more simply.” | A brief cue should allow playback to continue. Sustained speech should stop it and start a new turn. |

For a broader evaluation, compare fixed delivery, adaptive delivery and adaptive delivery with backchannels across 30 consented conversations with at least five speakers. Include noise, echo and mid-sentence corrections. Measure median and 95th-percentile response latency, interruption delay, premature replies, missed cues and listener ratings. The original targets were a median reply below 1.5 seconds, fewer than 5% premature replies and at least 85% appropriate acknowledgments. These are evaluation goals, not measured guarantees.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Port 8011 is busy | Open the URL printed by the launcher. If another application owns the port, run `.\start-groq.ps1 -Port 8012` and open [port 8012](http://127.0.0.1:8012). |
| Only the acoustic dashboard runs | Check `.env` and the shell’s `GROQ_API_KEY`, refresh the page and enable Groq. A remembered local-only setting keeps uploads off. |
| You see text but hear no answer | Stop the session, enable **Speak answers**, restart and leave the microphone on after speaking. Check the browser tab, audio output and reply status. An incomplete thought may keep the agent listening. |
| The microphone is silent | Allow microphone access for the exact localhost address. Check the Windows input device and try the local waveform test. |
| Windows voice appears instead of Orpheus | Check model access and Groq usage limits. Restart the microphone after resolving the issue. |
| The agent interrupts itself | Use headphones, reduce speaker volume and move the microphone away from the speakers. |
| Groq reports a rate limit | Wait before retrying. Disable backchannels to reduce extra interpretation requests. |

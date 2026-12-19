# Prosody Lab

Live acoustic analysis, a session-local speaker profile and optional English transcription and intent analysis. The browser streams 16 kHz mono PCM to a local Python server. Local mode requires no API key.

## Start a voice conversation

With a Groq key configured, click **Start voice chat with Groq**, allow microphone access and ask a question. Pause with the microphone still on. **Stop** ends the session and cancels spoken replies. Groq receives speech, delivery measurements and recent context. Unchecking Groq selects local analysis only and remembers that choice in this browser.

## Part 7 — Full-duplex listening and response timing

Enable **Use Groq for microphone speech** and **Speak answers**. The microphone stays active as the agent speaks. Try saying “mm-hmm” briefly during an answer, then interrupt a longer answer with another question.

- The browser lowers playback to 12% on detected overlap. Four speech blocks above the energy threshold in the same turn cancel playback. Short listener acknowledgments restore the volume and stay out of the dialogue. A recognized stop command cancels the reply. Silence detection, echo and recognition errors can still cause missed or false interruptions. Headphones help.
- The silence threshold starts at 560 ms and adapts to the median of recent pauses within speech plus 180 ms, bounded to 480–1100 ms. Timing uses 100 ms audio packets.
- With spoken answers enabled, analysis can start once per turn at 220 ms of silence. The result is held until the end of the turn. Resuming speech discards it, but the provider may already have processed the extra request. Short overlaps wait for the normal boundary. Completed turns normally combine classification and answer generation in one model call after transcription.
- **First audio** measures from the estimated end of detected speech to the first browser playback event. It excludes hardware output delay. Pause and model work can overlap, so the stage durations do not add up to the total. The server reuses Groq connections and starts a reusable Windows speech worker on demand.

## Part 6 — Adaptive spoken replies

Start the [Groq dashboard](http://127.0.0.1:8011) with `.\start-groq.ps1`. Check **Use Groq for microphone speech** and **Speak answers** before starting the microphone. Backchannels are independent. Use headphones to minimize feedback. Try “Please speak slowly. What is the capital of Japan?” Pause for the answer, then ask “What can I see there?”

- Only completed thoughts at a detected pause trigger answers. GPT OSS 20B receives the current transcript, the selected style and pace, and up to six prior messages. This adds Groq usage. Only fully played assistant phrases enter this history.
- The dashboard shows the text and sends short phrases to [Groq Orpheus](https://console.groq.com/docs/text-to-speech/orpheus) with vocal directions where applicable. If synthesis fails, Windows uses the installed System.Speech voice for the rest of the session. Restart the microphone to retry Orpheus. The fallback adapts wording, rate and pauses, with less control over vocal expression.
- Browser playback preserves pitch and uses 0.90×, 1.00× or 1.07× speed. The planned gaps are 420, 240 or 150 ms. Generating the next phrase can extend a gap. The first phrase waits for transcription, analysis, answer generation and synthesis.
- Speaking again cancels pending playback. Stop ends the session and suppresses late replies. The transcript may still finish processing. Background sound or speaker echo can trigger a false interruption.

## Part 5 — Listening acknowledgments

Select **Preview acknowledgment** to cycle through the three cached clips locally. With a configured key, enable **Use Groq for microphone speech** and **Play backchannels** before starting the microphone. Use headphones and describe something for several seconds, pausing between clauses. Stop releases the microphone and cuts off playback. Demo mode never submits speech or plays acknowledgments automatically.

When enabled, the browser submits provisional excerpts of up to six seconds to the same Groq analysis endpoint after 2.4 seconds of usable speech and at most once per additional 3.5 voiced seconds. This increases Groq usage. Partial results never enter transcript history. The agent can miss opportunities if network responses arrive late.

Playback requires at least three seconds of usable speech, a recent unfinished statement, and a pause in the 250–450 ms range adjusted for typical gaps. Rising pitch, questions, uncertain completion, explicit pace requests and signs of concern suppress the cue. The listener cancels on resumed speech and enforces eight seconds between acknowledgments. This is a heuristic and can misjudge a pause.

The included fallback clips were synthesized with Windows Zira. Once an organization administrator has accepted the [Groq Orpheus terms](https://console.groq.com/playground?model=canopylabs%2Forpheus-v1-english), run `.\.venv\Scripts\python.exe prepare_clips.py` to generate the three fixed prompts using Groq. Refresh the page to use the new set. The generator skips existing Groq clips.

## Part 4 — Meaning and delivery

Open **Compare sample delivery plans** for an offline comparison using preset inputs. For live analysis, enable Groq as described below. Speak naturally for five voiced seconds, pause until the profile shows Tracking, then try the same sentence with different deliveries. The dashboard shows acoustic evidence, a possible tone, and a recommendation to wait or respond with a particular style and pace.

- Each segment carries one reading per 100 ms of audio, including empty slots for unreliable blocks. The baseline comes from speech onset. Comparisons require four usable blocks and a calibrated profile. The final pitch change uses four consecutive usable blocks.
- Whisper timestamps align words to block centers. A word at least 4 dB above the segment median is marked as potentially emphasized. Timestamps, microphone gain and background noise can affect this estimate.
- In Groq mode the model receives a compact acoustic summary alongside the transcript, recent context and speaking rates. Tone is tentative. Local rules prioritize waiting on an incomplete thought and honor recognized explicit pace requests for that reply. A missing model result leaves the transcript and acoustic evidence available.
- Enable **Speak answers** to apply these recommendations to replies.

## Part 3 — Speech and meaning

After installing the dependencies below, copy [.env.example](.env.example) to `.env` in the project root. Paste your [Groq key](https://console.groq.com/keys) after `GROQ_API_KEY=` in the private copy. Git ignores `.env`. Both servers prefer an existing nonempty environment variable over the file.

Run `.\start-groq.ps1` in PowerShell. It prompts privately if the key is missing. Open [the Groq-enabled dashboard](http://127.0.0.1:8011), check **Use Groq for microphone speech**, then start the microphone. Press Ctrl+C to stop the server.

- With the checkbox off, or in the demo, audio stays local. With it on, Groq receives microphone segments and the latest transcript with up to three previous speech segments. Provider usage may incur charges. The key stays on the server.
- The app buffers up to 300 ms before detected speech. It finalizes segments at an adaptive silence boundary, at the 30-second limit or on Stop. It skips segments with fewer than two speech-positive 100 ms blocks. These are acoustic boundaries and may split an unfinished thought.
- [Groq Whisper Large V3 Turbo](https://console.groq.com/docs/speech-to-text) supplies word timings relative to each clip. Speaking WPM includes gaps between the first and last words. Articulation WPM uses the combined word intervals. Short samples can be noisy.
- [GPT OSS 20B on Groq](https://console.groq.com/docs/structured-outputs) classifies intent and completeness and summarizes the latest speech.
- The dashboard shows ten recent results. Stop lets submitted work finish. Starting again clears context and stops displaying prior requests. The server keeps no transcript or audio files.

## Speaker profile

Run the demo for 16 seconds. At 10 seconds the tone becomes faster, louder and higher. Watch the Change column as the recent measurements diverge from the baseline.

- Calibration needs 50 usable 100 ms blocks within the last minute. Each requires detected pitch, at least four speech frames, energy above −55 dBFS and no near-clipping. Long silence can return the profile to calibration.
- Pitch and energy use rolling medians. Recent values need three usable blocks in the last second and a usable current block. Pitch changes are in semitones. Energy changes are in dB.
- Pace counts rises and falls of at least 5 dB separated by at least 120 ms, divided by seconds of detected speech above −55 dBFS. The five-second and minute windows need at least one and five active seconds respectively and two peaks. This estimates acoustic rhythm. Word and syllable counts remain unverified.
- A burst spans speech including internal gaps shorter than 200 ms. The current duration is compared with the median of the last 30 completed bursts.
- Each WebSocket gets its own profile. The dashboard retains the final snapshot until the next run. Changing speakers requires restarting the session.

## Run on Windows

From the project directory in PowerShell, install once if the virtual environment is missing.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
```

Start the server with the following command.

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8010
```

Open [Prosody Lab](http://127.0.0.1:8010) in Chrome. Run demo generates a silent test signal for the analyzer. For a live check, stop the demo, start the microphone and grant browser access. Sustain a vowel, slide upward, pause for one second, then speak again. Look for a rising pitch trace, a drop in energy and an updated median pause when speech resumes. Stop releases the microphone. Restarting resets the session.

## Verify

With the server running, use a second PowerShell window.

```powershell
.\.venv\Scripts\python.exe -m unittest -v
node --test test_backchannels.mjs test_duplex.mjs
.\.venv\Scripts\python.exe browser_check.py
```

The browser test requires installed Chrome and uses a simulated microphone. The tests use synthetic tones, silence and mocked Groq responses. They require no credentials and do not measure live provider accuracy or latency.

## Measurement limits

- WebRTC VAD runs on 20 ms frames. Its short delay before declaring silence can shorten measured pauses. Leading silence is ignored. Long breaks count as gaps.
- Praat estimates pitch over 100 ms blocks within 65–500 Hz. Unvoiced sounds and noise can cause missing or incorrect readings. Pitch is independent of the voice detector.
- Energy is digital RMS in dBFS with a floor of −120. The chart clips below −90. Speech share is the fraction of frames flagged as speech in the last ten seconds or since startup, whichever is shorter.

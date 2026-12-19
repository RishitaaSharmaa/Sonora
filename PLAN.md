# Adaptive voice agent

Build an English browser prototype for one speaker at a time. Keep a consistent assistant voice and adapt its wording, pace, pauses and expressiveness. Use Groq for every hosted model. Process timing locally so listening continues during network requests and playback.

## Model choices

| Task | Starting point | Check before integrating |
| --- | --- | --- |
| Transcription | [Groq Whisper Large V3 Turbo](https://console.groq.com/docs/speech-to-text) (`whisper-large-v3-turbo`) | Compare timestamp alignment and errors on fast speech against Whisper Large V3. |
| Meaning and response | [Groq-hosted GPT OSS 20B](https://console.groq.com/docs/models) (`openai/gpt-oss-20b`) | Test unfinished thoughts, corrections and follow-up questions. Stream only final answer text to speech. |
| Speech | [Groq Orpheus](https://console.groq.com/docs/text-to-speech) (`canopylabs/orpheus-v1-english`) | Verify account access, preview status, latency and how reliably vocal directions work. |

## Build order

### 1. Test the voice first

Generate the same ten replies in neutral, lively and measured versions. Try punctuation, phrasing and supported vocal directions. Compare with small pitch-preserving playback speed changes (initially 0.95–1.05×). Listen for artifacts and measure actual phrase durations. Pick one voice and keep only controls that listeners can reliably distinguish. Exact pitch matching is outside the MVP.

### 2. Establish a baseline conversation

- Capture microphone audio with browser echo cancellation. Use AudioWorklet and a WebSocket to send timestamped 20 ms mono audio frames to a Python FastAPI server. Keep the Groq key on the server.
- Detect speech locally and buffer each utterance in memory. Start with push-to-talk, then automate turn detection. Send utterance audio to Whisper, pass the transcript and recent dialogue to GPT OSS, and synthesize the first complete phrase while the rest is generated.
- Tag audio and requests with turn IDs. On interruption, stop playback immediately, cancel outstanding work and ignore stale packets. Track which phrases were heard so the next response can recover naturally.
- Record timing at speech end, transcript arrival, first answer phrase and first audible audio. Keep raw audio and transcripts out of persistent logs by default.

### 3. Decide when to listen, acknowledge or answer

Run two paths concurrently. The audio path measures voice activity, pause length, pitch movement and relative energy using signal processing. The language path uses Whisper timestamps to estimate speaking rate and GPT OSS to judge whether the thought is complete. For long turns, request a provisional transcript at a meaningful pause. Reconcile it with the final transcript and discard stale predictions. Track extra transcription cost per conversation.

| Evidence | Action |
| --- | --- |
| User pauses after “because…” or while searching for a word | Hold the turn open. Start with 900–1,300 ms and extend for habitual long pauses. |
| User has spoken for several seconds, pauses at a clause boundary and appears to be continuing | Consider a quiet cached “mm-hmm” in a 250–450 ms gap. Skip it if the opportunity passes. |
| Complete request followed by silence | Start with a 450–650 ms end-of-turn threshold. Answer directly and suppress any queued acknowledgment. |
| User resumes speech | Cancel pending audio. During playback, distinguish sustained speech or an explicit stop from a brief listener acknowledgment. |

These windows are tuning hypotheses. If meaning is uncertain, skip the backchannel. Pre-generate and review several clips in the selected Orpheus voice. Begin with an eight-second cooldown, avoid repeating clips and avoid agreement cues when someone is describing a problem. Keep backchannels separate from full assistant turns.

### 4. Adapt delivery to the individual

Establish a rolling baseline over recent clear speech. Compare words per voiced second, typical pauses, pitch range and energy with that speaker’s baseline. Start neutral and ignore unreliable measurements in noise. Use these cues as hints alongside the words and conversation history. Explicit requests such as “slow down” take priority.

- Fast, excited storytelling gets shorter phrases and a slightly quicker, warmer delivery.
- Fast speech about a frustrating issue gets a concise, steady response with one practical next step.
- Hesitant speech gets longer thinking time and one question at a time.

Pass a compact style instruction to the language model. Apply measured speed and inter-phrase spacing in the audio player. Smooth changes across turns and allow users to disable adaptation or backchannels independently.

### 5. Evaluate before expanding

Collect 30 consented test conversations across at least five speakers. Include long pauses, mid-sentence corrections, short questions, interruptions, noise and speaker echo. Label acceptable acknowledgment windows and true turn endings. Compare fixed delivery, adaptive delivery alone and adaptive delivery with backchannels in randomized listening tests.

| Initial target | Measurement |
| --- | --- |
| Median reply under 1.5 seconds | Last user speech to first audible answer, excluding backchannels. Report p95 too. |
| p95 interruption response under 200 ms | User interruption onset to silence from the player. |
| Fewer than 5% premature replies | Fraction of user turns cut short by an answer. |
| At least 85% appropriate backchannels | Human ratings of emitted clips. Also report missed opportunities and clips per minute. |
| Improved naturalness | Compare listener preference and task success against the baseline. Review failures by speaker. |

If voice synthesis dominates latency, benchmark shorter opening phrases. If listeners find acknowledgments distracting, tighten eligibility before adding variety. Expand to telephony or other languages only after validating the relevant voice and transport.

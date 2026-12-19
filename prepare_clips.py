"""Generate only the fixed listening cues. No microphone input is used."""
import io
import wave
from pathlib import Path

import httpx
import numpy as np

from config import groq_key

PHRASES = {"mm": "Mm-hmm.", "hmm": "Hmm.", "oh": "Oh."}
OUTPUT = Path(__file__).parent / "web" / "cues"


def trim(data):
    with wave.open(io.BytesIO(data)) as source:
        rate = source.getframerate()
        if source.getsampwidth() != 2 or source.getnchannels() != 1:
            raise ValueError("Expected mono PCM16")
        samples = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(float)
    peak = np.max(abs(samples))
    active = np.flatnonzero(abs(samples) > max(peak * 0.035, 60))
    if not len(active):
        raise ValueError("Empty clip")
    samples = samples[max(0, active[0] - rate // 40):active[-1] + rate // 20]
    if not 0.1 <= len(samples) / rate <= 1.1:
        raise ValueError(f"Unexpected duration {len(samples) / rate:.2f}s")
    samples *= 18000 / peak
    fade = np.linspace(0, 1, rate // 100)
    samples[:len(fade)] *= fade
    samples[-len(fade):] *= fade[::-1]
    out = io.BytesIO()
    with wave.open(out, "wb") as dest:
        dest.setparams((1, 2, rate, 0, "NONE", "NONE"))
        dest.writeframes(samples.astype("<i2").tobytes())
    return out.getvalue(), len(samples) / rate


def main():
    key = groq_key()
    if not key:
        raise SystemExit("Set GROQ_API_KEY to generate cues.")
    OUTPUT.mkdir(exist_ok=True)
    with httpx.Client(timeout=25, headers={"Authorization": f"Bearer {key}"}) as client:
        for name, phrase in PHRASES.items():
            path = OUTPUT / f"{name}.wav"
            if path.exists():
                continue
            result = client.post("https://api.groq.com/openai/v1/audio/speech", json={
                "model": "canopylabs/orpheus-v1-english", "voice": "troy",
                "input": phrase, "response_format": "wav",
            })
            if not result.is_success:
                message = result.json().get("error", {}).get("message", "") if result.status_code == 400 else ""
                raise SystemExit(f"Groq returned HTTP {result.status_code} for {name}. " + message.replace(key, "***")[:300])
            try:
                clip, duration = trim(result.content)
            except (ValueError, wave.Error) as exc:
                print(name, str(exc))
                continue
            path.write_bytes(clip)
            print(name, round(duration, 2), "seconds")


if __name__ == "__main__":
    main()

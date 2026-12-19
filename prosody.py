"""One analyzer per 16 kHz mono PCM stream."""
from collections import deque
from statistics import median

import numpy as np
import parselmouth
import webrtcvad
from speaker import Rhythm, SpeakerProfile

RATE = 16000
FRAME = 320  # 20 ms
BLOCK = 5 * FRAME


def pitch_hz(samples):
    pitch = parselmouth.Sound(samples, sampling_frequency=RATE).to_pitch_ac(
        time_step=0.01, pitch_floor=65, pitch_ceiling=500
    )
    hz = pitch.selected_array["frequency"]
    voiced = hz[hz > 0]
    return round(float(np.median(voiced)), 1) if len(voiced) >= 3 else None


class Analyzer:
    def __init__(self):
        self.vad = webrtcvad.Vad(1)
        self.activity = deque(maxlen=500)
        self.pauses = deque(maxlen=30)
        self.gap = 0
        self.started = False
        self.rhythm = Rhythm()
        self.profile = SpeakerProfile()

    def track(self, speech):
        self.activity.append(speech)
        if speech:
            if self.gap >= 200:
                self.pauses.append(self.gap)
            self.started = True
            self.gap = 0
        elif self.started:
            self.gap += 20

    def process(self, data):
        if len(data) != BLOCK * 2:
            raise ValueError("Expected 100 ms of PCM16")
        samples = np.frombuffer(data, dtype="<i2").astype(float) / 32768
        levels = 10 * np.log10(np.maximum(
            np.mean(samples.reshape(-1, FRAME) ** 2, axis=1), 1e-12
        ))
        voiced_frames = 0
        for i, level in enumerate(levels):
            offset = i * FRAME * 2
            frame = data[offset:offset + FRAME * 2]
            speech = self.vad.is_speech(frame, RATE)
            self.track(speech)
            self.rhythm.frame(speech, level)
            voiced_frames += int(speech)

        rms = np.sqrt(np.mean(samples ** 2))
        pitch = pitch_hz(samples) if rms > 0.0001 else None
        energy = round(float(20 * np.log10(max(rms, 1e-6))), 1)
        usable = voiced_frames >= 4 and energy > -55 and np.max(abs(samples)) < 0.999
        return {
            "usable": bool(usable and pitch),
            "pitch": pitch,
            "energy": energy,
            "profile": self.profile.update(pitch, energy, usable),
            "rhythm": self.rhythm.snapshot(),
            "speech": self.activity[-1],
            "pause": self.gap,
            "median_pause": median(self.pauses) if self.pauses else None,
            "activity": round(100 * sum(self.activity) / len(self.activity)),
        }

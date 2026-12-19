"""Session-local timing and relative delivery measurements."""
from collections import deque
from math import log2
from statistics import median


class Rhythm:
    def __init__(self):
        self.frames = deque(maxlen=3000)  # 60 seconds at 20 ms
        self.bursts = deque(maxlen=30)
        self.duration = self.quiet = 0
        self.low = self.high = None
        self.since_peak = 0

    def frame(self, speech, db):
        if speech:
            self.duration += self.quiet + 20
            self.quiet = 0
        elif self.duration:
            self.quiet += 20
            if self.quiet >= 200:
                self.bursts.append(self.duration)
                self.duration = self.quiet = 0

        # Count a pulse after a 5 dB rise and fall, allowing at most one
        # every 120 ms. Gate the envelope separately from VAD hangover.
        active = speech and db > -55
        peak = False
        self.since_peak += 20
        if not active:
            self.low = self.high = None
        elif self.high is None:
            self.low = min(db, self.low if self.low is not None else -60)
            if db - self.low >= 5:
                self.high = db
        else:
            self.high = max(self.high, db)
            if self.high - db >= 5:
                peak = self.since_peak >= 120
                if peak:
                    self.since_peak = 0
                self.low, self.high = db, None
        self.frames.append((active, peak))

    @staticmethod
    def rate(frames, minimum):
        active, peaks = map(sum, zip(*frames))
        if active >= minimum and peaks >= 2:
            return round(50 * peaks / active, 1)

    def snapshot(self):
        frames = list(self.frames)
        return {
            "pace": self.rate(frames[-250:], 50),
            "baseline_pace": self.rate(frames, 250),
            "burst_ms": self.duration,
            "median_burst_ms": median(self.bursts) if self.bursts else None,
        }


class SpeakerProfile:
    def __init__(self):
        self.blocks = deque(maxlen=600)  # 60 seconds at 100 ms

    def update(self, pitch, energy, usable):
        self.blocks.append((pitch, energy) if usable and pitch else None)
        valid = [block for block in self.blocks if block]
        recent = [block for block in list(self.blocks)[-10:] if block]
        profile = {"calibration": min(100, 2 * len(valid))}
        if len(valid) < 50:
            return profile

        hz, db = map(median, zip(*valid))
        profile.update(baseline_pitch=round(hz, 1), baseline_energy=round(db, 1))
        if self.blocks[-1] and len(recent) >= 3:
            current_hz, current_db = map(median, zip(*recent))
            profile.update(
                recent_pitch=round(current_hz, 1),
                recent_energy=round(current_db, 1),
                pitch_delta=round(12 * log2(current_hz / hz), 1),
                energy_delta=round(current_db - db, 1),
            )
        return profile

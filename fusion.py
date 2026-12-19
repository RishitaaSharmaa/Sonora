"""Align acoustic evidence to a transcript and choose bounded delivery guidance."""
from math import log2
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Reading(BaseModel):
    pitch: float = Field(ge=60, le=510)
    energy: float = Field(ge=-120, le=0)


class Evidence(BaseModel):
    baseline: Reading | None = None
    blocks: list[Reading | None] = Field(max_length=300)


class Meaning(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Literal["question", "request", "statement", "correction", "greeting", "unclear"]
    summary: str
    completeness: Literal["complete", "unfinished", "uncertain"]
    possible_tone: Literal["neutral", "enthusiastic", "hesitant", "frustrated", "concerned", "uncertain"]
    requested_pace: Literal["slower", "faster", "normal", "unspecified"]
    rationale: str


def summarize(evidence, words):
    blocks = evidence.blocks if evidence else []
    voiced = [b for b in blocks if b]
    cues = {"voiced_ms": len(voiced) * 100, "comparison": "insufficient speech"}
    gaps = [round(1000 * (b.start - a.end)) for a, b in zip(words, words[1:])]
    if gaps:
        cues["longest_word_gap_ms"] = max(0, max(gaps))
    if len(voiced) < 4:
        return cues

    pitch = median(b.pitch for b in voiced)
    energy = median(b.energy for b in voiced)
    cues["comparison"] = "calibrating"
    if evidence.baseline:
        cues.update(comparison="personal baseline",
                    pitch_delta_st=round(12 * log2(pitch / evidence.baseline.pitch), 1),
                    energy_delta_db=round(energy - evidence.baseline.energy, 1))

    # Compare adjacent voiced windows so silence cannot create a false slope.
    end = max(i for i, b in enumerate(blocks) if b) + 1
    tail = blocks[end - 4:end]
    if all(tail):
        first = median(b.pitch for b in tail[:2])
        last = median(b.pitch for b in tail[2:])
        cues["final_pitch_change_st"] = round(12 * log2(last / first), 1)

    # Block centers and Whisper word times share the clip's origin, including pre-roll.
    peaks = []
    for word in words:
        levels = [b.energy for i, b in enumerate(blocks)
                  if b and word.start <= (i + 0.5) / 10 < word.end]
        if levels and median(levels) >= energy + 4:
            peaks.append((median(levels), word.word))
    cues["possible_emphasis"] = [word for _, word in sorted(peaks, reverse=True)[:3]]
    return cues


def guidance(meaning, cues):
    """The model interprets language, local rules bound the response style."""
    if meaning.completeness != "complete":
        return {"action": "wait", "reason": "The thought may still be in progress."}
    pitch = cues.get("pitch_delta_st", 0)
    energy = cues.get("energy_delta_db", 0)
    tone = meaning.possible_tone
    style, pace, reason = "conversational", "normal", "Use a neutral delivery."
    if tone in ("frustrated", "concerned"):
        style, reason = "calm and concise", "Acknowledge the concern without amplifying intensity."
    elif tone == "hesitant":
        style, pace, reason = "patient", "slower", "Give the speaker room to think."
    elif tone == "enthusiastic":
        style, reason = "warm", "Reflect the positive wording gently."
        if pitch >= 2 and energy >= 3:
            style, pace, reason = "upbeat", "faster", "Higher pitch and energy support a livelier reply."
    elif tone == "neutral" and pitch <= -2 and energy <= -3:
        style, pace, reason = "gentle", "slower", "Pitch and energy are below the speaker's baseline."
    if meaning.requested_pace != "unspecified":
        pace = meaning.requested_pace
        reason = "The speaker explicitly requested this pace."
    return {"action": "respond", "style": style, "pace": pace, "reason": reason}

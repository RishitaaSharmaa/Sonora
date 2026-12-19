"""Short spoken answers and in-memory voice synthesis."""
import asyncio
import atexit
import base64
import io
import os
from pathlib import Path
import re
import subprocess
import textwrap
import threading
from typing import Literal
import wave

import httpx
from pydantic import BaseModel, Field

from fusion import Meaning, guidance

Style = Literal["conversational", "calm and concise", "patient", "warm", "upbeat", "gentle"]
PACING = {"slower": (0.90, 420), "normal": (1.0, 240), "faster": (1.07, 150)}


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)


class ReplyRequest(BaseModel):
    text: str = Field(min_length=1, max_length=6000)
    history: list[Message] = Field(default_factory=list, max_length=6)
    meaning: Meaning
    prosody: dict[str, float] = Field(default_factory=dict, max_length=2)


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=180)
    style: Style
    local: bool = False


async def answer(client, request):
    plan = guidance(request.meaning, request.prosody)
    if plan["action"] != "respond":
        return {"phrases": []}
    style, pace = plan["style"], plan["pace"]
    prompt = (
        f"You are a helpful English voice assistant. Sound {style}. Use a {pace} pace. "
        "Answer directly in one or two short, natural sentences, up to 45 words. "
        "Use plain spoken language, no markup, directions, or role labels. "
        "Use short clauses for slower delivery. Ask one focused question if needed. "
        "Do not mention inferred emotions or acoustic measurements. "
        "If the user wants you to repeat or slow down, restate the previous answer. "
        "Do not claim to perform external actions."
    )
    response = await client.post("chat/completions", json={
        "model": "openai/gpt-oss-20b", "reasoning_effort": "low",
        "messages": [{"role": "system", "content": prompt},
                     *[m.model_dump() for m in request.history],
                     {"role": "user", "content": request.text}],
    })
    text = response.raise_for_status().json()["choices"][0]["message"]["content"]
    if not isinstance(text, str) or not text.strip() or len(text) > 1000:
        raise ValueError("Invalid answer")
    return delivery(text, plan)


def delivery(text, plan):
    rate, pause = PACING[plan["pace"]]
    phrases = [part for sentence in re.split(r"(?<=[.!?])\s+", text.strip())
               for part in textwrap.wrap(sentence, width=180, break_on_hyphens=False)]
    return {"phrases": phrases, "rate": rate, "pause_ms": pause, "style": plan["style"]}


_worker = None
_voice_lock = threading.Lock()


@atexit.register
def close_voice():
    global _worker
    if _worker is not None:
        _worker.kill()
        _worker.wait()
        _worker.stdin.close()
        _worker.stdout.close()
        _worker = None


def windows_voice(text):
    global _worker
    if os.name != "nt":
        raise RuntimeError("Windows voice unavailable")
    # Fixed script, fixed arguments. Generated text travels only through stdin.
    with _voice_lock:
        if _worker is None or _worker.poll() is not None:
            close_voice()
            _worker = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                 str(Path(__file__).with_name("speak.ps1"))],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        timeout = threading.Timer(12, _worker.kill)
        timeout.start()
        try:
            _worker.stdin.write(base64.b64encode(text.encode()) + b"\n")
            _worker.stdin.flush()
            line = _worker.stdout.readline()
            if not line:
                raise RuntimeError("Speech worker stopped")
            return base64.b64decode(line.strip(), validate=True)
        except (OSError, ValueError, RuntimeError):
            close_voice()
            raise
        finally:
            timeout.cancel()


def valid_wav(data):
    try:
        with wave.open(io.BytesIO(data)) as audio:
            return audio.getnframes() > 0 and bool(audio.readframes(1))
    except (wave.Error, EOFError, ValueError):
        return False


async def synthesize(client, request):
    if not request.local:
        direction = {"upbeat": "[cheerful] ", "warm": "[warm] ",
                     "gentle": "[warm] ", "patient": "[friendly] "}.get(request.style, "")
        try:
            response = await client.post("audio/speech", timeout=12, json={
                "model": "canopylabs/orpheus-v1-english", "voice": "troy",
                "input": direction + re.sub(r"[\[\]]", "", request.text), "response_format": "wav"
            })
            if response.is_success and valid_wav(response.content):
                return response.content, "Orpheus"
        except httpx.HTTPError:
            pass
    audio = await asyncio.to_thread(windows_voice, request.text)
    if not valid_wav(audio):
        raise ValueError("Invalid audio")
    return audio, "Windows"

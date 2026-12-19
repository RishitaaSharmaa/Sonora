from pathlib import Path
from contextlib import asynccontextmanager
import base64
from config import groq_key
from prepare_clips import OUTPUT, PHRASES
import httpx
import subprocess
from fastapi import HTTPException, Request, Response
from replies import Message, ReplyRequest, SpeechRequest, answer, synthesize
from pydantic import BaseModel, Field, constr
from language import analyze_turn
from fusion import Evidence, Meaning, guidance

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from prosody import Analyzer, BLOCK

@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(base_url="https://api.groq.com/openai/v1/", timeout=25,
                                 limits=httpx.Limits(keepalive_expiry=45)) as client:
        yield {"provider": client}


app = FastAPI(lifespan=lifespan)


class Turn(BaseModel):
    dialogue: list[Message] | None = Field(default=None, max_length=6)
    evidence: Evidence | None = None
    audio: str = Field(max_length=1280000)
    history: list[constr(max_length=1000)] = Field(default_factory=list, max_length=3)


@app.get("/api/examples")
async def examples():
    meaning = Meaning(intent="statement", summary="Reports success.", completeness="complete",
                      possible_tone="enthusiastic", requested_pace="unspecified", rationale="Example")
    return [{"label": label, "guidance": guidance(meaning, cues)} for label, cues in [
        ("Near the speaker’s usual pitch and energy", {"pitch_delta_st": 0, "energy_delta_db": 0}),
        ("Pitch up 4 semitones and energy up 5 dB", {"pitch_delta_st": 4, "energy_delta_db": 5}),
    ]]


@app.get("/api/config")
async def config():
    return {"groq": bool(groq_key()), "orpheus": all(
        (OUTPUT / f"{name}.wav").is_file() for name in PHRASES)}


@asynccontextmanager
async def groq_client(request):
    if request.headers.get("origin") != "http://" + request.headers["host"]:
        raise HTTPException(403, "Use the local dashboard.")
    key = groq_key()
    if not key:
        raise HTTPException(503, "Set GROQ_API_KEY and restart the server.")
    headers = {"Authorization": f"Bearer {key}"}
    if hasattr(request.state, "provider"):
        from functools import partial
        from types import SimpleNamespace
        yield SimpleNamespace(post=partial(request.state.provider.post, headers=headers))
    else:
        async with httpx.AsyncClient(base_url="https://api.groq.com/openai/v1/",
                                     headers=headers, timeout=25) as client:
            yield client


@app.post("/api/reply")
async def reply(request: Request, payload: ReplyRequest):
    async with groq_client(request) as client:
        try:
            return await answer(client, payload)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            raise HTTPException(502, "Reply unavailable. Your transcript is still visible.") from None


@app.post("/api/speech")
async def speech(request: Request, payload: SpeechRequest):
    async with groq_client(request) as client:
        try:
            audio, voice = await synthesize(client, payload)
        except (OSError, subprocess.SubprocessError, ValueError, RuntimeError):
            raise HTTPException(502, "Voice unavailable. Read the reply below.") from None
    return Response(audio, media_type="audio/wav", headers={
        "Cache-Control": "no-store", "X-Voice": voice})


@app.post("/api/turn")
async def turn(request: Request):
    async with groq_client(request) as client:
        return await process_turn(client, request)


async def process_turn(client, request):
    if not 0 < int(request.headers.get("content-length", 0)) <= 1_360_000:
        raise HTTPException(413, "Invalid request size.")
    try:
        payload = Turn.model_validate_json(await request.body())
        pcm = base64.b64decode(payload.audio, validate=True)
        if not pcm or len(pcm) % (BLOCK * 2):
            raise ValueError()
        if payload.evidence and len(payload.evidence.blocks) * BLOCK * 2 != len(pcm):
            raise ValueError()
    except ValueError:
        raise HTTPException(400, "Invalid speech data.") from None
    try:
        dialogue = None if payload.dialogue is None else [m.model_dump() for m in payload.dialogue]
        return await analyze_turn(client, pcm, payload.history, payload.evidence, dialogue)
    except httpx.HTTPStatusError as exc:
        detail = {401: "Groq rejected the API key.", 429: "Groq rate limit reached."}
        raise HTTPException(502, detail.get(exc.response.status_code, "Groq rejected the audio request.")) from None
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Transcription unavailable. Try again.") from None


@app.websocket("/audio")
async def analyze(ws: WebSocket):
    if ws.headers.get("origin") != "http://" + ws.headers.get("host", ""):
        await ws.close()
        return
    await ws.accept()
    analyzer = Analyzer()
    try:
        while True:
            packet = await ws.receive()
            if packet["type"] == "websocket.disconnect":
                return
            data = packet.get("bytes")
            if not data or len(data) != BLOCK * 2:
                await ws.close(code=1003)
                return
            await ws.send_json(analyzer.process(data))
    except WebSocketDisconnect:
        return


app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))

import base64
import io
import json
import os
import unittest
import wave
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from language import Word, rates
from fusion import Evidence, Meaning, guidance, summarize
from main import app


class LanguageTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, headers={"origin": "http://testserver"})
        self.pcm = bytes(32000)
        self.payload = {"audio": base64.b64encode(self.pcm).decode(), "history": ["A train"]}
        self.words = [{"word": "When", "start": 0.1, "end": 0.3},
                      {"word": "exactly?", "start": 0.6, "end": 0.9}]
        self.transcript = {"text": "When exactly?", "words": self.words}

    def send(self, handler):
        transport = httpx.MockTransport(handler)
        with patch.dict(os.environ, GROQ_API_KEY="test-only"), patch(
            "main.httpx.AsyncClient", return_value=httpx.AsyncClient(
                base_url="https://example.invalid/", transport=transport
            )
        ):
            return self.client.post("/api/turn", json=self.payload)

    def test_single_call_dialogue(self):
        self.payload["dialogue"] = [{"role":"assistant", "content":"It leaves tonight."}]
        calls = []

        def handler(request):
            calls.append(request.url.path)
            if "audio" in request.url.path:
                return httpx.Response(200, json=self.transcript)
            body = json.loads(request.content)
            self.assertIn("It leaves tonight.", body["messages"][1]["content"])
            result = dict(intent="question", summary="Asks when.", completeness="complete",
                          possible_tone="neutral", requested_pace="slower", rationale="Question.",
                          answer="At nine. Bring a ticket.")
            return httpx.Response(200, json={"choices":[{"message":{"content":json.dumps(result)}}]})

        data = self.send(handler).json()
        self.assertEqual(calls, ["/audio/transcriptions", "/chat/completions"])
        self.assertEqual(data["reply"]["phrases"], ["At nine.", "Bring a ticket."])
        self.assertEqual(data["reply"]["rate"], 0.9)
        self.assertNotIn("answer", data["meaning"])
        self.assertIn("timing", data)

    def test_transient_failure_reuses_transcript(self):
        calls = []
        def handler(request):
            calls.append(request.url.path)
            if len(calls) == 1:
                return httpx.Response(200, json=self.transcript)
            if len(calls) == 2:
                return httpx.Response(503)
            return httpx.Response(429)
        result = self.send(handler).json()
        self.assertEqual(calls, ["/audio/transcriptions", "/chat/completions", "/chat/completions"])
        self.assertIn("rate limit", result["warning"])

    def test_pipeline(self):
        meaning = dict(intent="question", summary="Asks for the train time.", completeness="complete",
                       possible_tone="neutral", requested_pace="unspecified", rationale="Direct question.")
        self.payload["evidence"] = {"baseline": {"pitch": 100, "energy": -30},
            "blocks": [None] + [{"pitch": 200, "energy": -20}] * 2 +
                      [{"pitch": 200, "energy": -26}] * 6 + [None]}

        def handler(request):
            if request.url.path == "/audio/transcriptions":
                self.assertIn(b"whisper-large-v3-turbo", request.content)
                self.assertIn(b"timestamp_granularities[]", request.content)
                with wave.open(io.BytesIO(request.content[request.content.index(b"RIFF"):])) as audio:
                    self.assertEqual(audio.getparams()[:4], (1, 2, 16000, 16000))
                    self.assertEqual(audio.readframes(16000), self.pcm)
                return httpx.Response(200, json=self.transcript)
            self.assertEqual(request.url.path, "/chat/completions")
            body = json.loads(request.content)
            self.assertEqual(body["model"], "openai/gpt-oss-20b")
            self.assertTrue(body["response_format"]["json_schema"]["strict"])
            self.assertIn("A train", body["messages"][1]["content"])
            message = json.loads(body["messages"][1]["content"])
            self.assertEqual(message["prosody"]["pitch_delta_st"], 12)
            self.assertEqual(message["prosody"]["energy_delta_db"], 4)
            self.assertEqual(message["prosody"]["possible_emphasis"], ["When"])
            self.assertEqual(message["prosody"]["longest_word_gap_ms"], 300)
            self.assertEqual(message["wpm"], 150)
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(meaning)}}]})

        result = self.send(handler).json()
        self.assertEqual(result["meaning"], meaning)
        self.assertEqual(result["guidance"]["action"], "respond")
        self.assertEqual(result["words"], self.words)
        self.assertEqual((result["wpm"], result["articulation"]), (150, 240))

    def test_misaligned_evidence(self):
        self.payload["evidence"] = {"blocks": [None]}
        self.assertEqual(self.send(lambda r: self.fail()).status_code, 400)

    def test_unreliable_or_missing_baseline(self):
        block = {"pitch": 100, "energy": -25}
        short = Evidence(baseline=block, blocks=[block] * 3)
        self.assertNotIn("pitch_delta_st", summarize(short, []))
        high = {"pitch": 200, "energy": -22}
        cues = summarize(Evidence(blocks=[block, block, high, high, None]), [])
        self.assertEqual(cues["final_pitch_change_st"], 12)
        self.assertNotIn("pitch_delta_st", cues)
        self.assertNotIn("final_pitch_change_st", summarize(Evidence(
            blocks=[block, block, None, high, high]), []))

    def test_adaptation(self):
        m = Meaning(intent="statement", summary="Reports success.", completeness="complete",
                    possible_tone="enthusiastic", requested_pace="unspecified", rationale="Positive.")
        lively = {"pitch_delta_st": 4, "energy_delta_db": 5}
        self.assertEqual(guidance(m, {})["pace"], "normal")
        self.assertEqual(guidance(m, lively)["pace"], "faster")
        m.requested_pace = "slower"
        self.assertEqual(guidance(m, lively)["pace"], "slower")
        m.requested_pace = "unspecified"
        m.possible_tone = "frustrated"
        self.assertEqual(guidance(m, lively)["style"], "calm and concise")
        for state in ("unfinished", "uncertain"):
            m.completeness = state
            self.assertEqual(guidance(m, lively)["action"], "wait")

    def test_private_by_default(self):
        with patch.dict(os.environ, GROQ_API_KEY=""), patch("config.dotenv_values", return_value={}):
            self.assertFalse(self.client.get("/api/config").json()["groq"])
            self.assertEqual(self.client.post("/api/turn", json=self.payload).status_code, 503)
        self.assertEqual(self.client.post("/api/turn", headers={"origin": "http://other"},
                                          json=self.payload).status_code, 403)

    def test_partial_failure(self):
        for error in [httpx.Response(429), httpx.Response(200, json={"choices": []})]:
            result = self.send(lambda r: httpx.Response(200, json=self.transcript)
                               if "audio" in r.url.path else error).json()
            self.assertEqual(result["text"], self.transcript["text"])
            self.assertIsNone(result["meaning"])
            self.assertIn("warning", result)

    def test_transcription_error_and_invalid_audio(self):
        result = self.send(lambda r: httpx.Response(401, text="private provider message"))
        self.assertEqual(result.status_code, 502)
        self.assertNotIn("private", result.text)
        self.payload["audio"] = "bad!"
        self.assertEqual(self.send(lambda r: self.fail()).status_code, 400)

    def test_no_speech_skips_chat(self):
        def silence(request):
            self.assertIn("audio", request.url.path)
            return httpx.Response(200, json={"text": ""})
        self.assertIsNone(self.send(silence).json()["wpm"])

    def test_overlapping_words(self):
        self.assertEqual(rates([Word(word="a", start=0, end=0.6),
                                Word(word="b", start=0.4, end=1)]), (120, 120))

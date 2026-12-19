import json
import os
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from language import wav_bytes
from main import app


class ReplyTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, headers={"origin": "http://testserver"})
        self.payload = {
            "text": "Tell me more.",
            "history": [{"role": "assistant", "content": "Tokyo is in Japan."}],
            "meaning": dict(intent="request", summary="Wants details.", completeness="complete",
                            possible_tone="enthusiastic", rationale="Excited.", requested_pace="slower"),
            "prosody": {"pitch_delta_st": 4, "energy_delta_db": 5},
        }

    def send(self, endpoint, payload, handler):
        client = httpx.AsyncClient(base_url="https://example.invalid/",
                                   transport=httpx.MockTransport(handler))
        with patch.dict(os.environ, GROQ_API_KEY="test"), patch("main.httpx.AsyncClient", return_value=client):
            return self.client.post("/api/" + endpoint, json=payload)

    def test_pace_context_and_bounded_phrases(self):
        def respond(request):
            messages = json.loads(request.content)["messages"]
            self.assertIn("slower", messages[0]["content"])
            self.assertEqual(messages[1], self.payload["history"][0])
            self.assertEqual(messages[-1]["content"], "Tell me more.")
            return httpx.Response(200, json={"choices": [{"message": {"content": "Tokyo. " + "City " * 42}}]})
        result = self.send("reply", self.payload, respond).json()
        self.assertEqual(result["rate"], 0.9)
        self.assertEqual(result["pause_ms"], 420)
        self.assertEqual(result["phrases"][0], "Tokyo.")
        self.assertTrue(all(len(p) <= 180 for p in result["phrases"]))

    def test_no_reply_for_incomplete_thought(self):
        self.payload["meaning"]["completeness"] = "unfinished"
        self.assertEqual(self.send("reply", self.payload, lambda r: self.fail()).json()["phrases"], [])

    def test_orpheus(self):
        def respond(request):
            data = json.loads(request.content)
            self.assertTrue(data["input"].startswith("[cheerful]"))
            self.assertLessEqual(len(data["input"]), 200)
            return httpx.Response(200, content=wav_bytes(bytes(3200)))
        response = self.send("speech", {"text":"x"*180, "style":"upbeat"}, respond)
        self.assertEqual(response.headers["X-Voice"], "Orpheus")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_voice_fallback(self):
        with patch("replies.windows_voice", return_value=wav_bytes(bytes(3200))) as local:
            payload = {"text":"Hello.", "style":"gentle"}
            result = self.send("speech", payload, lambda r: httpx.Response(400))
            self.assertEqual(result.headers["X-Voice"], "Windows")
            local.assert_called_once_with("Hello.")
            payload["local"] = True
            self.assertEqual(self.send("speech", payload, lambda r: self.fail()).status_code, 200)

    def test_failures(self):
        result = self.send("reply", self.payload, lambda r: httpx.Response(429))
        self.assertEqual(result.status_code, 502)
        with patch("replies.windows_voice", side_effect=OSError()):
            result = self.send("speech", {"text":"Hello", "style":"warm"}, lambda r: httpx.Response(500))
            self.assertEqual(result.status_code, 502)
        self.assertEqual(self.client.post("/api/reply", json=self.payload,
                                          headers={"origin":"http://other"}).status_code, 403)

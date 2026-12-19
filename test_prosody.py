import unittest

import numpy as np
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from main import app
from prosody import Analyzer, BLOCK, RATE
from speaker import Rhythm, SpeakerProfile


def tone(hz):
    samples = 16384 * np.sin(2 * np.pi * hz * np.arange(BLOCK) / RATE)
    return samples.astype("<i2").tobytes()


class Tests(unittest.TestCase):
    def test_calibration_and_change(self):
        profile = SpeakerProfile()
        for _ in range(49):
            profile.update(100, -30, True)
        for sample in [(None, -30, True), (400, -10, False)]:
            self.assertEqual(profile.update(*sample), {"calibration": 98})
        result = profile.update(100, -30, True)
        self.assertEqual(result["baseline_pitch"], 100)
        for _ in range(10):
            result = profile.update(200, -24, True)
        self.assertEqual(result["pitch_delta"], 12)
        self.assertEqual(result["energy_delta"], 6)
        for _ in range(600):
            result = profile.update(None, -120, False)
        self.assertEqual(result, {"calibration": 0})

    def test_pace_and_rolling_window(self):
        rhythm = Rhythm()
        for period in (25, 10):
            for i in range(250):
                rhythm.frame(True, -20 if i % period < 5 else -32)
        result = rhythm.snapshot()
        self.assertEqual(result["pace"], 5)
        self.assertEqual(result["baseline_pace"], 3.5)
        for _ in range(250):
            rhythm.frame(False, -120)
        self.assertIsNone(rhythm.snapshot()["pace"])
        self.assertEqual(rhythm.snapshot()["median_burst_ms"], 10000)

    def test_short_gap_stays_in_burst(self):
        rhythm = Rhythm()
        for active in [True] * 10 + [False] * 9 + [True] * 5:
            rhythm.frame(active, -25)
        self.assertEqual(rhythm.snapshot()["burst_ms"], 480)
        self.assertIsNone(rhythm.snapshot()["pace"])

    def test_frequency_and_level(self):
        for hz in (80, 120, 220, 440):
            result = Analyzer().process(tone(hz))
            self.assertAlmostEqual(result["pitch"], hz, delta=1)
            self.assertAlmostEqual(result["energy"], -9.03, delta=0.1)

    def test_silence(self):
        result = Analyzer().process(bytes(3200))
        self.assertIsNone(result["pitch"])
        self.assertEqual(result["energy"], -120)
        self.assertFalse(result["speech"])
        self.assertEqual(result["pause"], 0)

    def test_gaps(self):
        a = Analyzer()
        for count in (5, 15, 25):
            a.track(True)
            for _ in range(count):
                a.track(False)
            self.assertEqual(a.gap, count * 20)
        a.track(True)
        self.assertEqual(list(a.pauses), [300, 500])
        self.assertEqual(a.gap, 0)

    def test_socket(self):
        client = TestClient(app, headers={"origin": "http://testserver"})
        with client.websocket_connect("/audio") as ws:
            ws.send_bytes(tone(200))
            self.assertAlmostEqual(ws.receive_json()["pitch"], 200, delta=1)
            for _ in range(10):
                ws.send_bytes(bytes(3200))
                result = ws.receive_json()
            self.assertGreater(result["pause"], 500)
            ws.send_bytes(b"bad")
            with self.assertRaises(WebSocketDisconnect) as exc:
                ws.receive_json()
            self.assertEqual(exc.exception.code, 1003)
        with client.websocket_connect("/audio") as ws:
            ws.send_bytes(bytes(3200))
            self.assertEqual(ws.receive_json()["pause"], 0)

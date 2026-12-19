"""Run against the local server with Chrome's synthetic microphone."""
import base64
import tempfile
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright
from language import wav_bytes

with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
    # Use a continuous chirp instead of waiting for Chrome's intermittent beep.
    t = np.arange(32000) / 16000
    mic = Path(folder) / "mic.wav"
    mic.write_bytes(wav_bytes((12000 * np.sin(2 * np.pi * (160*t + 25*t*t))).astype("<i2").tobytes()))
    browser = p.chromium.launch(channel="chrome", args=[
        "--use-file-for-fake-audio-capture=" + str(mic),
        "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"
    ])
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: print(msg.text) if msg.type == "error" else None)
    uploads = []
    partial = False

    def fake_turn(route):
        uploads.append(route.request.post_data_json)
        if partial:
            route.fulfill(json={"text": "I was explaining how", "words": [], "meaning": {
                "intent": "statement", "completeness": "unfinished", "possible_tone": "neutral",
                "requested_pace": "unspecified", "summary": "An unfinished account."}})
            return
        route.fulfill(json={"text": "What time?", "words": [{"word": "What", "start": 0, "end": 0.3},
                            {"word": "time?", "start": 0.4, "end": 1}], "wpm": 120,
                            "articulation": 133, "meaning": {"intent": "question",
                            "completeness": "complete", "summary": "Asks for the time.",
                            "possible_tone": "neutral", "rationale": "Direct question."},
                            "prosody": {"comparison": "calibrating", "possible_emphasis": ["time"]},
                            "guidance": {"action": "respond", "style": "conversational",
                                         "pace": "normal", "reason": "Neutral delivery."}})

    page.route("**/api/turn", fake_turn)
    page.route("**/api/config", lambda route: route.fulfill(json={"groq": True}))
    page.goto("http://127.0.0.1:8010")
    page.wait_for_selector("#mic:enabled")
    assert page.is_checked("#cloud") and page.is_checked("#speak")
    page.click("#example summary")
    page.wait_for_selector("#example .advice:nth-last-child(1)")
    assert "upbeat" in page.inner_text("#example")
    page.click("#example summary")
    for button in ("demo", "mic"):
        page.locator("#cloud").set_checked(button == "demo")
        page.click("#" + button)
        page.wait_for_function("parseFloat(document.querySelector('#pitch').textContent) > 65", timeout=20000)
        print(button, page.locator("#pitch").inner_text(), page.locator("#energy").inner_text())
        if button == "demo":
            page.wait_for_function("parseFloat(document.querySelector('#median_pause').textContent) >= 200", timeout=6000)
            page.wait_for_function("document.querySelector('#progress').value === 100", timeout=13000)
            page.wait_for_function("""() => {
                const rows = document.querySelector('#comparisons').rows
                return parseFloat(rows[0].cells[3].textContent) > 3 &&
                       parseFloat(rows[2].cells[3].textContent) > 0.5
            }""", timeout=12000)
            print(page.locator("#comparisons").inner_text())
        else:
            assert page.locator("#progress").evaluate("p => p.value") < 100
        page.click("#stop")
        assert page.locator("#mic").is_enabled()
    assert not uploads
    page.reload()
    page.wait_for_selector("#mic:enabled")
    assert not page.is_checked("#cloud") and not page.is_checked("#speak")
    # Supply repeatable speech-like bursts through the microphone path.
    page.evaluate("""() => {
      navigator.mediaDevices.getUserMedia = async () => {
        const ctx = window.testAudio = new AudioContext()
        const dest = ctx.createMediaStreamDestination()
        const tone = ctx.createOscillator()
        const gain = ctx.createGain()
        tone.connect(gain).connect(dest)
        for (let t of [0, 2]) {
          tone.frequency.setValueAtTime(160, t)
          tone.frequency.linearRampToValueAtTime(280, t + 0.8)
          gain.gain.setValueAtTime(0.4, t)
          gain.gain.setValueAtTime(0, t + 0.8)
        }
        tone.start()
        return dest.stream
      }
    }""")
    page.check("#cloud")
    replies = []
    spoken = []

    def fake_reply(route):
        replies.append(route.request.post_data_json)
        route.fulfill(json={"phrases":["First phrase.", "Second phrase."], "rate":0.9,
                            "pause_ms":100, "style":"gentle"})

    def fake_speech(route):
        spoken.append(route.request.post_data_json)
        route.fulfill(body=mic.read_bytes(), content_type="audio/wav", headers={"X-Voice":"Windows"})

    page.route("**/api/reply", fake_reply)
    page.route("**/api/speech", fake_speech)
    assert page.is_checked("#speak")
    page.evaluate("""() => {
        window.played = []
        const original = HTMLMediaElement.prototype.play
        HTMLMediaElement.prototype.play = function() {
          window.played.push(this)
          return original.call(this)
        }
    }""")
    page.click("#mic")
    page.wait_for_selector("#turns article:nth-child(2)", timeout=15000)
    assert uploads[0]["history"] == [] and uploads[1]["history"] == ["What time?"]
    for upload in uploads:
        blocks = upload["evidence"]["blocks"]
        assert len(blocks) * 3200 == len(base64.b64decode(upload["audio"]))
        assert any(blocks)
    assert "Possible emphasis" in page.inner_text("#turns")
    assert "conversational" in page.inner_text("#turns")
    assert "120 WPM" in page.inner_text("#turns") and "Asks for the time." in page.inner_text("#turns")
    page.wait_for_function("document.querySelector('#replyStatus').textContent.includes('finished')", timeout=12000)
    assert len(replies) == 2 and replies[1]["history"] == [{"role":"user", "content":"What time?"}]
    assert page.evaluate("played.length === 3 && played[0].paused && !played[0].ended && played[2].ended")
    assert page.evaluate("played.every(a => a.playbackRate === 0.9 && a.preservesPitch)")
    assert spoken[-1]["local"]
    assert "First audio" in page.inner_text("#latency")
    print("Interruption, fallback, pitch-preserving pace and ordered playback passed")
    page.click("#stop")
    page.evaluate("window.testAudio.close()")
    print("Groq opt-in, segmentation, context and transcript display passed")
    partial = True
    page.evaluate("""() => {
      navigator.mediaDevices.getUserMedia = async () => {
        const ctx = window.testAudio = new AudioContext()
        const dest = ctx.createMediaStreamDestination()
        const tone = ctx.createOscillator()
        const gain = ctx.createGain()
        tone.connect(gain).connect(dest)
        for (let i=0; i<40; i++) {
          tone.frequency.linearRampToValueAtTime(180 + 8*Math.sin(i), i/10)
          gain.gain.linearRampToValueAtTime(0.25 + 0.1*Math.sin(i*2), i/10)
        }
        gain.gain.setValueAtTime(0, 4)
        tone.start()
        return dest.stream
      }
    }""")
    page.check("#listen")
    page.click("#mic")
    page.wait_for_function("document.querySelector('#cueStatus').textContent.includes('Played')", timeout=9000)
    assert page.locator("#turns article").count() == 0
    page.click("#stop")
    page.evaluate("window.testAudio.close()")
    print("Backchannel audio triggered without displaying partial analysis")
    assert len(replies) == 2
    # Drive exact pause boundaries without relying on the synthetic device clock.
    page.evaluate("""async () => {
        const {Turns} = await import('/turns.js')
        const original = window.fetch
        const signals = []
        let canceled = false
        let volume = 1
        const output = {history:[], audio:{}, duck:low => {volume=low ? 0.12 : 1},
          cancel:() => {canceled=true},
          receive:() => {throw new Error('Unconfirmed reply escaped')}}
        const turns = new Turns(null, output)
        const tick = pause => turns.push(new Int16Array(1600), {
          sent:performance.now(), speech:!pause, pause, profile:{}, energy:-20
        })
        window.fetch = async (url, options) => {
          signals.push(options.signal)
          return Response.json({text:'Mm-hmm.', words:[]})
        }
        try {
          tick(0); tick(0)
          if (volume !== 0.12) throw new Error('Expected lower volume')
          tick(100); tick(600)
          await new Promise(resolve => setTimeout(resolve, 20))
          if (volume !== 1 || canceled || turns.history.length || turns.busy ||
              document.querySelector('#turnStatus').textContent !== 'Acknowledgment heard')
            throw new Error('Brief listener cue incorrectly interrupted')
          output.audio = null
          for (let i=0; i<6; i++) tick(0)
          tick(250)
          if (signals.length !== 2) throw new Error('Early analysis missing')
          tick(0); tick(250)
          if (!signals[1].aborted || signals.length !== 2 || turns.history.length)
            throw new Error('Stale early analysis was retained or repeated')
        } finally {window.fetch = original}
    }""")
    print("Brief acknowledgment and canceled early analysis passed")
    page.set_viewport_size({"width":375,"height":800})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    browser.close()

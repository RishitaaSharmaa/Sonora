import { Turns, analyzeFrames } from './turns.js'
import { Listener, clips, play } from './backchannels.js'
import { Replies } from './replies.js'
const el = id => document.getElementById(id)
let current
let previousTurns
let configured = false
let orpheus = false
let previewContext
let previewIndex = 0
const cueStatus = text => { el('cueStatus').textContent = text }
function controls() {
  el('listen').disabled = !!current || !configured || !el('cloud').checked
  el('speak').disabled = el('listen').disabled
  el('preview').disabled = !!current
  el('mic').textContent = !el('cloud').checked ? 'Start local microphone' :
    el('speak').checked ? 'Start voice chat with Groq' : 'Transcribe with Groq'
  if (!current) el('status').textContent = el('speak').checked ?
    'Start voice chat, ask a question and pause. Leave the microphone on to hear the answer.' :
    el('cloud').checked ? 'Transcription only. Check Speak answers for voice chat.' :
    'Local analysis only. Enable Groq for spoken replies.'
}
el('cloud').onchange = () => {
  if (!el('cloud').checked) el('listen').checked = false
  el('speak').checked = el('cloud').checked
  localStorage.setItem('localOnly', String(!el('cloud').checked))
  controls()
}
el('speak').onchange = controls
el('preview').onclick = async () => {
  el('preview').disabled = true
  const ctx = previewContext = new AudioContext()
  try {
    await ctx.resume()
    const bank = await clips(ctx, orpheus)
    if (current || ctx.state === 'closed') return
    const sound = play(ctx, bank[['mm','hmm','oh'][previewIndex++ % 3]])
    sound.onended = () => { if (ctx.state !== 'closed') ctx.close(); controls() }
  } catch {
    if (ctx.state !== 'closed') ctx.close()
    if (!current) cueStatus('Could not load the acknowledgment clips.')
    controls()
  }
}
fetch('/api/config', {signal:AbortSignal.timeout(5000)}).then(response => response.json()).then(({groq, orpheus:ready}) => {
  orpheus = Boolean(ready)
  cueStatus(orpheus ? 'Groq Orpheus clips ready' : 'Local Windows voice clips ready')
  configured = groq
  el('cloud').checked = el('speak').checked = groq && localStorage.getItem('localOnly') !== 'true'
  el('cloud').disabled = !groq || Boolean(current)
  el('config').textContent = groq ?
    'Voice chat sends microphone speech, delivery measurements and recent conversation to Groq. Uncheck Groq for local analysis only.' :
    'Local mode. Set GROQ_API_KEY on the server and restart it to enable English transcription and intent analysis.'
}).catch(() => {
  configured = false
  el('cloud').checked = el('speak').checked = false
  el('config').textContent = 'Groq configuration unavailable. Local mode only.'
}).finally(() => {
  controls()
  el('mic').disabled = el('demo').disabled = false
})
const history = []
const metrics = ['Pitch', 'Energy', 'Pace', 'Burst']
const rows = metrics.map(label => {
  const row = el('comparisons').insertRow()
  const header = document.createElement('th')
  header.scope = 'row'
  header.textContent = label
  row.append(header)
  return [row.insertCell(), row.insertCell(), row.insertCell()]
})

function showProfile(p = {}, r = {}) {
  el('progress').value = p.calibration ?? 0
  el('learning').textContent = p.calibration === 100 ? 'Tracking' :
    p.calibration ? 'Learning · ' + p.calibration + '%' : 'Waiting for speech'
  function compare(index, recent, baseline, unit, change, changeUnit = unit) {
    const [a, b, c] = rows[index]
    a.textContent = recent == null ? '—' : recent + unit
    b.textContent = baseline == null ? '—' : baseline + unit
    c.textContent = change == null ? '—' : (change > 0 ? '+' : '') + change + changeUnit
  }
  compare(0, p.recent_pitch, p.baseline_pitch, ' Hz', p.pitch_delta, ' st')
  compare(1, p.recent_energy, p.baseline_energy, ' dBFS', p.energy_delta, ' dB')
  compare(2, r.pace, r.baseline_pace, ' /s', r.pace != null && r.baseline_pace != null ?
    Math.round((r.pace - r.baseline_pace) * 10) / 10 : null)
  compare(3, r.burst_ms, r.median_burst_ms, ' ms', r.burst_ms && r.median_burst_ms ?
    r.burst_ms - r.median_burst_ms : null)
}
showProfile()

function draw(id, color, values, min, max) {
  const canvas = el(id)
  const width = canvas.width = canvas.clientWidth * devicePixelRatio
  const height = canvas.height = canvas.clientHeight * devicePixelRatio
  const ctx = canvas.getContext('2d')
  ctx.strokeStyle = color
  ctx.lineWidth = 2 * devicePixelRatio
  let move = true
  values.forEach((v, i) => {
    if (v == null) { move = true; return }
    const x = width * (1 - (values.length - i - 1) / (id === 'wave' ? 2000 : 100))
    const y = 3 + (height - 6) * Math.min(1, Math.max(0, (max - v) / (max - min)))
    if (move) ctx.moveTo(x - 1, y)
    ctx.lineTo(x, y)
    move = false
  })
  ctx.stroke()
}

function render(data = {}) {
  showProfile(data.profile, data.rhythm)
  for (const [key, unit] of Object.entries({
    pitch:' Hz', energy:' dBFS', activity:'%', pause:' ms', median_pause:' ms'
  })) el(key).textContent = (data[key] ?? '—') + unit
  el('speech').textContent = data.speech == null ? '—' : data.speech ? 'Speech' : 'Quiet'
  draw('wave', '#85efc4', history.flatMap(h => h.wave), -32768, 32768)
  draw('hz', '#82e3ff', history.map(h => h.pitch), 65, 500)
  draw('db', '#ffc787', history.map(h => h.energy), -90, 0)
}

function demoSource(ctx) {
  const buffer = ctx.createBuffer(1, 16 * 16000, 16000)
  const samples = buffer.getChannelData(0)
  let phase = 0
  for (let i = 0; i < samples.length; i++) {
    const t = i / 16000
    const fast = t >= 10
    phase += 2 * Math.PI * ((fast ? 265 : 175) + 25 * Math.sin(4*t)) / 16000
    const pulse = Math.sin(2 * Math.PI * (fast ? 5 : 3) * t)
    if (t % 2 < 1.4) samples[i] = (fast ? 1.6 : 1) * (0.28 + 0.19*pulse) * Math.sin(phase)
  }
  return new AudioBufferSourceNode(ctx, {buffer, loop:true})
}

function stop(session, message) {
  if (session !== current) return
  current = null
  session.turns?.stop()
  controls()
  el('cloud').disabled = !configured
  session.stream?.getTracks().forEach(track => track.stop())
  session.socket?.close()
  session.ctx?.close()
  if (session.listener) cueStatus('Backchannels stopped · ' + session.listener.count + ' played')
  el('status').textContent = message
  el('stop').hidden = true
  el('mic').disabled = el('demo').disabled = false
}

async function start(demo) {
  const s = current = {}
  if (previewContext && previewContext.state !== 'closed') previewContext.close()
  controls()
  cueStatus('Backchannels off')
  previousTurns?.controller.abort()
  el('turns').replaceChildren()
  el('turnStatus').textContent = ''
  el('replyStatus').textContent = ''
  el('latency').textContent = ''
  el('cloud').disabled = true
  const useGroq = !demo && configured && el('cloud').checked
  history.length = 0
  render()
  el('mic').disabled = el('demo').disabled = true
  el('stop').hidden = false
  el('status').textContent = 'Connecting…'
  try {
    const ctx = s.ctx = new AudioContext({sampleRate:16000})
    await ctx.resume()
    if (current !== s) return
    if (useGroq && el('listen').checked) {
      try {
        const bank = await clips(ctx, orpheus)
        if (current !== s) return
        s.listener = new Listener(name => play(ctx, bank[name]), cueStatus, analyzeFrames)
        cueStatus('Listening for pauses · ' + (orpheus ? 'Groq Orpheus' : 'Windows voice'))
      } catch {
        if (current !== s) return
        cueStatus('Clips unavailable · Backchannels off')
      }
    }
    s.turns = previousTurns = useGroq ? new Turns(s.listener, el('speak').checked ? new Replies() : null) : null
    if (!demo) {
      s.stream = await navigator.mediaDevices.getUserMedia({
        audio:{channelCount:1, echoCancellation:true, autoGainControl:false}
      })
      if (current !== s) return s.stream.getTracks().forEach(track => track.stop())
      s.stream.getTracks()[0].onended = () => stop(s, 'Microphone disconnected.')
    }
    await ctx.audioWorklet.addModule('capture.js')
    if (current !== s) return
    const node = new AudioWorkletNode(ctx, 'capture')
    const source = demo ? demoSource(ctx) : ctx.createMediaStreamSource(s.stream)
    const ws = s.socket = new WebSocket('ws://' + location.host + '/audio')
    const pending = []
    ws.onclose = () => stop(s, 'Connection lost. Check the local server and retry.')
    ws.onopen = () => {
      if (current !== s) return
      el('status').textContent = demo ? 'Synthetic demo · Sweeping tone with pauses' :
        s.turns?.replies ? 'Listening · Ask a question and pause to hear the answer.' :
        s.turns ? 'Microphone live · Groq enabled · Pause to transcribe' : 'Microphone live · Listening locally'
      source.connect(node).connect(ctx.destination) // Worklet outputs silence
      if (demo) source.start()
    }
    node.port.onmessage = ({data}) => {
      if (ws.readyState !== WebSocket.OPEN) return
      if (pending.length >= 20) return stop(s, 'Analysis fell behind. Restart to try again.')
      const wave = []
      for (let i = 0; i < data.length; i += 160) {
        const chunk = data.subarray(i, i+160)
        wave.push(Math.min(...chunk), Math.max(...chunk))
      }
      pending.push({wave, block:data, sent:performance.now()})
      ws.send(data)
    }
    ws.onmessage = ({data}) => {
      if (current !== s) return
      const {wave, block, sent} = pending.shift()
      const point = {...JSON.parse(data), wave, sent, stale:pending.length > 0 || performance.now() - sent > 120}
      s.turns?.push(block, point)
      history.push(point)
      if (history.length > 100) history.shift()
      render(point)
    }
  } catch (error) {
    stop(s, 'Could not start audio. ' + error.message)
  }
}
el('mic').onclick = () => start(false)
el('demo').onclick = () => start(true)
el('stop').onclick = () => stop(current, 'Stopped. Showing the last measurements.')

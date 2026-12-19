import {endpoint, Overlap, overlapKind} from './duplex.js'

const el = id => document.getElementById(id)

function line(parent, text, cls = '') {
  const p = document.createElement('p')
  p.className = cls
  p.textContent = text
  parent.append(p)
}

function showAdvice(item, plan) {
  if (!plan) return
  const action = plan.action === 'wait' ? 'Wait' : 'Respond · ' + plan.style + ' · ' + plan.pace + ' pace'
  line(item, action + ' — ' + plan.reason, 'advice')
}

el('example').addEventListener('toggle', async event => {
  const panel = event.target
  if (!panel.open) return
  try {
    const response = await fetch('/api/examples')
    for (const example of await response.json()) {
      line(panel, example.label)
      showAdvice(panel, example.guidance)
    }
  } catch {
    line(panel, 'Examples unavailable. Check the server.')
  }
}, {once:true})

function display(result) {
  const item = document.createElement('article')
  const transcript = document.createElement('h3')
  transcript.textContent = result.text || 'No speech recognized'
  const summary = document.createElement('p')
  const m = result.meaning
  summary.textContent = m ? [m.intent, m.completeness, m.summary].join(' · ') : result.warning || ''
  const pace = document.createElement('p')
  pace.textContent = result.wpm == null ? 'Word timing unavailable or too short' :
    result.wpm + ' WPM including pauses · ' + result.articulation + ' WPM during words'
  item.append(transcript, summary, pace)
  const cues = result.prosody
  if (cues) {
    const facts = [cues.comparison]
    if (cues.pitch_delta_st != null) facts.push('Pitch ' + cues.pitch_delta_st + ' st', 'Energy ' + cues.energy_delta_db + ' dB')
    if (cues.final_pitch_change_st != null) facts.push('Final pitch change ' + cues.final_pitch_change_st + ' st')
    if (cues.longest_word_gap_ms != null) facts.push('Longest word gap ' + cues.longest_word_gap_ms + ' ms')
    if (cues.possible_emphasis?.length) facts.push('Possible emphasis on “' + cues.possible_emphasis.join('”, “') + '”')
    line(item, facts.join(' · '))
  }
  if (m?.possible_tone) line(item, 'Possible tone · ' + m.possible_tone + ' — ' + m.rationale)
  showAdvice(item, result.guidance)
  if (result.words.length) {
    const details = document.createElement('details')
    const label = document.createElement('summary')
    label.textContent = 'Word timing'
    details.append(label, result.words.map(w =>
      w.word + ' (' + w.start.toFixed(2) + '–' + w.end.toFixed(2) + ' s)').join('  '))
    item.append(details)
  }
  const list = el('turns')
  list.prepend(item)
  if (list.children.length > 10) list.lastChild.remove()
  return item
}

export async function analyzeFrames(frames, history, signal, dialogue) {
  const audio = btoa(frames.map(f => String.fromCharCode(...new Uint8Array(f.block.buffer))).join(''))
  const evidence = {baseline:frames.find(f => f.speech)?.baseline ?? null,
    blocks:frames.map(f => f.reading)}
  const response = await fetch('/api/turn', {
    method:'POST', signal, headers:{'Content-Type':'application/json'},
    body:JSON.stringify({audio, history, evidence, dialogue})
  })
  const result = await response.json()
  if (!response.ok) throw new Error(result.detail || 'Analysis failed.')
  return result
}

export class Turns {
  constructor(listener, replies) {
    this.listener = listener
    this.replies = replies
  }
  revision = 0
  frames = []
  speaking = 0
  history = []
  queue = []
  controller = new AbortController()

  // Start at most one early analysis per turn. Never play or display it
  // until the silence window closes. New speech invalidates the snapshot.
  speculate(point) {
    if (this.tried || this.busy || this.overlap || !this.replies || point.stale ||
        this.speaking < 4 || point.pause < 220 || this.frames.length >= 297) return
    this.tried = true
    const request = new AbortController()
    const signal = AbortSignal.any([request.signal, this.controller.signal])
    const result = analyzeFrames(this.frames, this.history, signal, this.replies.history.slice(-6))
      .then(value => ({value}), error => ({error}))
    this.preview = {request, result}
  }

  // Each audio packet represents 100 ms. Retain 300 ms before onset.
  push(block, point) {
    const {pitch, energy, profile, speech, usable} = point
    if (speech && this.preview) {
      this.preview.request.abort()
      this.preview = null
    }
    if (speech && !this.speaking) {
      this.revision++
      if (this.replies?.audio) this.overlap = new Overlap()
      else this.replies?.cancel()
    }
    if (this.overlap) this.overlap.observe(point, this.replies)
    this.frames.push({block, speech, reading: usable ? {pitch, energy} : null,
      baseline: profile.baseline_pitch == null ? null :
        {pitch:profile.baseline_pitch, energy:profile.baseline_energy}})
    if (point.speech) this.speaking++
    if (!this.speaking && this.frames.length > 3) this.frames.shift()
    if (speech) {
      // Long silences between turns are not examples of hesitation within a turn.
      if (this.gap >= 200 && this.speaking > 1) {
        this.gaps = [...(this.gaps ?? []), this.gap].slice(-12)
        const sorted = this.gaps.slice().sort((a,b) => a-b)
        this.typical = sorted[Math.floor(sorted.length / 2)]
      }
    }
    this.gap = point.pause
    const ended = point.pause >= endpoint({median_pause:this.typical})
    if (this.frames.length >= 300 || ended) {
      this.flush(ended, {end:point.sent - point.pause, pause:point.pause})
    } else if (!this.overlap || this.overlap.sustained) {
      this.listener?.observe(point, this.frames, this.history)
      if (!speech && !this.listener?.candidate && !this.listener?.request) this.speculate(point)
    }
  }

  stop() {
    this.replies?.cancel()
    this.replies = null
    this.flush(false)
  }

  flush(ended, timing) {
    this.listener?.reset()
    if (!this.speaking) return
    const preview = this.preview
    this.preview = null
    this.tried = false
    if (!ended || this.queue.length >= 3) preview?.request.abort()
    if (this.speaking >= 2) {
      if (this.queue.length < 3) {
        this.queue.push({frames:this.frames, revision:this.revision, ended, timing,
          overlap:this.overlap, preview:ended ? preview : null})
        if (!this.busy) this.run()
      } else {
        el('turnStatus').textContent = 'Groq is behind. Skipped one speech segment.'
      }
    }
    this.frames = []
    this.speaking = 0
    this.overlap = null
  }

  async run() {
    this.busy = true
    const signal = this.controller.signal
    while (this.queue.length && !signal.aborted) {
      el('turnStatus').textContent = 'Analyzing speech with Groq…'
      const {frames, revision, ended, timing, overlap, preview} = this.queue.shift()
      try {
        const dialogue = ended && revision === this.revision ? this.replies?.history.slice(-6) : undefined
        const early = await preview?.result
        if (early?.error) throw early.error
        const result = early?.value ?? await analyzeFrames(frames, this.history, signal, dialogue)
        if (signal.aborted) return
        if (overlap) {
          const kind = overlapKind(result.text)
          if (kind === 'stop' || (!overlap.sustained && kind === 'listener')) {
            if (kind === 'stop' && revision === this.revision) this.replies?.cancel()
            el('turnStatus').textContent = kind === 'stop' ? 'Playback stopped' : 'Acknowledgment heard'
            continue
          }
          if (revision === this.revision) this.replies?.cancel()
        }
        const item = display(result)
        if (this.replies && revision === this.revision && !result.reply) {
          el('replyStatus').textContent = result.warning ||
            (result.guidance?.action === 'wait' ? 'Listening for the rest of your thought' : '')
        }
        this.replies?.receive(result, item, ended && revision === this.revision, timing)
        if (result.text) this.history = [...this.history, result.text.slice(-1000)].slice(-3)
        el('turnStatus').textContent = ''
      } catch (error) {
        if (!signal.aborted) el('turnStatus').textContent = error.message
      }
    }
    this.busy = false
  }
}

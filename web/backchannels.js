const names = {mm:'Mm-hmm', hmm:'Hmm', oh:'Oh'}

export async function clips(ctx, orpheus) {
  const bank = {}
  await Promise.all(Object.keys(names).map(async name => {
    const response = await fetch('/cues/' + (orpheus ? '' : 'local-') + name + '.wav')
    if (!response.ok) throw new Error('Clip unavailable')
    bank[name] = await ctx.decodeAudioData(await response.arrayBuffer())
  }))
  return bank
}

export function play(ctx, buffer) {
  const sound = ctx.createBufferSource()
  const volume = ctx.createGain()
  volume.gain.value = 0.45
  sound.buffer = buffer
  sound.connect(volume).connect(ctx.destination)
  sound.start()
  return sound
}

export function selectCue(result, previous) {
  const m = result?.meaning
  if (m?.completeness !== 'unfinished' || m.intent !== 'statement' ||
      !['neutral','enthusiastic','hesitant','uncertain'].includes(m.possible_tone) ||
      m.requested_pace !== 'unspecified' || result.text.trim().endsWith('?')) return null
  if (m.possible_tone === 'uncertain') return previous === 'hmm' ? null : 'hmm'
  const preferred = {neutral:'mm', hesitant:'hmm', enthusiastic:'oh'}[m.possible_tone]
  return preferred !== previous ? preferred : previous === 'mm' ? 'hmm' : 'mm'
}

export class Listener {
  last = -Infinity
  previous = null
  count = 0
  constructor(playCue, status, analyze) {
    this.playCue = playCue
    this.status = status
    this.analyze = analyze
    this.reset()
  }

  reset() {
    this.request?.abort()
    this.request = null
    this.candidate = null
    this.voiced = 0
    this.next = 24
    this.pitch = []
    this.checked = false
    this.stopAudio()
  }

  stopAudio() {
    if (this.sound) {
      this.sound.stop()
      this.sound = null
    }
  }

  async check(frames, history, time) {
    const request = this.request = new AbortController()
    this.candidate = null
    try {
      const result = await this.analyze(frames.slice(-60), history.slice(), request.signal)
      if (request.signal.aborted) return
      const cue = selectCue(result, this.previous)
      if (cue) this.candidate = {cue, time}
    } catch {
      if (!request.signal.aborted) this.status('Speech check failed · Staying quiet')
    } finally {
      if (this.request === request) this.request = null
    }
  }

  observe(point, frames, history, time = performance.now()) {
    if (point.speech) {
      this.stopAudio()
      if (this.checked) this.pitch = []
      this.checked = false
      this.pitch.push(point.usable ? point.pitch : null)
      if (this.pitch.length > 6) this.pitch.shift()
      if (point.usable) this.voiced++
      if (!point.stale && this.voiced >= this.next && !this.request && time - this.last >= 8000) {
        this.next = this.voiced + 35
        this.check(frames, history, time)
      }
      return
    }
    const minimum = Math.max(250, Math.min(340, (point.median_pause ?? 400) * 0.6))
    if (point.pause < minimum || this.checked) return
    const recent = this.pitch.filter(Boolean)
    const rising = recent.length < 2 || recent.at(-1) > recent[0] * 1.15
    if (point.stale || point.pause > 450 || rising || this.voiced < 30 || time - this.last < 8000) {
      this.checked = true
      this.candidate = null
      this.pitch = []
      return
    }
    if (!this.candidate || time - this.candidate.time > 2200) return
    this.checked = true
    this.previous = this.candidate.cue
    this.candidate = null
    this.last = time
    this.sound = this.playCue(this.previous)
    this.status('Played “' + names[this.previous] + '” · ' + ++this.count + ' this session')
  }
}

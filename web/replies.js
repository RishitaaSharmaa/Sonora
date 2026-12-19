const status = text => { document.getElementById('replyStatus').textContent = text }

async function post(path, payload, signal) {
  const response = await fetch('/api/' + path, {
    method:'POST', signal, headers:{'Content-Type':'application/json'},
    body:JSON.stringify(payload)
  })
  if (!response.ok) throw new Error('Could not generate ' + path + '.')
  return response
}

function play(blob, rate, signal, session, started) {
  const url = URL.createObjectURL(blob)
  const audio = new Audio(url)
  audio.preservesPitch = true
  audio.playbackRate = rate
  session.audio = audio
  session.duck(session.ducked)
  audio.addEventListener('playing', started, {once:true})
  return new Promise((resolve, reject) => {
    audio.onended = resolve
    audio.onerror = () => reject(new Error('Could not decode speech.'))
    signal.onabort = () => { audio.pause(); reject(signal.reason) }
    audio.play().catch(reject)
  }).finally(() => {
    if (session.audio === audio) session.audio = null
    signal.onabort = null
    URL.revokeObjectURL(url)
  })
}

export class Replies {
  history = []
  local = false
  duck(value) {
    this.ducked = value
    if (this.audio) this.audio.volume = value ? 0.12 : 1
  }

  cancel() {
    this.duck(false)
    if (this.active) {
      this.active.abort()
      this.active = null
      status('Reply interrupted')
    }
  }

  async receive(result, item, eligible, timing) {
    if (!result.text?.trim()) return
    const history = this.history.slice(-6)
    this.history = [...history, {role:'user', content:result.text.slice(-1000)}]
    if (!eligible || result.guidance?.action !== 'respond') return
    this.cancel()
    const {signal} = this.active = new AbortController()
    const prosody = {}
    for (const key of ['pitch_delta_st','energy_delta_db']) {
      if (result.prosody?.[key] != null) prosody[key] = result.prosody[key]
    }
    status('Preparing reply…')
    try {
      const reply = result.reply ?? await post('reply',
        {text:result.text, meaning:result.meaning, prosody, history}, signal).then(r => r.json())
      const {phrases, rate, pause_ms, style} = reply
      signal.throwIfAborted()
      if (!phrases.length) return status('')
      const answer = document.createElement('p')
      answer.className = 'answer'
      answer.textContent = 'Assistant · ' + phrases.join(' ')
      item.prepend(answer)
      const spoken = {role:'assistant', content:''}
      const load = text => post('speech', {text, style, local:this.local}, signal)
        .then(async r => ({voice:r.headers.get('X-Voice'), blob:await r.blob()}))
        .catch(error => ({error}))
      const requested = performance.now()
      let next = load(phrases[0])
      for (const [index, phrase] of phrases.entries()) {
        const {voice, blob, error} = await next
        signal.throwIfAborted()
        if (error) throw error
        this.local = voice === 'Windows'
        if (index + 1 < phrases.length) next = load(phrases[index + 1])
        status('Speaking · ' + voice + ' · ' + rate + '×')
        await play(blob, rate, signal, this, () => {
          if (!index && !signal.aborted && timing) {
            const now = performance.now()
            const stages = ['First audio ' + Math.round(now - timing.end) + ' ms',
              'Pause ' + timing.pause + ' ms']
            if (result.timing) stages.push('Whisper ' + result.timing.transcription + ' ms',
              'Model ' + result.timing.model + ' ms')
            stages.push('Voice ' + Math.round(now - requested) + ' ms')
            document.getElementById('latency').textContent = stages.join(' · ')
          }
        })
        signal.throwIfAborted()
        if (!index) this.history.push(spoken)
        spoken.content = (spoken.content + ' ' + phrase).trim()
        if (index + 1 < phrases.length) {
          await new Promise(resolve => setTimeout(resolve, pause_ms))
          signal.throwIfAborted()
        }
      }
      status('Reply finished · ' + (this.local ? 'Windows fallback' : 'Groq Orpheus'))
    } catch (error) {
      if (!signal.aborted) status(error.message + ' Check the conversation below.')
    } finally {
      if (!signal.aborted) this.active = null
    }
  }
}

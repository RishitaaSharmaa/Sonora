// All times are in milliseconds. The analyzer supplies 100 ms blocks.
export function endpoint(point) {
  const typical = point.median_pause
  return typical == null ? 560 : Math.max(480, Math.min(1100, typical + 180))
}

export function overlapKind(text) {
  const words = text.toLowerCase().replace(/[^a-z ]/g, '').trim().replace(/ +/g, ' ')
  if (/^(please )?(stop|pause|wait|hold on|stop talking)( please)?$/.test(words)) return 'stop'
  if (!words || /^(m+|h+m+|m+ ?h+m+|uh ?huh|yeah|yep|right|okay|ok|i see)$/.test(words)) return 'listener'
  return 'turn'
}

export class Overlap {
  constructor() {
    this.blocks = 0
    this.sustained = false
  }

  observe(point, replies) {
    if (this.sustained) return
    if (!point.speech || point.energy < -52) {
      replies.duck(false)
      return
    }
    if (++this.blocks >= 4) {
      this.sustained = true
      replies.cancel()
    } else {
      replies.duck(true)
    }
  }
}

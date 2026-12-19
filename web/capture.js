class Capture extends AudioWorkletProcessor {
  constructor() {
    super()
    this.block = new Int16Array(1600)
    this.index = 0
  }

  process(inputs) {
    const channel = inputs[0][0]
    if (!channel) return true
    for (const sample of channel) {
      this.block[this.index++] = Math.max(-32768, Math.min(32767, sample * 32768))
      if (this.index === this.block.length) {
        this.port.postMessage(this.block)
        this.index = 0
      }
    }
    return true
  }
}
registerProcessor('capture', Capture)

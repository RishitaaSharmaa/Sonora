import {test} from 'node:test'
import assert from 'node:assert/strict'
import {Overlap, endpoint, overlapKind} from './web/duplex.js'

test('Adaptive silence window is bounded', () => {
  assert.equal(endpoint({}), 560)
  assert.equal(endpoint({median_pause:200}), 480)
  assert.equal(endpoint({median_pause:620}), 800)
  assert.equal(endpoint({median_pause:2000}), 1100)
})

test('Short overlap lowers and restores volume, sustained speech cancels once', () => {
  const actions = []
  const output = {duck:v => actions.push(v), cancel:() => actions.push('stop')}
  const voice = {speech:true,energy:-20}
  const brief = new Overlap()
  brief.observe(voice, output)
  brief.observe({speech:true, energy:-95}, output)
  assert.deepEqual(actions, [true,false])
  const long = new Overlap()
  for (let i=0; i<6; i++) long.observe(voice, output)
  assert.deepEqual(actions.slice(2), [true,true,true,'stop'])
})

test('Overlapping commands and real follow-ups differ from acknowledgments', () => {
  for (const words of ['Mm-hmm.', 'okay!', 'Uh huh', 'Yeah.']) assert.equal(overlapKind(words),'listener')
  for (const words of ['Please stop.', 'Wait!', 'Pause']) assert.equal(overlapKind(words),'stop')
  assert.equal(overlapKind('Okay, explain why.'),'turn')
})

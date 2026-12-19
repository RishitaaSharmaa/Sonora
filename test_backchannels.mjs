import test from 'node:test'
import assert from 'node:assert/strict'

// The controller is independent of the dashboard's DOM bindings.
const {Listener, selectCue} = await import('./web/backchannels.js')
const meaning = {intent:'statement', completeness:'unfinished', possible_tone:'neutral', requested_pace:'unspecified'}
const result = {text:'I was about to', meaning}
const speech = {speech:true, usable:true, pitch:180}

test('Only incomplete, low-risk statements qualify', () => {
  assert.equal(selectCue(result), 'mm')
  assert.equal(selectCue(result, 'mm'), 'hmm')
  const uncertain = {...result, meaning:{...meaning, possible_tone:'uncertain'}}
  assert.equal(selectCue(uncertain), 'hmm')
  assert.equal(selectCue(uncertain, 'hmm'), null)
  assert.equal(selectCue({...result, text:'Really?'}), null)
  for (const change of [{intent:'question'}, {completeness:'complete'}, {completeness:'uncertain'},
    {requested_pace:'slower'}, {possible_tone:'concerned'}, {possible_tone:'frustrated'}]) {
    assert.equal(selectCue({text:'test', meaning:{...meaning,...change}}), null)
  }
  assert.equal(selectCue({meaning:null}), null)
})

function fixture(analyze = async () => result) {
  const events = []
  const listener = new Listener(cue => {
    events.push(cue)
    return {stop:() => events.push('stop')}
  }, () => {}, analyze)
  let time = 0
  return {events, listener, tick(point, ms = 100) {
    listener.observe(point, [], [], time += ms)
  }, async talk(n = 32) {
    for (let i = 0; i < n; i++) this.tick(speech)
    await Promise.resolve()
  }}
}

test('One per gap, stop on speech, cooldown and variation across turns', async () => {
  const f = fixture()
  await f.talk()
  f.tick({pause:200})
  assert.deepEqual(f.events, [])
  f.tick({pause:300})
  f.tick({pause:400})
  f.tick(speech)
  f.tick({pause:300})
  assert.deepEqual(f.events, ['mm','stop'])
  f.listener.reset()
  await f.talk(85)
  f.tick({pause:320})
  f.listener.reset()
  assert.deepEqual(f.events, ['mm','stop','hmm','stop'])
})

test('Skip stale, short, rising and missed opportunities', async () => {
  for (const issue of ['stale','short','rising','late','expired']) {
    const f = fixture()
    await f.talk(issue === 'short' ? 26 : 32)
    if (issue === 'rising') f.tick({...speech, pitch:240})
    f.tick({pause:issue === 'late' ? 510 : 300, stale:issue === 'stale'}, issue === 'expired' ? 2500 : 100)
    assert.deepEqual(f.events, [])
  }
})

test('Reset invalidates an unresolved analysis', async () => {
  let resolve
  const f = fixture(() => new Promise(done => { resolve = done }))
  await f.talk()
  f.listener.reset()
  resolve(result)
  await Promise.resolve()
  assert.equal(f.listener.candidate, null)
})

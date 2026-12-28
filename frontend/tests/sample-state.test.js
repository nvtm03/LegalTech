import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'

// Exercise the actual setup function without mounting the UI.
const app = fs.readFileSync(new URL('../src/App.vue', import.meta.url), 'utf8')
function loadSampleState(discard) {
  const start = app.indexOf('function loadSample(sample) {')
  const end = app.indexOf('\nfunction startEditBlock(', start)
  assert.ok(start >= 0 && end > start)
  const refs = {
    text: { value: 'Старый документ' },
    selectedDocType: { value: 'unknown' },
    inputOrigin: { value: 'docx_extracted' },
    importWarnings: { value: ['В Word есть примечания'] },
    error: { value: '' }, selected: { value: null },
    selectedEdgeId: { value: null }, editingBlockId: { value: null },
    actionsDisabled: { value: false },
  }
  const sample = { text: 'Учебный пример', doc_type: 'terms' }
  const run = new Function(...Object.keys(refs), 'sample', 'canDiscard',
    app.slice(start, end) + '\nloadSample(sample)')
  run(...Object.values(refs), sample, () => discard)
  return refs
}

test('replacing a Word document with a sample clears its warnings only after acceptance', () => {
  const accepted = loadSampleState(true)
  assert.equal(accepted.text.value, 'Учебный пример')
  assert.equal(accepted.inputOrigin.value, 'text')
  assert.deepEqual(accepted.importWarnings.value, [])
  const cancelled = loadSampleState(false)
  assert.equal(cancelled.text.value, 'Старый документ')
  assert.deepEqual(cancelled.importWarnings.value, ['В Word есть примечания'])
})

test('new pending request needs separate, explicit warning acceptance', async () => {
  const source = fs.readFileSync(new URL('../src/App.vue', import.meta.url), 'utf8')
  const start = source.indexOf('async function resume(')
  const end = source.indexOf('async function loadHistory()', start)
  const { recoveryRequest } = await import('../src/analysis-state.js')
  const sent = [], warnings = []
  const refs = { job: {value: {id:'fixture', restart_available:true}}, actionsDisabled:{value:false}, busy:{value:false}, error:{value:''} }
  let accept = false
  const run = new Function(...Object.keys(refs), 'request','poll','window','canDiscard','recoveryRequest',
    source.slice(start,end) + '\nreturn resume(\'retry\', true)')
  async function click() { await run(...Object.values(refs), async (url, opts) => sent.push([url,opts]), async () => {},
      {confirm: message => { warnings.push(message); return accept }}, () => true, recoveryRequest) }
  await click()
  assert.equal(sent.length,0)
  assert.match(warnings[0], /квот/i)
  assert.match(warnings[0], /дубликат|дублиров/i)
  accept = true
  await click()
  assert.equal(sent.length,1)
  assert.equal(sent[0][0], '/api/analyses/fixture/retry')
  assert.deepEqual(JSON.parse(sent[0][1].body), {confirm_new_request: true})
  assert.match(source, /job\.restart_available/)
  refs.job.value.restart_available = false
  await click()
  assert.equal(sent.length,1)
})

test('model settings offer only configured providers and their server allowlists, retaining prior defaults', async () => {
  const { modelSettings } = await import('../src/analysis-state.js')
  const health = {router_configured:true, google_configured:true, models_by_provider: {
    router:['gemini-3.1-flash-lite','gemini-3.5-flash-lite','gemini-3.6-flash'],
    google:['gemini-3.1-flash-lite','gemini-3.5-flash'],
  }}
  assert.deepEqual(modelSettings(health), {providers:['router','google'],provider:'router',
    models:health.models_by_provider.router,model:'gemini-3.1-flash-lite'})
  assert.equal(modelSettings(health, 'router', 'gemini-3.5-flash-lite').model, 'gemini-3.5-flash-lite')
  assert.equal(modelSettings(health, 'google', 'gemini-3.6-flash').model, 'gemini-3.1-flash-lite')
  assert.equal(modelSettings({...health,google_configured:false}, 'google').provider, 'router')
  assert.equal(modelSettings(null).provider, null)
})

test('new analysis sends the chosen model and fallback setting without altering resume input', async () => {
  const start = app.indexOf('async function analyze()')
  const end = app.indexOf('async function resume(', start)
  const refs = {
    actionsDisabled:{value:false}, provider:{value:'router'}, error:{value:''}, selected:{value:null},
    selectedEdgeId:{value:null}, editingBlockId:{value:null}, busy:{value:false}, job:{value:null},
    text:{value:'Учебный договор без личных данных'}, selectedDocType:{value:'terms'}, inputOrigin:{value:'text'},
    selectedModelSettings:{value:{model:'gemini-3.5-flash-lite'}}, useFallback:{value:false},
  }
  let sent
  const run = new Function(...Object.keys(refs),'canDiscard','request','disposed','localStorage','history','poll',
    app.slice(start,end) + '\nreturn analyze()')
  await run(...Object.values(refs), () => true, async (url, opts) => {sent = JSON.parse(opts.body); return {id:'fixture'}},
      false, {setItem:()=>{}}, {replaceState:()=>{}}, async () => {})
  assert.equal(sent.model, 'gemini-3.5-flash-lite')
  assert.equal(sent.fallback, false)
  assert.equal(sent.provider, 'router')
})

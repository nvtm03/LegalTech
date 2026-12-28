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

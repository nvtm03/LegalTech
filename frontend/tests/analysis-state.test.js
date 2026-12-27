import test from 'node:test'
import assert from 'node:assert/strict'
import {
  MAX_DOCUMENT_CHARS,
  DOC_TYPE_LABELS,
  sameDocument,
  decodeText,
  evidenceContext,
  computeLineDiff,
} from '../src/analysis-state.js'

test('historical analysis matches the document text and how it was loaded',()=>{
  const oldInput = {text: 'Документ A', doc_type: 'terms', variant: 'checklist'}
  assert.equal(sameDocument(oldInput, 'Документ A', 'text'), true)
  assert.equal(sameDocument(oldInput, 'Документ B', 'text'), false)
  assert.equal(sameDocument(oldInput, 'Документ A', 'pdf_extracted'), false)
  assert.equal(sameDocument({...oldInput, input_origin: 'pdf_extracted'}, 'Документ A', 'pdf_extracted'), true)
  assert.equal(sameDocument(null, 'Документ A', 'text'), false)
})

test('invalid UTF-8 is rejected instead of replacing document characters',()=>{
  assert.equal(decodeText(new TextEncoder().encode('Договор')), 'Договор')
  assert.throws(()=>decodeText(new Uint8Array([0xc4,0xee,0xe3,0xee,0xe2,0xee,0xf0])))
})

test('evidence context uses the same Unicode code point offsets as the Python backend', () => {
  assert.deepEqual(evidenceContext('😀 Штраф.', 10, 12, 17), {
    before: '😀 ',
    after: '.',
  })
})

test('stage 4 limit, doc type labels, and block line diff helper', () => {
  assert.equal(MAX_DOCUMENT_CHARS, 250000)
  assert.equal(DOC_TYPE_LABELS.service_contract, 'Договор услуг')
  const diff = computeLineDiff('Срок 45 дней.\nКонец.', 'Срок 30 дней.\nКонец.')
  assert.deepEqual(diff, [
    { type: 'removed', text: 'Срок 45 дней.' },
    { type: 'added', text: 'Срок 30 дней.' },
    { type: 'same', text: 'Конец.' },
  ])
})

test('draft guards catch placeholders and unsaved rewrites', async () => {
  const { hasPlaceholder, hasDraft } = await import('../src/analysis-state.js')
  assert.equal(hasPlaceholder('Оплата до [дата].'), true)
  assert.equal(hasPlaceholder('За 10 дней.'), false)
  assert.equal(hasDraft({text: 'было'}, 'стало'), true)
  assert.equal(hasDraft({text: 'было'}, 'было'), false)
  assert.equal(hasDraft({text: 'было'}, ''), true)
})

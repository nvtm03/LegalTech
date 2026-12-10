import test from 'node:test'
import assert from 'node:assert/strict'
import { sameDocument, decodeText, evidenceContext } from '../src/analysis-state.js'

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

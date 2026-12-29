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


test('partial-review messages distinguish rate limits, pending jobs and timeouts without raw errors', async () => {
  const { reviewFailureLabel } = await import('../src/analysis-state.js')
  const limited = reviewFailureLabel({stage: 'semantic_judge', kind: 'provider_http_error', http_status: 429,
                                      error: 'sensitive raw response'})
  assert.match(limited, /Смысловая проверка/)
  assert.match(limited, /HTTP 429/)
  assert.match(limited, /остаток квоты неизвестен/i)
  assert.doesNotMatch(limited, /sensitive/)
  assert.match(reviewFailureLabel({stage: 'semantic_judge', kind: 'router_job_pending'}), /Router.*не завершил/)
  assert.match(reviewFailureLabel({stage: 'semantic_judge', kind: 'provider_timeout'}), /время ожидания/)
})

test('rate-limit diagnostics show provider-supplied wait and distinguish stages not sent', async () => {
  const { reviewFailureLabel } = await import('../src/analysis-state.js')
  const known = reviewFailureLabel({stage:'relations', kind:'provider_http_error', http_status:429, retry_after_seconds:120})
  assert.match(known, /120 с/)
  assert.match(known, /остаток квоты неизвестен/i)
  const unknown = reviewFailureLabel({stage:'relations', kind:'provider_http_error', http_status:429})
  assert.doesNotMatch(unknown, /ожидани[ея] \d+/)
  const skipped = reviewFailureLabel({stage:'context_review',kind:'quota_paused'})
  assert.match(skipped, /не отправлен/)
  assert.match(skipped, /ограничени/)
})

test('failed job without result surfaces the safe server error and all progress stages have labels', async () => {
  const { PROGRESS_STAGE_LABELS, statusErrorMessage } = await import('../src/analysis-state.js')
  assert.equal(
    statusErrorMessage({ status: 'failed', result: null, error: 'API: достигнут лимит запросов (HTTP 429)' }),
    'API: достигнут лимит запросов (HTTP 429)'
  )
  assert.match(
    statusErrorMessage({ status: 'partial', result: { blocks: [] }, error: 'ignored' }),
    /Успешные ответы сохранены/
  )
  assert.equal(statusErrorMessage({ status: 'done', result: { blocks: [] } }), '')
  for (const stage of ['classification', 'segmentation', 'risk_analysis', 'relations', 'topic_conflicts', 'topic_scope', 'semantic_judge', 'context_review', 'exception_review']) {
    assert.ok(PROGRESS_STAGE_LABELS[stage], `Missing label for ${stage}`)
  }
})

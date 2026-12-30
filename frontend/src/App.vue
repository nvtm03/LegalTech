<script setup>
import { computed, nextTick, onMounted, onBeforeUnmount, ref } from 'vue'
import {
  MAX_DOCUMENT_CHARS,
  DOC_TYPE_LABELS,
  DOC_TYPE_SOURCE_LABELS,
  sameDocument,
  decodeText,
  evidenceContext,
  computeLineDiff,
  hasDraft,
  hasPlaceholder,
  reviewFailureLabel,
  recoveryRequest,
  PROGRESS_STAGE_LABELS,
  statusErrorMessage,
  modelSettings,
  request as apiRequest,
} from './analysis-state.js'

const text = ref(''), inputOrigin = ref('text'), selectedDocType = ref('unknown')
const importWarnings = ref([])
const samples = ref([])
const historyItems = ref([])
const loginRequired = ref(false)
const request = (url, options) => apiRequest(url, options, () => { loginRequired.value = true })
const health = ref(null), error = ref(''), job = ref(null), busy = ref(false), selected = ref(null)
const selectedEdgeId = ref(null)
const loadingFile = ref(false)
const editingBlockId = ref(null)
const editingVersion = ref(null)
const editingText = ref('')
const editingSuggestion = ref('')
const proposing = ref(false)
const blockBusy = ref(false)
const actionsDisabled = computed(() => busy.value || loadingFile.value || blockBusy.value)
const openBlockIds = ref({})
let timer, disposed = false

const labels = {
  purpose_and_scope: 'Цели и объём данных',
  retention: 'Срок хранения',
  third_parties: 'Третьи лица',
  cross_border: 'Трансграничная передача',
  withdrawal: 'Отзыв согласия',
  unilateral_changes: 'Изменение условий / отказ',
  liability: 'Ответственность',
  acceptance_and_quality: 'Приёмка и качество',
  payment_and_penalties: 'Оплата и неустойки',
  other: 'Реквизиты / прочий риск',
}
const severity = { low: 'Низкий', medium: 'Средний', high: 'Высокий', critical: 'Критический' }
const preferredProvider = ref(''), preferredModel = ref(''), useFallback = ref(true)
const selectedModelSettings = computed(() => modelSettings(health.value, preferredProvider.value, preferredModel.value))
const provider = computed(() => selectedModelSettings.value.provider)
const providerLabels = {router:'Router AI PE', google:'Google Gemini'}
const servedModels = computed(() => [...new Set((job.value?.result?.calls || [])
  .map(call => call.served_by || call.model).filter(model => typeof model === 'string' && model))])
const relationColor = { contradiction: '#b93822', exception: '#1f6e5c', dependency: '#9a6c16' }
const relationLabel = { exception: 'Оговорка или исключение', contradiction: 'Возможное противоречие', dependency: 'Связанные условия' }
const blockTitles = computed(() => Object.fromEntries((result.value?.blocks || []).map((block, index) => [
  block.id, block.title && block.title !== block.id && !/^b\d+$/i.test(block.title) ? block.title : `Раздел ${index + 1}`,
])))
const selectedEdge = computed(() => (result.value?.relations || []).find(e => e.id === selectedEdgeId.value) || null)
const contradictionsCount = computed(() => (result.value?.relations || []).filter(e => e.kind === 'contradiction').length)
const toolFindingsCount = computed(() => (result.value?.risks || []).filter(r => r.source === 'deterministic_tool').length)
const editHistory = computed(() => (result.value?.edit_history || []).slice().reverse())

const graphLayout = computed(() => {
  const blocks = result.value?.blocks || []
  const rels = result.value?.relations || []
  const risks = result.value?.risks || []
  if (!rels.length) return null
  const cols = Math.min(4, blocks.length)
  const nodeW = 166, nodeH = 62, gapX = 28, gapY = 42, padX = 16, padY = 20
  const nodes = blocks.map((b, i) => {
    const col = i % cols
    const row = Math.floor(i / cols)
    const x = padX + col * (nodeW + gapX)
    const y = padY + row * (nodeH + gapY)
    const riskCount = risks.filter(r => r.block_id === b.id).length
    const title = blockTitles.value[b.id]
    const edgeHighlighted = selectedEdge.value && (selectedEdge.value.left_id === b.id || selectedEdge.value.right_id === b.id)
    return {
      ...b,
      x, y,
      cx: x + nodeW / 2,
      cy: y + nodeH / 2,
      w: nodeW,
      h: nodeH,
      riskCount,
      title,
      edgeHighlighted,
      shortTitle: title.length > 21 ? `${title.slice(0, 20)}…` : title,
    }
  })
  const byId = Object.fromEntries(nodes.map(n => [n.id, n]))
  const edges = rels.map((r, idx) => {
    const a = byId[r.left_id]
    const b = byId[r.right_id]
    if (!a || !b) return null
    const sameRow = Math.abs(a.cy - b.cy) < 1
    const mx = (a.cx + b.cx) / 2
    const my = (a.cy + b.cy) / 2
    const arcLift = a.id === b.id ? -38 : sameRow ? -28 - (idx % 3) * 10 : 0
    const ctrlX = a.id === b.id ? a.cx + 34 : mx + (sameRow ? 0 : (idx % 2 === 0 ? -24 : 24))
    const ctrlY = my + arcLift
    const d = a.id === b.id
      ? `M ${a.cx - 16} ${a.y} Q ${a.cx} ${a.y - 34} ${a.cx + 16} ${a.y}`
      : `M ${a.cx} ${a.cy} Q ${ctrlX} ${ctrlY} ${b.cx} ${b.cy}`
    return {
      id: r.id || `rel-${idx}`,
      kind: r.kind,
      left_id: r.left_id,
      right_id: r.right_id,
      color: relationColor[r.kind] || '#6b765f',
      label: `${relationLabel[r.kind]}: ${a.title} ↔ ${b.title}`,
      d,
    }
  }).filter(Boolean)
  const rows = Math.ceil(nodes.length / cols)
  return {
    width: padX * 2 + cols * nodeW + (cols - 1) * gapX,
    height: padY * 2 + rows * nodeH + Math.max(0, rows - 1) * gapY,
    nodes,
    edges,
  }
})

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer)
  const chunks = []
  for (let i = 0; i < bytes.length; i += 0x8000) {
    chunks.push(String.fromCharCode(...bytes.subarray(i, i + 0x8000)))
  }
  return btoa(chunks.join(''))
}

const stale = computed(() => Boolean(job.value?.result) && !sameDocument(job.value.input, text.value, inputOrigin.value))
const result = computed(() => stale.value ? null : job.value?.result)
const visibleRisks = computed(() => (result.value?.risks || [])
  .filter(r => !selected.value || r.block_id === selected.value)
  .map(r => ({
    ...r,
    excerpt: r.context && evidenceContext(r.context, r.context_start, r.quote_start, r.quote_end),
  })))
const visibleOpenQuestions = computed(() => (result.value?.open_questions || []).filter(q => !selected.value || q.block_id === selected.value))
const visibleRelations = computed(() => (result.value?.relations || []).filter(e => !selected.value || e.left_id === selected.value || e.right_id === selected.value))
const disputedRelations = computed(() => (result.value?.topic_scope_reviews || []).filter(e =>
  !e.same_obligation && e.left_quote && e.right_quote &&
  (!selected.value || e.left_id === selected.value || e.right_id === selected.value)))
const removedReviews = computed(() => (result.value?.context_reviews || []).filter(r => r.decision === 'remove'))
const hasHighOrCriticalRemoved = computed(() => removedReviews.value.some(r => r.severity === 'high' || r.severity === 'critical'))

function sourceBadgeLabel(item) {
  return item?.source === 'deterministic_tool' ? 'Проверка кодом' : 'ИИ-анализ'
}

function blockSegments(b) {
  const txt = b?.text || ''
  const chars = Array.from(txt)
  const base = b?.start ?? 0
  const rank = { critical: 5, high: 4, edge: 3, medium: 2, low: 1, oq: 0 }
  const spans = []
  for (const r of result.value?.risks || []) {
    if (r.block_id === b.id && r.quote_start != null && r.quote_end != null) {
      spans.push([Math.max(0, r.quote_start - base), Math.min(chars.length, r.quote_end - base), r.severity || 'medium'])
    }
  }
  for (const q of result.value?.open_questions || []) {
    if (q.block_id === b.id && q.quote_start != null && q.quote_end != null) {
      spans.push([Math.max(0, q.quote_start - base), Math.min(chars.length, q.quote_end - base), 'oq'])
    }
  }
  if (selectedEdge.value) {
    if (selectedEdge.value.left_id === b.id && selectedEdge.value.left_start != null && selectedEdge.value.left_end != null) {
      spans.push([Math.max(0, selectedEdge.value.left_start - base), Math.min(chars.length, selectedEdge.value.left_end - base), 'edge'])
    }
    if (selectedEdge.value.right_id === b.id && selectedEdge.value.right_start != null && selectedEdge.value.right_end != null) {
      spans.push([Math.max(0, selectedEdge.value.right_start - base), Math.min(chars.length, selectedEdge.value.right_end - base), 'edge'])
    }
  }
  if (!spans.length) return txt ? [{ text: txt, hit: false }] : []
  const pts = [...new Set([0, chars.length, ...spans.flatMap(([s, e]) => [s, e])])].sort((a, c) => a - c)
  const out = []
  for (let i = 0; i < pts.length - 1; i++) {
    const s = pts[i], e = pts[i + 1]
    if (e <= s) continue
    let best = null
    for (const [ss, ee, lvl] of spans) {
      if (ss <= s && ee >= e && (!best || (rank[lvl] ?? -1) > (rank[best] ?? -1))) best = lvl
    }
    const segmentText = chars.slice(s, e).join('')
    if (best) out.push({ text: segmentText, hit: true, level: best })
    else out.push({ text: segmentText, hit: false })
  }
  return out
}

async function selectGraphEdge(edge) {
  selectedEdgeId.value = selectedEdgeId.value === edge.id ? null : edge.id
  if (selectedEdgeId.value) {
    selected.value = null
    openBlockIds.value = {
      ...openBlockIds.value,
      [edge.left_id]: true,
      [edge.right_id]: true,
    }
    await nextTick()
    const el = document.getElementById(`edge-card-${edge.id}`)
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }
}

const draftChanged = computed(() => hasDraft(
  job.value?.result?.blocks.find(b => b.id === editingBlockId.value), editingText.value
))

function canDiscard() {
  return !draftChanged.value || window.confirm('Заменить несохранённый черновик?')
}

function protectDraft(event) {
  if (draftChanged.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}

function loadSample(sample) {
  if (!canDiscard()) return
  if (actionsDisabled.value) return
  text.value = sample.text
  importWarnings.value = []
  selectedDocType.value = sample.doc_type
  inputOrigin.value = 'text'
  error.value = ''
  selected.value = null
  selectedEdgeId.value = null
  editingBlockId.value = null
}

function startEditBlock(blockId, suggestion = '') {
  const b = (result.value?.blocks || []).find(item => item.id === blockId)
  if (!b || !canDiscard()) return
  showEditor(b, suggestion)
}

function showEditor(b, suggestion, value = b.text, version = job.value?.edit_version) {
  const blockId = b.id
  selected.value = null
  editingBlockId.value = blockId
  editingVersion.value = version
  editingText.value = value
  editingSuggestion.value = suggestion || ''
  openBlockIds.value = { ...openBlockIds.value, [blockId]: true }
  nextTick(() => {
    const el = document.getElementById(`block-editor-${blockId}`)
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  })
}

function cancelEditBlock() {
  if (!canDiscard()) return
  editingBlockId.value = null
  editingText.value = ''
  editingSuggestion.value = ''
}

async function restoreBlock(item) {
  if (actionsDisabled.value || !canDiscard()) return
  const block = result.value?.blocks.find(b => b.id === item.block_id)
  if (!block || !window.confirm('Вернуть выбранную версию блока и перепроверить связи?')) return
  showEditor(block, '', item.old_text)
  await saveEditedBlock()
}

async function saveEditedBlock() {
  if (!job.value?.id || !editingBlockId.value || actionsDisabled.value || !editingText.value.trim()) return
  if (hasPlaceholder(editingText.value) &&
      !window.confirm('В тексте остались заготовки в квадратных скобках. Сохранить их?')) return
  blockBusy.value = true
  error.value = ''
  try {
    const updated = await request(`/api/analyses/${job.value.id}/edit-block`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ block_id: editingBlockId.value, new_text: editingText.value, expected_version: editingVersion.value }),
    })
    job.value = updated
    if (updated.input) {
      text.value = updated.input.text
      inputOrigin.value = updated.input.input_origin || 'text'
    }
    editingBlockId.value = null
    editingSuggestion.value = ''
  } catch (e) {
    error.value = e.message || 'Не удалось перепроверить блок.'
  } finally {
    blockBusy.value = false
  }
}

async function rewriteBlock(blockId) {
  const block = result.value?.blocks.find(b => b.id === blockId)
  if (!job.value?.id || !block || actionsDisabled.value || !canDiscard()) return
  blockBusy.value = proposing.value = true
  error.value = ''
  try {
    const draft = await request(`/api/analyses/${job.value.id}/suggest-block`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ block_id: blockId, expected_version: job.value.edit_version }),
    })
    showEditor(block, draft.changes_summary, draft.new_text, draft.edit_version)
  } catch (e) {
    error.value = e.message || 'Не удалось подготовить предложение.'
  } finally {
    blockBusy.value = proposing.value = false
  }
}

function downloadDocx(mode) {
  if (!job.value?.id) return
  window.location.href = `/api/analyses/${encodeURIComponent(job.value.id)}/export.docx?mode=${encodeURIComponent(mode)}`
}

function downloadJson() {
  if (!result.value) return
  const blob = new Blob([JSON.stringify(result.value, null, 2)], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `legaltech-analysis-${(job.value?.id || 'export').slice(0, 8)}.json`
  a.click()
  URL.revokeObjectURL(url)
}

function refreshRestoredPage(event) {
  if (event.persisted && health.value?.hosted) window.location.reload()
}

onMounted(async () => {
  window.addEventListener('beforeunload', protectDraft)
  window.addEventListener('pageshow', refreshRestoredPage)
  try {
    health.value = await request('/api/health')
    try {
      const sData = await request('/api/samples')
      samples.value = sData.samples || []
    } catch { samples.value = [] }
    const saved = new URLSearchParams(window.location.search).get('analysis') || localStorage.getItem('legaltech-last-analysis')
    if (saved) { busy.value = true; await poll(saved, true) }
  } catch (e) {
    loginRequired.value = e.status === 401
    error.value = loginRequired.value ? e.message : 'Приложение временно недоступно. Обновите страницу через минуту.'
  }
})

onBeforeUnmount(() => {
  disposed = true
  clearTimeout(timer)
  window.removeEventListener('beforeunload', protectDraft)
  window.removeEventListener('pageshow', refreshRestoredPage)
})

async function poll(id, restore = false) {
  try {
    const next = await request('/api/analyses/' + id)
    if (disposed) return
    job.value = next
    if (restore && next.input) {
      importWarnings.value = []
      text.value = next.input.text
      inputOrigin.value = next.input.input_origin || 'text'
      if (next.input.doc_type) selectedDocType.value = next.input.doc_type
    }
    error.value = ''
    if (['queued', 'running'].includes(next.status)) timer = setTimeout(() => poll(id), 2000)
    else { busy.value = false; error.value = statusErrorMessage(next) }
  } catch (e) {
    if (disposed) return
    if (e.status === 401) {
      clearTimeout(timer)
      busy.value = false
      loginRequired.value = true
      error.value = e.message
    } else if (e.status === 404) {
      error.value = 'Анализ недоступен в этой сессии. Добавьте документ и запустите новый.'; busy.value = false; job.value = null
      localStorage.removeItem('legaltech-last-analysis'); history.replaceState(null, '', window.location.pathname)
    } else {
      error.value = 'Связь временно прервалась. Продолжаем ожидать тот же анализ.'; busy.value = true
      timer = setTimeout(() => poll(id, restore), 5000)
    }
  }
}

async function analyze() {
  if (!canDiscard()) return
  if (actionsDisabled.value || !provider.value) return
  error.value = ''; selected.value = null; selectedEdgeId.value = null; editingBlockId.value = null
  busy.value = true; job.value = null
  try {
    const started = await request('/api/analyses', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text: text.value,
        doc_type: selectedDocType.value,
        input_origin: inputOrigin.value,
        provider: provider.value,
        model: selectedModelSettings.value.model,
        fallback: useFallback.value,
      }),
    })
    if (!disposed) {
      job.value = started
      localStorage.setItem('legaltech-last-analysis', started.id)
      history.replaceState(null, '', '?analysis=' + encodeURIComponent(started.id))
      await poll(started.id)
    }
  } catch (e) { error.value = e.message; busy.value = false }
}

async function resume(action = 'resume', confirmNewRequest = false) {
  if (!canDiscard()) return
  if (!job.value?.id || actionsDisabled.value) return
  if (confirmNewRequest) {
    if (!job.value.restart_available || action !== 'retry') return
    if (!window.confirm('Предыдущая задача Router могла быть принята и ещё выполняться. Новый запрос может продублировать работу и дополнительно израсходовать квоту API. Он не отменяет прежнюю задачу. Отправить новый запрос?')) return
  } else if (action === 'retry' && !window.confirm('Повторить незавершённый шаг анализа?')) return
  busy.value = true; error.value = ''
  try { await request('/api/analyses/' + job.value.id + '/' + action, recoveryRequest(confirmNewRequest)); await poll(job.value.id) }
  catch (e) { error.value = e.message; busy.value = false }
}

async function loadHistory() {
  try { historyItems.value = (await request('/api/analyses')).analyses }
  catch (e) { error.value = e.message }
}

async function openHistory(id) {
  if (!canDiscard()) return
  if (actionsDisabled.value) return
  busy.value = true
  selected.value = null
  selectedEdgeId.value = null
  editingBlockId.value = null
  localStorage.setItem('legaltech-last-analysis', id)
  history.replaceState(null, '', '?analysis=' + encodeURIComponent(id))
  await poll(id, true)
}

async function loadFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || actionsDisabled.value || !canDiscard()) return
  const ext = (file.name.split('.').pop() || '').toLowerCase()
  const isText = ext === 'txt' || file.type === 'text/plain'
  if (!isText && !['pdf', 'docx'].includes(ext)) { error.value = 'Поддерживаются только файлы .txt, .pdf и .docx.'; return }
  if (isText && file.size > 1000000) { error.value = 'Выберите текстовый файл до 1 МБ.'; return }
  if (!isText && file.size > 5000000) { error.value = 'Выберите файл .pdf или .docx до 5 МБ.'; return }
  editingBlockId.value = null
  importWarnings.value = []
  loadingFile.value = true
  error.value = ''
  try {
    const bytes = await file.arrayBuffer()
    if (isText) {
      let value
      try { value = decodeText(bytes) } catch {
        error.value = 'Файл не в UTF-8. Сохраните его в UTF-8 и загрузите снова.'
        return
      }
      if (value.length > MAX_DOCUMENT_CHARS) { error.value = `Текст должен содержать не более ${MAX_DOCUMENT_CHARS.toLocaleString('ru-RU')} символов.`; return }
      text.value = value
      inputOrigin.value = 'text'
      return
    }
    const content_base64 = arrayBufferToBase64(bytes)
    const extracted = await request('/api/extract-file', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ filename: file.name, content_base64 }) })
    importWarnings.value = extracted.warnings || []
    text.value = extracted.text; inputOrigin.value = extracted.origin || 'text'
  } catch (e) { error.value = e.message || 'Не удалось извлечь текст из файла.' }
  finally { loadingFile.value = false }
}

async function removeAnalysis() {
  if (!canDiscard()) return
  if (!job.value?.id || actionsDisabled.value || !window.confirm('Удалить анализ и исходный текст из истории приложения?')) return
  try {
    await request('/api/analyses/' + job.value.id, { method: 'DELETE' })
    job.value = null; text.value = ''; selected.value = null; selectedEdgeId.value = null; editingBlockId.value = null; error.value = ''
    localStorage.removeItem('legaltech-last-analysis'); history.replaceState(null, '', window.location.pathname)
    await loadHistory()
  } catch (e) { error.value = e.message }
}
</script>

<template>
  <main>
    <header>
      <a class="brand" href="/">LegalTech</a>
      <form v-if="health?.hosted" method="post" action="/logout">
        <button class="text-button" type="submit">Выйти</button>
      </form>
    </header>
    <section class="intro">
      <h1>Модульный конструктор договоров</h1>
      <p>Разберите договор на смысловые блоки, проверьте формулировки кодом и ИИ, отредактируйте проблемные пункты с перепроверкой связей и выгрузите готовый .docx.</p>
    </section>
    <div class="workspace">
      <section class="input-panel">
        <div class="section-heading"><h2>Документ</h2></div>
        <div v-if="samples.length" class="samples-bar">
          <span class="samples-title">Загрузить пример в 1 клик:</span>
          <div class="samples-grid">
            <button v-for="s in samples" :key="s.id" type="button" class="chip-button" :disabled="actionsDisabled" @click="loadSample(s)">
              {{ s.title }}
            </button>
          </div>
        </div>
        <label for="doc-type-select">Тип документа
          <select id="doc-type-select" v-model="selectedDocType" :disabled="actionsDisabled">
            <option value="unknown">Автоопределение</option>
            <option value="consent">Согласие ПДн</option>
            <option value="privacy">Политика ПДн</option>
            <option value="terms">Оферта / ПС</option>
            <option value="service_contract">Договор услуг (гл. 39 ГК РФ)</option>
          </select>
        </label>
        <label class="text-label" for="document">Текст документа <span>{{ text.length.toLocaleString('ru-RU') }} / {{ MAX_DOCUMENT_CHARS.toLocaleString('ru-RU') }}</span></label>
        <p v-for="warning in importWarnings" :key="warning" role="alert">{{ warning }}</p>
        <textarea id="document" v-model="text" :disabled="actionsDisabled || draftChanged" :maxlength="MAX_DOCUMENT_CHARS" placeholder="Вставьте текст или загрузите файл .txt, .pdf, .docx…" @input="inputOrigin='text'"></textarea>
        <label class="file-input">Загрузить .txt / .pdf / .docx<input type="file" accept=".txt,.pdf,.docx,text/plain,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" :disabled="actionsDisabled" @change="loadFile"></label>
        <p class="privacy">При запуске текст передаётся сервису ИИ. Используйте публичные или учебные документы.</p>
        <details v-if="provider" class="limitations">
          <summary>Модель ИИ и резервные модели (для нового анализа)</summary>
          <label for="provider-select">Подключение
            <select id="provider-select" :value="provider" :disabled="actionsDisabled"
                    @change="preferredProvider=$event.target.value; preferredModel=''">
              <option v-for="p in selectedModelSettings.providers" :key="p" :value="p">{{ providerLabels[p] }}</option>
            </select>
          </label>
          <label for="model-select">Модель
            <select id="model-select" :value="selectedModelSettings.model" :disabled="actionsDisabled" @change="preferredModel=$event.target.value">
              <option v-for="m in selectedModelSettings.models" :key="m" :value="m">{{ m }}</option>
            </select>
          </label>
          <label><input type="checkbox" v-model="useFallback" :disabled="actionsDisabled"> Разрешить резервные модели и подключения</label>
          <p>Доступность зависит от квоты и сервиса. Резервный режим может увеличить число запросов и использовать другую модель. Для сравнения моделей отключите его. Незавершённый запрос автоматически не заменяется.</p>
        </details>
        <p v-if="health && !provider" class="error" role="alert">Анализ пока недоступен. Владелец приложения должен настроить подключение к ИИ.</p>
        <button class="primary" :disabled="actionsDisabled || text.trim().length<20 || !provider" @click="analyze">{{ busy ? 'Анализируем документ…' : 'Проанализировать документ' }}</button>
        <p v-if="loadingFile" class="muted" role="status">Извлекаем текст из файла…</p>
        <p v-if="busy" class="muted" role="status">{{ PROGRESS_STAGE_LABELS[job?.progress?.stage] || 'Подготавливаем анализ.' }} Это может занять несколько минут.</p>
        <p v-if="blockBusy" class="muted" role="status">{{ proposing ? 'Готовим предложение без сохранения…' : 'Перепроверяем изменённый блок и связанные условия…' }}</p>
        <p v-if="error" class="error" role="alert">{{ error }} <a v-if="loginRequired" href="/login">Войти снова</a></p>
        <button v-if="['failed','partial'].includes(job?.status) && !busy" class="text-button" :disabled="actionsDisabled" @click="resume(job.retry_action)">Продолжить анализ</button>
        <template v-if="['failed','partial'].includes(job?.status) && !busy && job.restart_available">
          <button class="text-button" :disabled="actionsDisabled" @click="resume('retry', true)">Отправить новый запрос…</button>
          <p class="muted" role="status">Предыдущая задача могла остаться активной. Можно оставить текущий результат без новых запросов.</p>
        </template>
        <details v-if="!busy" class="limitations" @toggle="$event.currentTarget.open && loadHistory()">
          <summary>История анализов</summary>
          <p v-for="item in historyItems" :key="item.id"><button class="text-button" :disabled="actionsDisabled" @click="openHistory(item.id)">{{ new Date(item.created_at).toLocaleString('ru-RU') }}</button></p>
          <p class="muted">История доступна в этой сессии браузера до 7 дней.</p>
          <button v-if="job" class="text-button" :disabled="actionsDisabled" @click="removeAnalysis">Удалить текущий анализ</button>
        </details>
      </section>
      <section class="output-panel" aria-live="polite">
        <div class="section-heading">
          <h2>Результат</h2>
          <div v-if="result" class="doc-meta-badges">
            <span class="badge detected">{{ DOC_TYPE_LABELS[result.detected_doc_type || result.doc_type] || 'Документ' }}</span>
            <span v-if="result.doc_type_source" class="muted small-meta">{{ DOC_TYPE_SOURCE_LABELS[result.doc_type_source] || result.doc_type_source }}</span>
          </div>
        </div>
        <p v-if="job?.input?.model" class="muted small-meta">Запрошено: {{ providerLabels[job.input.provider] || job.input.provider }} / {{ job.input.model }}.
          Резервные модели: {{ job.input.fallback === false ? 'выключены' : 'включены' }}.
          <span v-if="servedModels.length">Ответы получены от: {{ servedModels.join(', ') }}.</span>
        </p>
        <p v-if="stale" class="notice">Документ изменился. Запустите анализ обновлённого текста.</p>
        <div v-if="!result" class="empty"><h3>{{ busy ? 'Готовим разбор' : 'Здесь появится разбор' }}</h3></div>
        <template v-else>
          <p v-if="result.rules_only" class="notice" role="status">{{ result.scope_notice }} Выполнена только проверка правил кодом. Юридический анализ ИИ не проводился.</p>
          <p v-else-if="result.scope_notice" class="notice" role="status">{{ result.scope_notice }}</p>
          <template v-if="result.drafting_errors?.length">
            <h3>Ошибки оформления и сроков</h3>
            <article v-for="e in result.drafting_errors" :key="e.start" class="risk">
              <blockquote>{{ e.quote }}</blockquote><p>{{ e.reason }}</p>
            </article>
          </template>
          <div class="metrics">
            <div><strong>{{ result.blocks.length }}</strong><span>Смысловые блоки</span></div>
            <div><strong>{{ result.risks.length }}</strong><span>Возможные риски</span></div>
            <div><strong>{{ contradictionsCount }}</strong><span>Противоречия</span></div>
            <div><strong>{{ toolFindingsCount }}</strong><span>Проверка кодом</span></div>
            <div><strong>{{ result.open_questions?.length || 0 }}</strong><span>Вопросы</span></div>
          </div>
          <div v-if="!result.rules_only" class="export-bar">
            <button type="button" class="secondary-button" @click="downloadDocx('clean')">Скачать договор (.docx)</button>
            <button type="button" class="secondary-button" @click="downloadDocx('annotated')">Скачать отчёт с правками (.docx)</button>
            <button type="button" class="secondary-button" @click="downloadJson">Скачать JSON</button>
          </div>
          <p v-if="result.partial" class="notice">Анализ блоков готов. Незавершённые проверки можно продолжить.</p>
          <ul v-if="result.partial && result.review_failures?.length" class="notice" role="status">
            <li v-for="(failure, i) in result.review_failures" :key="i">{{ reviewFailureLabel(failure) }}</li>
          </ul>
          <p v-if="result.relation_review?.status==='no_candidates'" class="notice">Проверка связей между разделами не выполнена: не удалось выбрать пары условий для сравнения.</p>

          <details v-if="graphLayout" class="graph-card" open>
            <summary>Схема связей между разделами (кликните по ребру или блоку)</summary>
            <div class="graph-header">
              <div class="graph-legend">
                <span><i style="background:#b93822"></i>противоречие</span>
                <span><i style="background:#1f6e5c"></i>исключение</span>
                <span><i style="background:#9a6c16"></i>зависимость</span>
              </div>
              <button v-if="selectedEdgeId" type="button" class="text-button" @click="selectedEdgeId=null">Снять выделение связи</button>
            </div>
            <svg class="relation-svg" :viewBox="`0 0 ${graphLayout.width} ${graphLayout.height}`" role="img">
              <g v-for="edge in graphLayout.edges" :key="edge.id" class="graph-edge" :class="{ active: selectedEdgeId === edge.id }" @click="selectGraphEdge(edge)">
                <path :d="edge.d" stroke="transparent" stroke-width="12" fill="none" />
                <path :d="edge.d" :stroke="edge.color" :stroke-width="selectedEdgeId === edge.id ? 3.6 : 2" fill="none" :stroke-opacity="selectedEdgeId && selectedEdgeId !== edge.id ? 0.28 : 0.88"><title>{{ edge.label }}</title></path>
              </g>
              <g v-for="node in graphLayout.nodes" :key="node.id" class="graph-node" :class="{ active: selected === node.id, 'edge-linked': node.edgeHighlighted }" @click="selected = selected === node.id ? null : node.id">
                <rect :x="node.x" :y="node.y" :width="node.w" :height="node.h" rx="8" />
                <title>{{ node.title }}</title>
                <text :x="node.x+10" :y="node.y+25" class="gn-title">{{ node.shortTitle }}</text>
                <text :x="node.x+10" :y="node.y+45" class="gn-meta">Риски: {{ node.riskCount }}</text>
              </g>
            </svg>
          </details>

          <div v-if="editHistory.length" class="diff-history">
            <h3>Журнал правок ({{ editHistory.length }})</h3>
            <article v-for="(item, idx) in editHistory" :key="'eh'+idx" class="diff-card">
              <div class="risk-heading">
                <span>Блок {{ blockTitles[item.block_id] || 'не указан' }}</span>
                <span class="badge delta">Рисков: {{ item.risks_before }} → {{ item.risks_after }} · Противоречий: {{ item.contradictions_before }} → {{ item.contradictions_after }}</span>
              </div>
              <p v-if="idx === 0" role="status">Проверен изменённый блок и связанные с ним пункты. Полный анализ можно запустить кнопкой «Проанализировать документ».</p>
              <button type="button" class="secondary-button" :disabled="actionsDisabled" @click="restoreBlock(item)">Вернуть прежнюю редакцию</button>
              <p v-if="item.changes_summary" class="muted">{{ item.changes_summary }}</p>
              <div class="diff-grid">
                <div v-for="(ln, li) in computeLineDiff(item.old_text, item.new_text)" :key="li" class="diff-line" :class="ln.type">
                  <span class="diff-sign">{{ ln.type === 'added' ? '+' : ln.type === 'removed' ? '−' : ' ' }}</span>{{ ln.text }}
                </div>
              </div>
            </article>
          </div>

          <p v-if="result.topic_review === 'unchecked'" class="notice">Дополнительная проверка противоречий не завершена.</p>
          <h3>Что стоит проверить <button v-if="selected" class="text-button" @click="selected=null">Показать все разделы</button></h3>
          <p v-if="!visibleRisks.length" class="muted">Проверены реквизиты и индексы. <template v-if="!result.rules_only">Также проверены формулировки по критериям выбранного типа и связи в отобранных пунктах.</template></p>
          <p v-if="!result.rules_only && !visibleRisks.length" class="muted">{{ selected ? 'В этом разделе замечаний нет.' : 'В проверенных формулировках риски не найдены.' }}</p>
          <article v-for="(r,i) in visibleRisks" :key="i" class="risk">
            <div class="risk-heading">
              <span>{{ labels[r.category] || 'Замечание к формулировке' }}</span>
              <span class="badge-group">
                <span class="badge" :class="r.source === 'deterministic_tool' ? 'tool' : 'llm'">{{ sourceBadgeLabel(r) }}</span>
                <span class="badge" :class="r.severity">{{ severity[r.severity] }}</span>
              </span>
            </div>
            <blockquote v-if="r.excerpt">{{ r.excerpt.before }}<mark>{{ r.quote }}</mark>{{ r.excerpt.after }}</blockquote>
            <blockquote v-else>{{ r.quote }}</blockquote>
            <p>{{ r.reason }}</p>
            <p v-for="other in r.other_mentions" :key="other.quote_start" class="muted">Также в тексте — {{ other.quote }}</p>
            <p v-if="r.context_review==='unchecked'" class="notice">Оговорки не проверены. Сверьте связанные пункты.</p>
            <p v-if="r.legal_source" class="muted">Норма для сверки: {{ r.legal_source }}</p>
            <p v-if="r.context_status==='review_with_related_clause'" class="notice">Для этого условия найдена оговорка. Рассмотрите обе формулировки вместе.</p>
            <template v-if="r.context_status==='conflict_with_other_clause'">
              <p class="notice">{{ r.context_note || 'Проверьте вместе со связанным пунктом: формулировки противоречат друг другу.' }}</p>
              <blockquote v-if="r.related_clause_quote">{{ r.related_clause_quote }}</blockquote>
            </template>
            <p v-if="r.context_status==='inline_caveat'" class="notice">{{ r.context_note || 'В самой формулировке есть оговорка, но она не устраняет риск; требуется проверка.' }}</p>
            <div v-if="r.suggestion" class="suggestion"><span>Что можно уточнить</span><p>{{ r.suggestion }}</p></div>
            <div v-if="!result.rules_only" class="risk-actions">
              <small v-if="blockTitles[r.block_id]">Раздел: {{ blockTitles[r.block_id] }}</small>
              <button type="button" class="text-button" :disabled="actionsDisabled" @click="startEditBlock(r.block_id, r.suggestion)">Открыть с подсказкой</button>
            </div>
          </article>

          <details v-if="removedReviews.length" :open="hasHighOrCriticalRemoved">
            <summary>Снятые замечания ({{ removedReviews.length }})</summary>
            <p v-for="(r,i) in removedReviews" :key="i">
              <span v-if="r.severity && severity[r.severity]" class="badge" :class="r.severity">{{ severity[r.severity] }}</span>
              {{ r.quote }} — {{ r.reason }} <template v-if="r.evidence">«{{ r.evidence }}»</template>
            </p>
          </details>
          <template v-if="visibleOpenQuestions.length">
            <h3>Вопросы для уточнения</h3>
            <article v-for="(q,i) in visibleOpenQuestions" :key="'oq'+i" class="risk">
              <div class="risk-heading"><span>{{ labels[q.category] || 'Условие договора' }}</span></div>
              <blockquote>{{ q.quote }}</blockquote>
              <p><strong>Чего не хватает в тексте:</strong> {{ q.missing_fact }}</p>
              <p v-if="q.internal_clause_present && q.resolved_block_ids?.length" class="notice">Упомянутый пункт присутствует в этом же документе ({{ q.resolved_block_ids.map(id => blockTitles[id] || id).join(', ') }}).</p>
              <p><strong>Что уточнить:</strong> {{ q.question_for_lawyer }}</p>
              <small v-if="blockTitles[q.block_id]">Раздел: {{ blockTitles[q.block_id] }}</small>
            </article>
          </template>

          <h3 v-if="visibleRelations.length || result.relation_review?.status==='completed'">Связи между условиями</h3>
          <p v-if="result.relation_review?.status==='completed' && !visibleRelations.length && !disputedRelations.length" class="muted">Связи в проверенных условиях не найдены.</p>
          <details v-if="disputedRelations.length">
            <summary>Спорные пары ({{ disputedRelations.length }})</summary>
            <p class="muted">Проверки разошлись в оценке. Эти пары не включены в счётчик противоречий.</p>
            <article v-for="(pair,i) in disputedRelations" :key="i" class="risk">
              <blockquote>{{ pair.left_quote }}</blockquote>
              <blockquote>{{ pair.right_quote }}</blockquote>
              <p><strong>Возможное противоречие.</strong> {{ pair.explanation }}</p>
              <p><strong>Почему возникло сомнение.</strong> {{ pair.reason }}</p>
            </article>
          </details>
          <article
            v-for="(edge,i) in visibleRelations"
            :id="`edge-card-${edge.id}`"
            :key="edge.id || 'edge'+i"
            class="risk edge-card"
            :class="{ highlighted: selectedEdgeId === edge.id }"
            @click="selectGraphEdge(edge)"
          >
            <div class="risk-heading">
              <strong>{{ relationLabel[edge.kind] }}</strong>
              <span v-if="edge.semantic_status === 'unchecked'" class="notice">Смысл не проверен</span>
              <span class="badge" :class="edge.source === 'deterministic_tool' ? 'tool' : 'llm'">{{ sourceBadgeLabel(edge) }}</span>
            </div>
            <blockquote>{{ edge.left_quote }}</blockquote><small v-if="blockTitles[edge.left_id]">{{ blockTitles[edge.left_id] }}</small>
            <blockquote>{{ edge.right_quote }}</blockquote><small v-if="blockTitles[edge.right_id]">{{ blockTitles[edge.right_id] }}</small>
            <p>{{ edge.explanation }}</p>
          </article>

          <h3>Смысловые блоки документа</h3>
          <div class="block-tabs">
            <button :class="{ active: !selected }" @click="selected=null">Все разделы</button>
            <button v-for="b in result.blocks" :key="b.id" :class="{ active: selected === b.id }" @click="selected = selected === b.id ? null : b.id">{{ blockTitles[b.id] }}</button>
          </div>
          <details
            v-for="b in result.blocks.filter(b => !selected || b.id === selected)"
            :key="b.id"
            class="block"
            :open="Boolean(openBlockIds[b.id] || editingBlockId === b.id || selected === b.id)"
            @toggle="openBlockIds[b.id] = $event.currentTarget.open"
          >
            <summary>{{ blockTitles[b.id] }}</summary>
            <p>{{ b.summary }}</p>
            <div v-if="!result.rules_only" class="block-actions">
              <button type="button" class="secondary-button" :disabled="actionsDisabled" @click="startEditBlock(b.id)">Редактировать блок</button>
              <button type="button" class="secondary-button accent" :disabled="actionsDisabled" @click="rewriteBlock(b.id)">Предложить редакцию</button>
            </div>
            <div v-if="editingBlockId === b.id" :id="`block-editor-${b.id}`" class="block-editor">
              <p v-if="editingSuggestion" class="notice"><strong>Подсказка:</strong> {{ editingSuggestion }}</p>
              <p class="muted">Черновик. До сохранения документ не изменится.</p>
              <textarea v-model="editingText" :disabled="actionsDisabled" rows="7"></textarea>
              <p v-if="hasPlaceholder(editingText)" class="notice">Проверьте заготовки в квадратных скобках.</p>
              <div v-if="draftChanged" class="diff-grid" aria-label="Было и стало">
                <div v-for="(ln, i) in computeLineDiff(b.text, editingText)" :key="i" class="diff-line" :class="ln.type">
                  <span class="diff-sign">{{ ln.type === 'added' ? '+' : ln.type === 'removed' ? '−' : ' ' }}</span>{{ ln.text }}
                </div>
              </div>
              <div v-if="!result.rules_only" class="block-actions">
                <button type="button" class="primary-small" :disabled="actionsDisabled || !editingText.trim()" @click="saveEditedBlock">Сохранить и перепроверить</button>
                <button type="button" class="text-button" :disabled="actionsDisabled" @click="cancelEditBlock">Отмена</button>
              </div>
            </div>
            <pre v-else><template v-for="(seg, idx) in blockSegments(b)" :key="idx"><mark v-if="seg.hit" :class="'mark-' + seg.level">{{ seg.text }}</mark><span v-else>{{ seg.text }}</span></template></pre>
          </details>
        </template>
      </section>
    </div>
    <footer>LegalTech · ANTEI × ИТМО</footer>
  </main>
</template>

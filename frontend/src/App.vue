<script setup>
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { sameDocument, decodeText, evidenceContext, request } from './analysis-state.js'
const text = ref(''), inputOrigin = ref('text')
const historyItems = ref([])
const health = ref(null), error = ref(''), job = ref(null), busy = ref(false), selected = ref(null)
const loadingFile = ref(false)
let timer, disposed = false
const labels = { purpose_and_scope:'Цели и объём данных', retention:'Срок хранения', third_parties:'Третьи лица', cross_border:'Трансграничная передача', withdrawal:'Отзыв согласия', unilateral_changes:'Изменение условий', liability:'Ответственность', other:'Другой риск' }
const severity = {low:'Низкий', medium:'Средний', high:'Высокий', critical:'Критический'}
const provider = computed(() => {
  if (health.value?.router_configured) return 'router'
  if (health.value?.google_configured) return 'google'
  return null
})
const relationColor = {contradiction:'#b93822', exception:'#1f6e5c', dependency:'#9a6c16'}
const relationLabel = {exception:'Оговорка или исключение', contradiction:'Возможное противоречие', dependency:'Связанные условия'}
const blockTitles = computed(() => Object.fromEntries((result.value?.blocks || []).map((block, index) => [block.id, block.title || `Раздел ${index + 1}`])))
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
    return {
      ...b,
      x, y,
      cx: x + nodeW / 2,
      cy: y + nodeH / 2,
      w: nodeW,
      h: nodeH,
      riskCount,
      title,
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
function blockSegments(b) {
  const txt = b?.text || ''
  const chars = Array.from(txt)
  const base = b?.start ?? 0
  const rank = { critical: 4, high: 3, medium: 2, low: 1, oq: 0 }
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
function refreshRestoredPage(event) {
  if (event.persisted && health.value?.hosted) window.location.reload()
}
onMounted(async () => {
  window.addEventListener('pageshow', refreshRestoredPage)
  try {
    health.value = await request('/api/health')
    const saved = new URLSearchParams(window.location.search).get('analysis') || localStorage.getItem('legaltech-last-analysis')
    if (saved) {busy.value = true; await poll(saved,true)}
  } catch {error.value='Приложение временно недоступно. Обновите страницу через минуту.'}
})
onBeforeUnmount(() => {
  disposed = true
  clearTimeout(timer)
  window.removeEventListener('pageshow', refreshRestoredPage)
})
async function poll(id, restore=false) {
  try {
    const next = await request('/api/analyses/' + id)
    if (disposed) return
    job.value = next
    if (restore && next.input) {
      text.value = next.input.text
      inputOrigin.value = next.input.input_origin || 'text'
    }
    error.value=''
    if (['queued','running'].includes(next.status)) timer = setTimeout(() => poll(id), 2000)
    else { busy.value = false; if (next.status === 'failed') error.value = 'Не удалось завершить анализ. Попробуйте продолжить.' }
  } catch (e) {
    if (disposed) return
    if (e.status===404) {
      error.value='Анализ недоступен в этой сессии. Добавьте документ и запустите новый.'; busy.value=false; job.value=null
      localStorage.removeItem('legaltech-last-analysis');history.replaceState(null,'',window.location.pathname)
    } else {
      error.value='Связь временно прервалась. Продолжаем ожидать тот же анализ.';busy.value=true
      timer=setTimeout(()=>poll(id,restore),5000)
    }
  }
}
async function analyze() {
  if (busy.value || loadingFile.value || !provider.value) return
  error.value=''; selected.value=null; busy.value=true; job.value=null
  try {
    const started = await request('/api/analyses', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({text: text.value, input_origin: inputOrigin.value, provider: provider.value}),
    })
    if (!disposed) {job.value=started; localStorage.setItem('legaltech-last-analysis', started.id); history.replaceState(null,'','?analysis='+encodeURIComponent(started.id)); await poll(started.id)}
  } catch (e) {error.value=e.message; busy.value=false}
}
async function resume(action="resume") {
  if (!job.value?.id || busy.value || loadingFile.value) return
  if (action==='retry' && !window.confirm('Повторить незавершённый шаг анализа?')) return
  busy.value=true;error.value=''
  try {await request('/api/analyses/'+job.value.id+'/'+action,{method:'POST'});await poll(job.value.id)}
  catch(e){error.value=e.message;busy.value=false}
}
async function loadHistory() {
  try {historyItems.value=(await request('/api/analyses')).analyses}
  catch(e){error.value=e.message}
}
async function openHistory(id) {
  if (busy.value || loadingFile.value) return
  busy.value = true
  selected.value = null
  localStorage.setItem('legaltech-last-analysis',id)
  history.replaceState(null,'','?analysis='+encodeURIComponent(id))
  await poll(id,true)
}
async function loadFile(event) {
  const file=event.target.files?.[0]
  event.target.value = ''
  if (!file || busy.value || loadingFile.value) return
  const ext=(file.name.split('.').pop() || '').toLowerCase()
  const isText = ext === 'txt' || file.type === 'text/plain'
  if (!isText && !['pdf','docx'].includes(ext)) {error.value='Поддерживаются только файлы .txt, .pdf и .docx.'; return}
  if (isText && file.size > 500000) {error.value='Выберите текстовый файл до 500 КБ.'; return}
  if (!isText && file.size > 5000000) {error.value='Выберите файл .pdf или .docx до 5 МБ.'; return}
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
      if (value.length > 120000) {error.value='Текст должен содержать не более 120 000 символов.'; return}
      text.value = value
      inputOrigin.value = 'text'
      return
    }
    const content_base64 = arrayBufferToBase64(bytes)
    const extracted=await request('/api/extract-file',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({filename:file.name,content_base64})})
    text.value=extracted.text; inputOrigin.value=extracted.origin || 'text'
  } catch (e) {error.value=e.message || 'Не удалось извлечь текст из файла.'}
  finally {loadingFile.value = false}
}
async function removeAnalysis() {
  if (!job.value?.id || busy.value || loadingFile.value || !window.confirm('Удалить анализ и исходный текст из истории приложения?')) return
  try {
    await request('/api/analyses/'+job.value.id,{method:'DELETE'})
    job.value=null;text.value='';selected.value=null;error.value=''
    localStorage.removeItem('legaltech-last-analysis');history.replaceState(null,'',window.location.pathname)
    await loadHistory()
  } catch(e){error.value=e.message}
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
      <h1>Анализ документов</h1>
      <p>Загрузите файл или вставьте текст. Вы получите разбивку на смысловые блоки, замечания к условиям и цитаты, на которых они основаны.</p>
    </section>
    <div class="workspace">
      <section class="input-panel">
        <div class="section-heading"><h2>Документ</h2></div>
        <label class="text-label" for="document">Текст документа <span>{{text.length.toLocaleString('ru-RU')}} / 120 000</span></label>
        <textarea id="document" v-model="text" :disabled="busy || loadingFile" maxlength="120000" placeholder="Вставьте текст или загрузите файл .txt, .pdf, .docx…" @input="inputOrigin='text'"></textarea>
        <label class="file-input">Загрузить .txt / .pdf / .docx<input type="file" accept=".txt,.pdf,.docx,text/plain,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" :disabled="busy || loadingFile" @change="loadFile"></label>
        <p class="privacy">При запуске текст передаётся сервису ИИ. Используйте публичные или учебные документы.</p>
        <p v-if="health && !provider" class="error" role="alert">Анализ пока недоступен. Владелец приложения должен настроить подключение к ИИ.</p>
        <button class="primary" :disabled="busy || loadingFile || text.trim().length<20 || !provider" @click="analyze">{{busy ? 'Анализируем документ…' : 'Проанализировать документ'}}</button>
        <p v-if="loadingFile" class="muted" role="status">Извлекаем текст из файла…</p>
        <p v-if="busy" class="muted" role="status">{{({segmentation:'Выделяем смысловые блоки.',risk_analysis:'Проверяем формулировки.',relations:'Проверяем связи между разделами.'})[job?.progress?.stage] || 'Подготавливаем анализ.'}} Это может занять несколько минут.</p>
        <p v-if="error" class="error" role="alert">{{error}}</p>
        <button v-if="['failed','partial'].includes(job?.status) && !busy" class="text-button" :disabled="loadingFile" @click="resume(job.retry_action)">Продолжить анализ</button>
        <details v-if="!busy" class="limitations" @toggle="$event.currentTarget.open && loadHistory()">
          <summary>История анализов</summary>
          <p v-for="item in historyItems" :key="item.id"><button class="text-button" :disabled="loadingFile" @click="openHistory(item.id)">{{new Date(item.created_at).toLocaleString('ru-RU')}}</button></p>
          <p class="muted">История доступна в этой сессии браузера до 7 дней.</p>
          <button v-if="job" class="text-button" :disabled="loadingFile" @click="removeAnalysis">Удалить текущий анализ</button>
        </details>
      </section>
      <section class="output-panel" aria-live="polite">
        <div class="section-heading"><h2>Результат</h2></div>
        <p v-if="stale" class="notice">Документ изменился. Запустите анализ обновлённого текста.</p>
        <div v-if="!result" class="empty"><h3>{{busy ? 'Готовим разбор' : 'Здесь появится разбор'}}</h3></div>
        <template v-else>
          <div class="metrics"><div><strong>{{result.blocks.length}}</strong><span>Смысловые блоки</span></div><div><strong>{{result.risks.length}}</strong><span>Возможные риски</span></div><div><strong>{{result.open_questions?.length || 0}}</strong><span>Вопросы для уточнения</span></div></div>
          <p v-if="result.partial" class="notice">Анализ блоков готов. Проверку связей можно продолжить.</p>
          <p v-if="result.relation_review?.status==='no_candidates'" class="notice">Проверка связей между разделами не выполнена: не удалось выбрать пары условий для сравнения.</p>
          <details v-if="graphLayout" class="graph-card">
            <summary>Схема связей между разделами</summary>
            <div class="graph-header">
              <div class="graph-legend">
                <span><i style="background:#b93822"></i>противоречие</span>
                <span><i style="background:#1f6e5c"></i>исключение</span>
                <span><i style="background:#9a6c16"></i>зависимость</span>
              </div>
            </div>
            <svg class="relation-svg" :viewBox="`0 0 ${graphLayout.width} ${graphLayout.height}`" role="img">
              <path v-for="edge in graphLayout.edges" :key="edge.id" :d="edge.d" :stroke="edge.color" stroke-width="2" fill="none" stroke-opacity="0.82"><title>{{edge.label}}</title></path>
              <g v-for="node in graphLayout.nodes" :key="node.id" class="graph-node" :class="{active: selected===node.id}" @click="selected=selected===node.id?null:node.id">
                <rect :x="node.x" :y="node.y" :width="node.w" :height="node.h" rx="8" />
                <title>{{node.title}}</title>
                <text :x="node.x+10" :y="node.y+25" class="gn-title">{{node.shortTitle}}</text>
                <text :x="node.x+10" :y="node.y+45" class="gn-meta">Риски: {{node.riskCount}}</text>
              </g>
            </svg>
          </details>
          <h3>Что стоит проверить <button v-if="selected" class="text-button" @click="selected=null">Показать все разделы</button></h3>
          <p v-if="!visibleRisks.length" class="muted">{{selected ? 'В этом разделе замечаний нет.' : 'В этом документе модель не отметила рисков.'}}</p>
          <article v-for="(r,i) in visibleRisks" :key="i" class="risk">
            <div class="risk-heading"><span>{{labels[r.category] || 'Замечание к формулировке'}}</span><span class="badge" :class="r.severity">{{severity[r.severity]}}</span></div>
            <blockquote v-if="r.excerpt">{{r.excerpt.before}}<mark>{{r.quote}}</mark>{{r.excerpt.after}}</blockquote>
            <blockquote v-else>{{r.quote}}</blockquote>
            <p>{{r.reason}}</p>
            <p v-if="r.legal_source" class="muted">Норма для сверки: {{r.legal_source}}</p>
            <p v-if="r.context_status==='review_with_related_clause'" class="notice">Для этого условия найдена оговорка. Рассмотрите обе формулировки вместе.</p>
            <div v-if="r.suggestion" class="suggestion"><span>Что можно уточнить</span><p>{{r.suggestion}}</p></div>
            <small v-if="blockTitles[r.block_id]">Раздел: {{blockTitles[r.block_id]}}</small>
          </article>
          <template v-if="visibleOpenQuestions.length">
            <h3>Вопросы для уточнения</h3>
            <article v-for="(q,i) in visibleOpenQuestions" :key="'oq'+i" class="risk">
              <div class="risk-heading"><span>{{labels[q.category] || 'Условие договора'}}</span></div>
              <blockquote>{{q.quote}}</blockquote>
              <p><strong>Чего не хватает в тексте:</strong> {{q.missing_fact}}</p>
              <p><strong>Что уточнить:</strong> {{q.question_for_lawyer}}</p>
              <small v-if="blockTitles[q.block_id]">Раздел: {{blockTitles[q.block_id]}}</small>
            </article>
          </template>
          <h3 v-if="visibleRelations.length || result.relation_review?.status==='completed'">Связи между условиями</h3>
          <p v-if="result.relation_review?.status==='completed' && !visibleRelations.length" class="muted">Связи в проверенных условиях не найдены.</p>
          <article v-for="(edge,i) in visibleRelations" :key="'edge'+i" class="risk">
            <strong>{{relationLabel[edge.kind]}}</strong>
            <blockquote>{{edge.left_quote}}</blockquote><small v-if="blockTitles[edge.left_id]">{{blockTitles[edge.left_id]}}</small>
            <blockquote>{{edge.right_quote}}</blockquote><small v-if="blockTitles[edge.right_id]">{{blockTitles[edge.right_id]}}</small><p>{{edge.explanation}}</p>
          </article>
          <h3>Смысловые блоки документа</h3>
          <div class="block-tabs">
            <button :class="{active:!selected}" @click="selected=null">Все разделы</button>
            <button v-for="b in result.blocks" :key="b.id" :class="{active:selected===b.id}" @click="selected=selected===b.id?null:b.id">{{blockTitles[b.id]}}</button>
          </div>
          <details v-for="b in result.blocks.filter(b=>!selected || b.id===selected)" :key="b.id" class="block">
            <summary>{{blockTitles[b.id]}}</summary><p>{{b.summary}}</p>
            <pre><template v-for="(seg, idx) in blockSegments(b)" :key="idx"><mark v-if="seg.hit" :class="'mark-' + seg.level">{{seg.text}}</mark><span v-else>{{seg.text}}</span></template></pre>
          </details>
        </template>
      </section>
    </div><footer>LegalTech · ANTEI × ИТМО</footer>
  </main>
</template>

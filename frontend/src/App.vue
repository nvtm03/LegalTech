<script setup>
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { sameInput, decodeText, request } from './analysis-state.js'
const text = ref(''), docType = ref('consent'), inputOrigin = ref('text'), model = ref('gemini-3.1-flash-lite'), provider = ref('router'), variant = ref('methodology'), autoFallback = ref(true)
const historyItems = ref([])
const health = ref(null), error = ref(''), job = ref(null), busy = ref(false), selected = ref(null)
let timer, disposed = false
const labels = { purpose_and_scope:'Цели и объём данных', retention:'Срок хранения', third_parties:'Третьи лица', cross_border:'Трансграничная передача', withdrawal:'Отзыв согласия', unilateral_changes:'Изменение условий', liability:'Ответственность', other:'Другой риск' }
const severity = {low:'Низкий', medium:'Средний', high:'Высокий', critical:'Критический'}
const availableModels = computed(() => health.value?.models_by_provider?.[provider.value] || health.value?.models || [model.value])
watch(provider, () => {
  const list = availableModels.value
  if (list.length && !list.includes(model.value)) model.value = list[0]
})
const relationColor = {contradiction:'#b93822', exception:'#1f6e5c', dependency:'#9a6c16'}
const relationLabel = {exception:'Оговорка или исключение', contradiction:'Возможное противоречие', dependency:'Связанные условия'}
const graphLayout = computed(() => {
  const blocks = result.value?.blocks || []
  const rels = result.value?.relations || []
  const risks = result.value?.risks || []
  if (blocks.length < 2) return null
  const cols = Math.min(4, blocks.length)
  const nodeW = 166, nodeH = 62, gapX = 28, gapY = 42, padX = 16, padY = 20
  const nodes = blocks.map((b, i) => {
    const col = i % cols
    const row = Math.floor(i / cols)
    const x = padX + col * (nodeW + gapX)
    const y = padY + row * (nodeH + gapY)
    const riskCount = risks.filter(r => r.block_id === b.id).length
    return {
      ...b,
      x, y,
      cx: x + nodeW / 2,
      cy: y + nodeH / 2,
      w: nodeW,
      h: nodeH,
      riskCount,
      shortTitle: (b.title || b.semantic_title || b.id).slice(0, 22),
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
      label: `${relationLabel[r.kind] || r.kind}: ${r.left_id} ↔ ${r.right_id}`,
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
const draftInput = computed(()=>({text:text.value,doc_type:docType.value,model:model.value,provider:provider.value,variant:variant.value}))
const stale = computed(()=>Boolean(job.value?.result) && !sameInput(job.value.input,draftInput.value))
const result = computed(() => stale.value ? null : job.value?.result)
const visibleRisks = computed(() => (result.value?.risks || []).filter(r => !selected.value || r.block_id === selected.value))
const visibleOpenQuestions = computed(() => (result.value?.open_questions || []).filter(q => !selected.value || q.block_id === selected.value))
const visibleRelations = computed(() => (result.value?.relations || []).filter(e => !selected.value || e.left_id === selected.value || e.right_id === selected.value))
function blockSegments(b) {
  const txt = b?.text || ''
  const base = b?.start ?? 0
  const rank = { critical: 4, high: 3, medium: 2, low: 1, oq: 0 }
  const spans = []
  for (const r of result.value?.risks || []) {
    if (r.block_id === b.id && r.quote_start != null && r.quote_end != null) {
      spans.push([Math.max(0, r.quote_start - base), Math.min(txt.length, r.quote_end - base), r.severity || 'medium'])
    }
  }
  for (const q of result.value?.open_questions || []) {
    if (q.block_id === b.id && q.quote_start != null && q.quote_end != null) {
      spans.push([Math.max(0, q.quote_start - base), Math.min(txt.length, q.quote_end - base), 'oq'])
    }
  }
  if (!spans.length) return txt ? [{ text: txt, hit: false }] : []
  const pts = [...new Set([0, txt.length, ...spans.flatMap(([s, e]) => [s, e])])].sort((a, c) => a - c)
  const out = []
  for (let i = 0; i < pts.length - 1; i++) {
    const s = pts[i], e = pts[i + 1]
    if (e <= s) continue
    let best = null
    for (const [ss, ee, lvl] of spans) {
      if (ss <= s && ee >= e && (!best || (rank[lvl] ?? -1) > (rank[best] ?? -1))) best = lvl
    }
    if (best) out.push({ text: txt.slice(s, e), hit: true, level: best })
    else out.push({ text: txt.slice(s, e), hit: false })
  }
  return out
}
const configured = computed(() => health.value?.[provider.value + '_configured'])
const example = '1. Цель обработки\nОператор использует имя и электронную почту для регистрации и поддержки пользователя.\n\n2. Хранение и передача\nОператор вправе хранить персональные данные без ограничения срока и передавать их любым третьим лицам по своему усмотрению.\n\n3. Обращения\nВопросы о данных можно направить на privacy@example.org.'
onMounted(async () => {
  try {
    health.value = await request('/api/health')
    const saved = new URLSearchParams(window.location.search).get('analysis') || localStorage.getItem('legaltech-last-analysis')
    if (saved) {busy.value = true; await poll(saved,true)}
  } catch {error.value='Приложение не отвечает. Проверьте, запущен ли сервер.'}
})
onBeforeUnmount(() => { disposed = true; clearTimeout(timer) })
async function poll(id, restore=false) {
  try {
    const next = await request('/api/analyses/' + id)
    if (disposed) return
    job.value = next
    if (restore && next.input) {
      text.value=next.input.text;docType.value=next.input.doc_type;inputOrigin.value=next.input.input_origin||'text';model.value=next.input.model;provider.value=next.input.provider;variant.value=next.input.variant||'methodology';autoFallback.value=next.input.fallback ?? true
    }
    error.value=''
    if (['queued','running'].includes(next.status)) timer = setTimeout(() => poll(id), 2000)
    else { busy.value = false; if (next.status === 'failed') error.value = next.error }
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
  if (busy.value) return
  error.value=''; selected.value=null; busy.value=true; job.value=null
  try {
    const started = await request('/api/analyses', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:text.value,doc_type:docType.value,input_origin:inputOrigin.value,model:model.value,provider:provider.value,variant:variant.value,fallback:autoFallback.value})})
    if (!disposed) {job.value=started; localStorage.setItem('legaltech-last-analysis', started.id); history.replaceState(null,'','?analysis='+encodeURIComponent(started.id)); await poll(started.id)}
  } catch (e) {error.value=e.message; busy.value=false}
}
async function resume(action="resume") {
  if (!job.value?.id || busy.value) return
  if (action==='retry' && !window.confirm('Повторить неуспешный шаг новым запросом? Он расходует лимит модели. Успешные предыдущие шаги будут использованы повторно.')) return
  busy.value=true;error.value=''
  try {await request('/api/analyses/'+job.value.id+'/'+action,{method:'POST'});await poll(job.value.id)}
  catch(e){error.value=e.message;busy.value=false}
}
async function loadHistory() {
  try {historyItems.value=(await request('/api/analyses')).analyses}
  catch(e){error.value=e.message}
}
async function openHistory(id) {
  if (busy.value) return
  localStorage.setItem('legaltech-last-analysis',id)
  history.replaceState(null,'','?analysis='+encodeURIComponent(id))
  await poll(id,true)
}
async function loadFile(event) {
  const file=event.target.files?.[0]
  if (!file) return
  const ext=(file.name.split('.').pop() || '').toLowerCase()
  if (ext==='txt' || file.type==='text/plain') {
    if (file.size>500000) {error.value='Выберите текстовый файл до 500 КБ.'; return}
    let value
    try {value=decodeText(await file.arrayBuffer())} catch {error.value='Файл не в UTF-8. Сохраните его в UTF-8 и загрузите снова.';return}
    if (value.length>120000) {error.value='Текст должен быть короче 120 000 символов.'; return}
    text.value=value; inputOrigin.value='text'; error.value=''
    return
  }
  if (!['pdf','docx'].includes(ext)) {error.value='Поддерживаются только файлы .txt, .pdf и .docx.'; return}
  if (file.size>5000000) {error.value='Выберите файл .pdf или .docx до 5 МБ.'; return}
  try {
    const content_base64=arrayBufferToBase64(await file.arrayBuffer())
    const extracted=await request('/api/extract-file',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({filename:file.name,content_base64})})
    text.value=extracted.text; inputOrigin.value=extracted.origin || 'text'; error.value=''
  } catch (e) {error.value=e.message || 'Не удалось извлечь текст из файла.'}
}
function download() {
  const blob=new Blob([JSON.stringify(result.value,null,2)],{type:'application/json'})
  const url=URL.createObjectURL(blob), a=document.createElement('a'); a.href=url; a.download='legaltech-analysis.json'; a.click(); URL.revokeObjectURL(url)
}
async function removeAnalysis() {
  if (!job.value?.id || busy.value || !window.confirm('Удалить локальный анализ и его исходный текст? Это не удаляет журналы провайдера моделей.')) return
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
    <header><a class="brand" href="/">LegalTech<span> / исследовательская мастерская</span></a><div style="display:flex;gap:12px;align-items:center"><a class="text-button" href="/report-draft" target="_blank" rel="noopener">Отчёт Этапа 3 ↗</a><span class="status">{{health ? 'Локальная версия' : 'Подключение…'}}</span></div></header>
    <section class="intro"><p class="eyebrow">МОДУЛЬНЫЙ АНАЛИЗ ДОКУМЕНТОВ</p><h1>От текста договора<br>к понятным рискам.</h1><p>Разберите документ на блоки и проверьте формулировки. Каждый найденный риск привязан к исходной цитате.</p></section>
    <div class="workspace">
      <section class="input-panel">
        <div class="section-heading"><h2>01 / Документ</h2><button class="text-button" :disabled="busy" @click="text=example;inputOrigin='text'">Вставить пример</button></div>
        <label>Тип документа<select v-model="docType" :disabled="busy"><option value="consent">Согласие на обработку ПДн</option><option value="terms">Пользовательское соглашение</option><option value="privacy">Политика конфиденциальности</option><option value="unknown">Другой документ</option></select></label>
        <label class="text-label" for="document">Текст документа <span>{{text.length.toLocaleString('ru-RU')}} / 120 000</span></label>
        <textarea id="document" v-model="text" :disabled="busy" maxlength="120000" placeholder="Вставьте текст или загрузите файл .txt, .pdf, .docx…" @input="inputOrigin='text'"></textarea>
        <label class="file-input">Загрузить .txt / .pdf / .docx<input type="file" accept=".txt,.pdf,.docx,text/plain,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" :disabled="busy" @change="loadFile"></label>
        <div class="settings"><label>Подключение<select v-model="provider" :disabled="busy"><option value="router">Router ANTEI</option><option value="google">Google напрямую</option></select></label><label>Модель<select v-model="model" :disabled="busy"><option v-for="m in availableModels" :key="m">{{m}}</option></select></label></div>
        <div class="settings"><label>Методика<select v-model="variant" :disabled="busy"><option value="methodology">Методика v6 (источники + Judge→Fixer)</option><option value="checklist">Чеклист v1 (базовый)</option></select></label><label>Резервирование API<select v-model="autoFallback" :disabled="busy"><option :value="true">Повторы и резервная модель</option><option :value="false">Строго одна модель</option></select></label></div>
        <p class="privacy">При запуске текст передаётся выбранному сервису моделей. Используйте публичные или синтетические документы. Результат сохраняется локально.</p>
        <p v-if="health && !configured" class="error" role="alert">Ключ выбранного подключения ещё не настроен.</p>
        <button class="primary" :disabled="busy || text.trim().length<20 || !configured" @click="analyze">{{busy ? 'Анализируем документ…' : 'Проанализировать документ'}}<span aria-hidden="true">↗</span></button>
        <p v-if="busy" class="muted" role="status">{{({segmentation:'Выделяем смысловые блоки.',risk_analysis:'Проверяем формулировки.',relations:'Проверяем связи разделов.'})[job?.progress?.stage] || 'Задача в работе.'}} {{job?.progress?.total ? `${job.progress.done} из ${job.progress.total}.` : ''}} Очередь моделей может занять несколько минут.</p>
        <p v-if="error" class="error" role="alert">{{error}}</p>
        <button v-if="['failed','partial'].includes(job?.status) && !busy" class="text-button" @click="resume(job.retry_action)">{{job.retry_action==='retry' ? 'Повторить неуспешный шаг (новый запрос)' : 'Возобновить ожидание прежней задачи'}}</button>
        <details v-if="!busy" @toggle="loadHistory"><summary>История этой сессии (до 7 дней)</summary><p v-for="item in historyItems" :key="item.id"><button class="text-button" @click="openHistory(item.id)">{{new Date(item.created_at).toLocaleString('ru-RU')}} · {{item.status}}</button></p><p class="muted">Неактивные анализы удаляются при первом обращении после 7 дней. История доступна только в этой сессии браузера.</p></details>
        <p v-if="job && !busy"><button class="text-button" @click="removeAnalysis">Удалить локальный анализ</button></p>
      </section>
      <section class="output-panel" aria-live="polite">
        <div class="section-heading"><h2>02 / Результат</h2><button v-if="result" class="text-button" @click="download">Скачать JSON ↓</button></div>
        <p v-if="stale" class="notice">Текст или настройки изменены. Предыдущий результат скрыт — запустите анализ новой версии.</p>
        <div v-if="!result" class="empty"><span class="empty-mark" aria-hidden="true">§</span><h3>{{busy ? 'Проверяем формулировки' : 'Здесь появится разбор'}}</h3><p>{{busy ? 'Сопоставляем риски с точными цитатами исходного текста.' : 'Добавьте документ слева или начните с короткого примера.'}}</p><div class="steps"><span>Блоки документа</span><span>Возможные риски</span><span>Что проверить</span></div></div>
        <template v-else>
          <div class="metrics"><div><strong>{{result.blocks.length}}</strong><span>блоков</span></div><div><strong>{{result.risks.length}}</strong><span>возможных рисков</span></div><div><strong>{{result.open_questions?.length || 0}}</strong><span>открытых вопросов</span></div><div><strong>{{result.calls.reduce((s,c)=>s+c.latency_s,0).toFixed(1)}} с</strong><span>вызовы моделей</span></div></div>
          <p class="notice">Предварительный автоматический разбор формулировок. Отсутствие найденных рисков не подтверждает безопасность документа.<template v-if="result.verification_summary?.llm_judge_calls || result.verification_summary?.repair_attempts"> Проверки §07: LLM Judge: {{result.verification_summary.llm_judge_calls || 0}}, починок Fixer: {{result.verification_summary.repair_attempts || 0}}.</template></p>
          <p v-if="result.partial" class="notice">Анализ блоков сохранён, но проверка связей не завершена: {{result.relation_review?.error}}. Связи требуют отдельной проверки.</p>
          <p v-if="result.relation_review?.status==='no_candidates'" class="notice">Модель не выбрала пары для проверки связей. Отсутствие противоречий не установлено.</p>
          <section v-if="graphLayout" class="graph-card" aria-label="Схема блоков и межблоковых связей">
            <div class="graph-header">
              <h3>Граф логики и межблоковых связей</h3>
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
                <text :x="node.x+10" :y="node.y+18" class="gn-id">{{node.id}}<template v-if="node.block_type"> · {{node.block_type.slice(0, 14)}}</template></text>
                <text :x="node.x+10" :y="node.y+36" class="gn-title">{{node.shortTitle}}</text>
                <text :x="node.x+10" :y="node.y+52" class="gn-meta">рисков: {{node.riskCount}}</text>
              </g>
            </svg>
          </section>
          <h3>Блоки документа</h3><div class="block-tabs"><button :class="{active:!selected}" @click="selected=null">Все риски</button><button v-for="b in result.blocks" :key="b.id" :class="{active:selected===b.id}" @click="selected=selected===b.id?null:b.id">{{b.id}} · {{b.title}}<span v-if="b.block_type" class="type-pill">{{b.block_type}}</span></button></div>
          <details v-for="b in result.blocks.filter(b=>!selected || b.id===selected)" :key="b.id" class="block"><summary>{{b.id}} · {{b.title}}<span v-if="b.block_type" class="type-pill">{{b.block_type}}</span></summary><p>{{b.summary}}</p><pre><template v-for="(seg, idx) in blockSegments(b)" :key="idx"><mark v-if="seg.hit" :class="'mark-' + seg.level">{{seg.text}}</mark><span v-else>{{seg.text}}</span></template></pre></details>
          <h3>Что стоит проверить<button v-if="selected" class="text-button" style="margin-left:10px" @click="selected=null">Показать все ({{selected}})</button></h3><p v-if="!visibleRisks.length" class="muted">В выбранных блоках модель не отметила рисков.</p>
          <article v-for="(r,i) in visibleRisks" :key="i" class="risk"><div class="risk-heading"><span>{{labels[r.category]}}<template v-if="r.criterion_id"> · {{r.criterion_id}}</template></span><span class="badge" :class="r.severity">{{severity[r.severity]}}</span></div><blockquote v-if="r.context">{{r.context.slice(0,r.quote_start-r.context_start)}}<mark>{{r.quote}}</mark>{{r.context.slice(r.quote_end-r.context_start)}}</blockquote><blockquote v-else>{{r.quote}}</blockquote><p>{{r.reason}}</p><p v-if="r.legal_source" class="muted">Источник критерия: {{r.legal_source}}</p><p v-if="r.context_status==='review_with_related_clause'" class="notice">К процитированному условию найдена оговорка. Рассмотрите замечание вместе со связанной формулировкой ниже.</p><div class="suggestion"><span>Рекомендация для проверки</span><p>{{r.suggestion}}</p></div><small>Источник: {{r.block_id}}<template v-if="r.related_block_ids.length"> · Связи: {{r.related_block_ids.join(', ')}}</template><template v-if="r.related_relation_ids?.length"> · Подтверждённые связи: {{r.related_relation_ids.join(', ')}}</template></small></article>
          <template v-if="visibleOpenQuestions.length">
            <h3>Недостаточно контекста (требует внешнего документа)</h3>
            <article v-for="(q,i) in visibleOpenQuestions" :key="'oq'+i" class="risk">
              <div class="risk-heading"><span>{{labels[q.category] || q.category}} · {{q.criterion_id}}</span><span class="badge">Нужен контекст</span></div>
              <blockquote>{{q.quote}}</blockquote>
              <p><strong>Чего не хватает в тексте:</strong> {{q.missing_fact}}</p>
              <p><strong>Что уточнить:</strong> {{q.question_for_lawyer}}</p>
              <small>Блок: {{q.block_id}}</small>
            </article>
          </template>
          <h3 v-if="result.relation_review?.status==='completed'">Связи и оговорки между разделами</h3>
          <p v-if="result.relation_review?.status==='completed'" class="muted">Это сопоставление условий для проверки человеком. Оговорка может уточнять общий пункт и сама по себе не является риском. Для длинного документа выполняется гибридный отбор (LLM + детерминированные перекрёстные ссылки и конфликты типов блоков).<template v-if="result.relation_review.review_groups_completed!=null"> Завершено групп проверки: {{result.relation_review.review_groups_completed}}. Блоков в индексе: {{result.relation_review.index_blocks}} из {{result.relation_review.total_blocks}}.</template></p>
          <p v-if="result.relation_review?.status==='completed' && !visibleRelations.length" class="muted">{{selected ? 'Для выбранного блока подтверждённых связей нет.' : 'Модель не указала подтверждённых связей в проверенных парах. Это не доказывает отсутствие противоречий.'}}</p>
          <article v-for="(edge,i) in visibleRelations" :key="'edge'+i" class="risk">
            <strong>{{edge.id ? edge.id+' · ' : ''}}{{relationLabel[edge.kind]}}</strong>
            <blockquote>{{edge.left_quote}}</blockquote><small>{{edge.left_id}}</small>
            <blockquote>{{edge.right_quote}}</blockquote><small>{{edge.right_id}}</small><p>{{edge.explanation}}</p>
          </article>
          <details class="limitations"><summary>Как читать результат и ограничения</summary><ul><li v-for="item in result.limitations" :key="item">{{item}}</li></ul><p>Промпт: {{result.prompt_version}} · {{result.calls.map(c=>c.served_by).join(', ')}}</p></details>
        </template>
      </section>
    </div><footer>LegalTech · ANTEI × ИТМО <span>Этап 3 · Методика v6 (блоки, риски, граф связей)</span></footer>
  </main>
</template>

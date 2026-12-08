<script setup>
import { computed, nextTick, ref } from 'vue'
import examples from './data.json'
import { relatedExceptions, sourceSegments } from './evidence.js'

const categories = {
  retention: 'Срок хранения',
  third_parties: 'Передача третьим лицам',
  purpose_and_scope: 'Цель и объём обработки',
  withdrawal: 'Отзыв согласия',
  unilateral_changes: 'Изменение условий',
  liability: 'Ответственность',
  cross_border: 'Трансграничная передача',
  other: 'Другая формулировка',
}
const relationKinds = {
  exception: 'Правило и исключение',
  contradiction: 'Возможное противоречие',
  dependency: 'Связанные условия',
}
const relationColors = {
  contradiction: '#b93822',
  exception: '#1f6e5c',
  dependency: '#9a6c16',
}
const dateFormat = new Intl.DateTimeFormat('ru-RU', { timeZone: 'Europe/Moscow' })

const active = ref('consent')
const selectedBlock = ref(null)
const selectedEvidence = ref(null)
const sourcePanel = ref(null)
const evidenceTrigger = ref(null)
const sample = computed(() => examples.find(example => example.id === active.value))
const result = computed(() => sample.value.result)
const segments = computed(() => sourceSegments(sample.value.text, selectedEvidence.value?.quotes ?? []))
const findings = computed(() => result.value.risks
  .filter(risk => !selectedBlock.value || risk.block_id === selectedBlock.value)
  .map(risk => ({
    risk,
    exceptions: relatedExceptions(risk, result.value.relations),
  })))
const inlineExceptions = computed(() => new Set(findings.value.flatMap(finding => finding.exceptions)))
const visibleOpenQuestions = computed(() => (result.value.open_questions || []).filter(q => !selectedBlock.value || q.block_id === selectedBlock.value))
const otherRelations = computed(() => (result.value.relations || []).filter(relation =>
  !inlineExceptions.value.has(relation)
  && (!selectedBlock.value || relation.left_id === selectedBlock.value || relation.right_id === selectedBlock.value)
))
const graphLayout = computed(() => {
  const blocks = result.value?.blocks || []
  const rels = result.value?.relations || []
  const risks = result.value?.risks || []
  if (blocks.length < 2) return null
  const cols = Math.min(3, blocks.length)
  const nodeW = 180, nodeH = 62, gapX = 26, gapY = 40, padX = 14, padY = 18
  const nodes = blocks.map((b, i) => {
    const col = i % cols
    const row = Math.floor(i / cols)
    const x = padX + col * (nodeW + gapX)
    const y = padY + row * (nodeH + gapY)
    return {
      ...b,
      x, y,
      cx: x + nodeW / 2,
      cy: y + nodeH / 2,
      w: nodeW,
      h: nodeH,
      riskCount: risks.filter(r => r.block_id === b.id).length,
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
    const arcLift = a.id === b.id ? -36 : sameRow ? -26 - (idx % 3) * 10 : 0
    const ctrlX = a.id === b.id ? a.cx + 32 : mx + (sameRow ? 0 : (idx % 2 === 0 ? -22 : 22))
    const ctrlY = my + arcLift
    const d = a.id === b.id
      ? `M ${a.cx - 16} ${a.y} Q ${a.cx} ${a.y - 34} ${a.cx + 16} ${a.y}`
      : `M ${a.cx} ${a.cy} Q ${ctrlX} ${ctrlY} ${b.cx} ${b.cy}`
    return {
      id: r.id || `rel-${idx}`,
      kind: r.kind,
      color: relationColors[r.kind] || '#526358',
      label: `${relationKinds[r.kind] || r.kind}: ${r.left_id} ↔ ${r.right_id}`,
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

function selectExample(id) {
  selectedEvidence.value = null
  selectedBlock.value = null
  evidenceTrigger.value = null
  active.value = id
}

async function showInSource(event, title, quotes) {
  evidenceTrigger.value = event.currentTarget
  selectedEvidence.value = { title, quotes }
  await nextTick()
  sourcePanel.value?.focus()
}

function showFinding(event, risk) {
  showInSource(event, categories[risk.category] ?? categories.other, [{
    start: risk.quote_start,
    end: risk.quote_end,
    quote: risk.quote ?? risk.quote_original,
    label: 'Цитата замечания',
  }])
}

function showRelation(event, relation) {
  const isException = relation.kind === 'exception'
  showInSource(event, relationKinds[relation.kind], [
    { start: relation.left_start, end: relation.left_end, quote: relation.left_quote, label: isException ? 'Общее правило' : 'Первое условие' },
    { start: relation.right_start, end: relation.right_end, quote: relation.right_quote, label: isException ? 'Исключение' : 'Второе условие' },
  ])
}

function showOpenQuestion(event, q) {
  showInSource(event, categories[q.category] ?? categories.other, [{
    start: q.quote_start,
    end: q.quote_end,
    quote: q.quote ?? q.quote_original,
    label: 'Фрагмент вопроса',
  }])
}

function download() {
  const blob = new Blob([JSON.stringify(sample.value, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `legaltech-${sample.value.id}.json`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 0)
}
</script>

<template>
  <main>
    <header class="site-header">
      <span class="brand">LegalTech</span>
      <span class="project">Учебный проект ИТМО × ANTEI</span>
    </header>

    <section class="intro" aria-labelledby="page-title">
      <h1 id="page-title">Анализ условий документов</h1>
      <p>Изучите, как методика v6 (Judge→Fixer) декомпозирует документ на типизированные блоки, находит риски, открытые вопросы и межблоковые противоречия.</p>
      <p class="demo-note">Здесь доступны сохранённые разборы трёх реальных/контрольных документов. Новые файлы (.txt, .pdf, .docx) можно проанализировать в локальном приложении.</p>
    </section>

    <fieldset class="examples">
      <legend>Пример для разбора</legend>
      <div class="example-options">
        <label v-for="example in examples" :key="example.id" class="example-option">
          <input type="radio" name="example" :value="example.id" :checked="active === example.id" @change="selectExample(example.id)">
          <span>{{ example.title }}</span>
        </label>
      </div>
    </fieldset>

    <div class="workspace">
      <section class="analysis" aria-labelledby="analysis-title" :key="active">
        <h2 id="analysis-title">Разбор примера</h2>
        <p class="model-note">{{ result.calls[0]?.served_by ?? result.calls[0]?.model }} · {{ result.prompt_version || 'risk-methodology-v6' }} · прогон от {{ dateFormat.format(new Date(sample.created_at)) }}</p>
        <p v-if="sample.author_review_note" class="author-note" role="note">{{ sample.author_review_note }}</p>

        <section v-if="graphLayout" class="graph-card" aria-label="Схема блоков и связей">
          <div class="graph-header">
            <h3>Граф логики и связей</h3>
            <div class="graph-legend">
              <span><i style="background:#b93822"></i>противоречие</span>
              <span><i style="background:#1f6e5c"></i>исключение</span>
              <span><i style="background:#9a6c16"></i>зависимость</span>
            </div>
          </div>
          <svg class="relation-svg" :viewBox="`0 0 ${graphLayout.width} ${graphLayout.height}`" role="img">
            <path v-for="edge in graphLayout.edges" :key="edge.id" :d="edge.d" :stroke="edge.color" stroke-width="2" fill="none" stroke-opacity="0.82"><title>{{edge.label}}</title></path>
            <g v-for="node in graphLayout.nodes" :key="node.id" class="graph-node" :class="{active: selectedBlock===node.id}" @click="selectedBlock=selectedBlock===node.id?null:node.id">
              <rect :x="node.x" :y="node.y" :width="node.w" :height="node.h" rx="8" />
              <text :x="node.x+10" :y="node.y+18" class="gn-id">{{node.id}}<template v-if="node.block_type"> · {{node.block_type.slice(0, 14)}}</template></text>
              <text :x="node.x+10" :y="node.y+36" class="gn-title">{{node.shortTitle}}</text>
              <text :x="node.x+10" :y="node.y+52" class="gn-meta">рисков: {{node.riskCount}}</text>
            </g>
          </svg>
        </section>

        <h3>Замечания модели <span class="count">{{ findings.length }}</span><button v-if="selectedBlock" type="button" class="filter-reset" @click="selectedBlock=null">Сбросить фильтр ({{selectedBlock}})</button></h3>
        <p v-if="!findings.length" class="muted">В выбранном срезе модель не отметила спорных формулировок.</p>
        <article v-for="({ risk, exceptions }, index) in findings" :key="index" class="finding">
          <h4>{{ categories[risk.category] ?? categories.other }}<template v-if="risk.criterion_id"> · {{ risk.criterion_id }}</template></h4>
          <blockquote>{{ risk.quote ?? risk.quote_original }}</blockquote>
          <p>{{ risk.reason }}</p>
          <p v-if="risk.legal_source" class="muted">Источник критерия: {{ risk.legal_source }}</p>

          <div v-for="relation in exceptions" :key="relation.right_start" class="exception">
            <h5>Оговорка в документе</h5>
            <blockquote>{{ relation.right_quote }}</blockquote>
            <p>{{ relation.explanation }}</p>
            <button type="button" @click="showRelation($event, relation)">Подсветить правило и оговорку</button>
          </div>

          <p v-if="!exceptions.length && risk.context_status === 'review_with_related_clause'" class="muted">Модель отметила, что для оценки нужен контекст связанных условий.</p>
          <details class="suggestion">
            <summary>Предложение модели</summary>
            <p>{{ risk.suggestion }}</p>
          </details>
          <button v-if="!exceptions.length" type="button" @click="showFinding($event, risk)">Подсветить цитату в документе</button>
        </article>

        <section v-if="visibleOpenQuestions.length" aria-labelledby="oq-title">
          <h3 id="oq-title">Недостаточно контекста (требует внешнего документа) <span class="count">{{ visibleOpenQuestions.length }}</span></h3>
          <article v-for="(q, index) in visibleOpenQuestions" :key="'oq'+index" class="finding">
            <h4>{{ categories[q.category] ?? categories.other }} · {{ q.criterion_id }}</h4>
            <blockquote>{{ q.quote }}</blockquote>
            <p><strong>Не хватает факта:</strong> {{ q.missing_fact }}</p>
            <p><strong>Что уточнить:</strong> {{ q.question_for_lawyer }}</p>
            <button type="button" @click="showOpenQuestion($event, q)">Подсветить цитату в документе</button>
          </article>
        </section>

        <section v-if="otherRelations.length" aria-labelledby="relations-title">
          <h3 id="relations-title">Связи между условиями <span class="count">{{ otherRelations.length }}</span></h3>
          <article v-for="(relation, index) in otherRelations" :key="index" class="finding">
            <h4>{{ relationKinds[relation.kind] }}</h4>
            <blockquote>{{ relation.left_quote }}</blockquote>
            <blockquote>{{ relation.right_quote }}</blockquote>
            <p>{{ relation.explanation }}</p>
            <button type="button" @click="showRelation($event, relation)">Подсветить обе цитаты</button>
          </article>
        </section>

        <h3>Смысловые блоки <span class="count">{{ result.blocks.length }}</span></h3>
        <details v-for="block in result.blocks" :key="block.id" class="block">
          <summary>{{ block.id }} · {{ block.title }}<span v-if="block.block_type" class="type-pill">{{ block.block_type }}</span></summary>
          <p>{{ block.summary }}</p>
          <pre>{{ block.text }}</pre>
        </details>
      </section>

      <section ref="sourcePanel" class="source" tabindex="-1" aria-labelledby="source-title">
        <h2 id="source-title">Исходный документ</h2>
        <p class="model-note">{{ sample.title }} · {{ sample.source_label || 'реальный документ / пример' }}</p>
        <div v-if="selectedEvidence" class="evidence-key" role="status">
          <strong>{{ selectedEvidence.title }}</strong>
          <span v-for="(quote, index) in selectedEvidence.quotes" :key="index" :class="'quote-' + index">{{ quote.label }}</span>
        </div>
        <pre class="document"><template v-for="(segment, index) in segments" :key="index"><mark v-if="segment.highlight !== undefined" :class="'quote-' + segment.highlight">{{ segment.text }}</mark><span v-else>{{ segment.text }}</span></template></pre>
        <div class="source-actions">
          <button type="button" @click="download">Скачать пример и разбор (JSON)</button>
          <button v-if="selectedEvidence" type="button" @click="evidenceTrigger?.focus()">Вернуться к разбору</button>
        </div>
      </section>
    </div>

    <section class="method" aria-labelledby="method-title">
      <h2 id="method-title">Метод и проверка (Этап 3 · v6)</h2>
      <p>4-этапный конвейер: очистка HTML/PDF → декомпозиция на типизированные блоки (<code>block_type</code>) → методика <code>risk-methodology-v6</code> (риски + <code>open_questions</code> + <code>legal_source</code>) → верификация Tools → LLM Judge (<code>FIXABLE | NONSENSE</code>) → Fixer и гибридный поиск межблоковых связей.</p>
      <p>Разбор сохранён из живого прогона Stage 3 revision; все цитаты и спаны сверены с исходным текстом программно, итоговое решение по формулировкам остаётся за человеком.</p>
      <div class="method-links">
        <a href="https://github.com/nvtm03/LegalTech">Репозиторий проекта и запуск локального интерфейса</a>
      </div>
    </section>
  </main>
</template>

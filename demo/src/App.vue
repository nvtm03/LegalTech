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
const dateFormat = new Intl.DateTimeFormat('ru-RU', { timeZone: 'Europe/Moscow' })

const active = ref('consent')
const selectedEvidence = ref(null)
const sourcePanel = ref(null)
const evidenceTrigger = ref(null)
const sample = computed(() => examples.find(example => example.id === active.value))
const result = computed(() => sample.value.result)
const segments = computed(() => sourceSegments(sample.value.text, selectedEvidence.value?.quotes ?? []))
const findings = computed(() => result.value.risks.map(risk => ({
  risk,
  exceptions: relatedExceptions(risk, result.value.relations),
})))
const inlineExceptions = computed(() => new Set(findings.value.flatMap(finding => finding.exceptions)))
const otherRelations = computed(() => result.value.relations.filter(relation => !inlineExceptions.value.has(relation)))

function selectExample(id) {
  selectedEvidence.value = null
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
    quote: risk.quote_original ?? risk.quote,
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
      <p>Изучите, как модель выделяет смысловые блоки, находит спорные формулировки и учитывает оговорки.</p>
      <p class="demo-note">Здесь доступны сохранённые разборы трёх авторских примеров. Новый документ можно проанализировать в локальном приложении.</p>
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
        <p class="model-note">{{ result.calls[0].served_by ?? result.calls[0].model }} · сохранённый прогон от {{ dateFormat.format(new Date(sample.created_at)) }}</p>

        <h3>Замечания модели <span class="count">{{ findings.length }}</span></h3>
        <p v-if="!findings.length" class="muted">В сохранённом разборе модель не отметила спорных формулировок.</p>
        <article v-for="({ risk, exceptions }, index) in findings" :key="index" class="finding">
          <h4>{{ categories[risk.category] ?? categories.other }}</h4>
          <blockquote>{{ risk.quote_original ?? risk.quote }}</blockquote>
          <p>{{ risk.reason }}</p>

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

        <section v-if="otherRelations.length" aria-labelledby="relations-title">
          <h3 id="relations-title">Связи между условиями</h3>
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
          <summary>{{ block.title }}</summary>
          <p>{{ block.summary }}</p>
          <pre>{{ block.text }}</pre>
        </details>
      </section>

      <section ref="sourcePanel" class="source" tabindex="-1" aria-labelledby="source-title">
        <h2 id="source-title">Исходный документ</h2>
        <p class="model-note">{{ sample.title }} · авторский пример</p>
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
      <h2 id="method-title">Метод и проверка</h2>
      <p>Модель группирует фрагменты документа, проверяет формулировки и ищет связи между условиями. Код проверяет покрытие исходного текста и сверяет цитаты с оригиналом. Замечания и предложенные редакции требуют проверки юристом.</p>
      <p>В отдельном прогоне Gemini 3.5 Flash-Lite нашла заданный риск в нужном фрагменте во всех трёх примерах с внесёнными изменениями и не отметила эту категорию в трёх контрольных примерах. Выборка состоит из фрагментов документов двух компаний, разметка авторская.</p>
      <div class="method-links">
        <a href="https://github.com/nvtm03/LegalTech/blob/a7e1aedee91f245b5cb8e3b8fab109f466f764d7/results/e2e-reaggregated-v2.json">Данные эксперимента</a>
        <a href="https://github.com/nvtm03/LegalTech#быстрый-запуск">Код и запуск анализа новых документов</a>
      </div>
    </section>
  </main>
</template>

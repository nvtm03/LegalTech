export const MAX_DOCUMENT_CHARS = 250000

export const DOC_TYPE_LABELS = {
  unsupported: "Вне области проверки",
  unknown: 'Автоопределение',
  consent: 'Согласие ПДн',
  privacy: 'Политика ПДн',
  terms: 'Оферта / ПС',
  service_contract: 'Договор услуг',
}

export const DOC_TYPE_SOURCE_LABELS = {
  title: "По заголовку",
  user_selected: 'выбран вручную',
  auto_heuristic: 'автоопределение (правила)',
  auto_llm: 'автоопределение (LLM)',
  auto_fallback: 'автоопределение',
  unspecified: 'не указан',
}

export function sameDocument(snapshot, text, origin) {
  return Boolean(snapshot)
    && snapshot.text === text
    && (snapshot.input_origin || 'text') === origin
}

export function decodeText(bytes) {
  return new TextDecoder('utf-8',{fatal:true}).decode(bytes)
}

export function evidenceContext(context, contextStart, quoteStart, quoteEnd) {
  const chars = Array.from(context)
  return {
    before: chars.slice(0, quoteStart - contextStart).join(''),
    after: chars.slice(quoteEnd - contextStart).join(''),
  }
}

export function computeLineDiff(oldText, newText) {
  const oldLines = String(oldText || '').split('\n')
  const newLines = String(newText || '').split('\n')
  const maxLen = Math.max(oldLines.length, newLines.length)
  const diff = []
  for (let i = 0; i < maxLen; i += 1) {
    const a = oldLines[i]
    const b = newLines[i]
    if (a === b) {
      diff.push({ type: 'same', text: a ?? '' })
    } else {
      if (a !== undefined) diff.push({ type: 'removed', text: a })
      if (b !== undefined) diff.push({ type: 'added', text: b })
    }
  }
  return diff
}

export async function request(url, options, onExpired) {
  const response = await fetch(url, options)
  if (response.status === 204 && response.ok) return null
  if (response.status === 401) {
    onExpired?.()
    throw Object.assign(new Error('Срок входа истёк.'), { status: 401 })
  }
  const data = await response.json()
  if (!response.ok) {const e=new Error(typeof data.detail === 'string' ? data.detail : 'Проверьте текст и настройки запроса.'); e.status=response.status; throw e}
  return data
}

export function hasPlaceholder(text) {
  return /\[[^\]]*\]/u.test(text)
}

export function hasDraft(block, text) {
  return Boolean(block) && block.text !== text
}


const REVIEW_STAGE_LABELS = {
  relations: 'Проверка связей',
  semantic_judge: 'Смысловая проверка противоречий',
  context_review: 'Проверка оговорок',
  exception_review: 'Проверка исключения',
  topic_conflicts: 'Дополнительная проверка противоречий',
  topic_scope: 'Проверка области действия',
}

export function reviewFailureLabel(failure = {}) {
  const stage = REVIEW_STAGE_LABELS[failure.stage] || 'Дополнительная проверка'
  let explanation
  if (failure.kind === 'provider_http_error') {
    const status = failure.http_status
    if (status === 429) {
      explanation = 'ограничение API (HTTP 429); остаток квоты неизвестен.'
      const wait = failure.retry_after_seconds
      if (Number.isInteger(wait) && wait >= 0 && wait <= 604800) {
        explanation += ' При ответе сервис указал ожидание ' + wait + ' с.'
      }
    }
    else if (Number.isInteger(status) && status >= 100 && status <= 599) explanation = 'ответ API с ошибкой (HTTP ' + status + ').'
    else explanation = 'ошибка ответа API.'
  } else {
    explanation = {
      router_job_pending: 'Router не завершил задачу за время ожидания. Продолжение использует сохранённый вызов, если он ещё доступен.',
      router_job_failed: 'Router сообщил, что задача не выполнена.',
      router_job_id_missing: 'Router не вернул идентификатор задачи.',
      router_submission_unknown: 'Router не подтвердил отправку. Задача могла быть принята; новый запрос может дублировать её.',
      router_job_not_found: 'Router больше не находит сохранённую задачу; её выполнение и расход квоты неизвестны.',
      router_status_unknown: 'Router не подтвердил статус сохранённой задачи. Новый запрос автоматически не отправлен.',
      provider_timeout: 'истекло время ожидания ответа API.',
      provider_connection: 'сервис не ответил по сети.',
      provider_invalid_response: 'сервис вернул некорректный ответ.',
      provider_not_configured: 'подключение к модели не настроено.',
      invalid_model_json: 'модель вернула ответ не в формате JSON.',
      model_output_incomplete: 'модель вернула незавершённый ответ.',
      request_too_large: 'запрос превышает допустимый объём.',
      invalid_review_response: 'ответ модели не прошёл проверку формата.',
      incomplete_review: 'получены не все решения.',
      insufficient_evidence: 'недостаточно независимых доказательств решения.',
      provider_temporary: 'временный сбой сервиса.',
      quota_paused: 'новый вызов не отправлен после ограничения API; проверка не завершена.',
    }[failure.kind] || 'причина сбоя не уточнена.'
  }
  return stage + ': ' + explanation
}

export function recoveryRequest(confirmNewRequest = false) {
  return confirmNewRequest ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({confirm_new_request: true})} : {method: "POST"}
}

export const PROGRESS_STAGE_LABELS = {
  classification: 'Определяем тип документа.',
  segmentation: 'Выделяем смысловые блоки.',
  risk_analysis: 'Проверяем формулировки.',
  relations: 'Проверяем связи между разделами.',
  topic_conflicts: 'Ищем дополнительные противоречия.',
  topic_scope: 'Уточняем область действия условий.',
  semantic_judge: 'Перепроверяем смысл противоречий.',
  context_review: 'Проверяем оговорки и исключения.',
  exception_review: 'Уточняем действие исключения.',
}

export function statusErrorMessage(job) {
  if (!job || !['failed', 'partial'].includes(job.status)) return ''
  if (job.status === 'failed' && !job.result && typeof job.error === 'string' && job.error.trim()) {
    return job.error.trim()
  }
  return 'Анализ завершён не полностью. Успешные ответы сохранены. Продолжите проверку позже.'
}

const DEFAULT_ANALYSIS_MODEL = 'gemini-3.1-flash-lite'
export function modelSettings(health, preferredProvider = '', preferredModel = '') {
  const providers = ['router', 'google'].filter(p => health?.[p + '_configured'] === true)
  const provider = providers.includes(preferredProvider) ? preferredProvider : providers[0] || null
  const allowed = health?.models_by_provider?.[provider]
  const models = Array.isArray(allowed) && allowed.length ? allowed : provider ? [DEFAULT_ANALYSIS_MODEL] : []
  const model = models.includes(preferredModel) ? preferredModel
    : models.includes(DEFAULT_ANALYSIS_MODEL) ? DEFAULT_ANALYSIS_MODEL : models[0] || null
  return {providers, provider, models, model}
}

export const CATEGORY_LABELS = {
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

export const CRITERION_LABELS = {
  service_refusal_blocked_782: 'Отказ от договора',
}

export function riskCategoryLabel(item, fallback = 'Замечание к формулировке') {
  const cid = typeof item?.criterion_id === 'string' ? item.criterion_id.trim() : ''
  if (cid && CRITERION_LABELS[cid]) return CRITERION_LABELS[cid]
  return CATEGORY_LABELS[item?.category] || fallback
}

export function buildGraphLayout({
  blocks = [],
  relations = [],
  risks = [],
  blockTitles = {},
  selectedEdge = null,
  relationColor = {},
  relationLabel = {},
}) {
  if (!relations.length || !blocks.length) return null
  const cols = Math.min(4, blocks.length)
  const nodeW = 166, nodeH = 62, gapX = 28, padX = 16, padBottom = 20
  const posById = Object.fromEntries(blocks.map((b, i) => [b.id, { col: i % cols, row: Math.floor(i / cols) }]))
  const rowArcSlots = {}
  const arcMeta = relations.map((r, idx) => {
    const pa = posById[r.left_id]
    const pb = posById[r.right_id]
    if (!pa || !pb) return null
    if (r.left_id === r.right_id) {
      return { kind: 'self', row: pa.row, clearance: 44 }
    }
    if (pa.row === pb.row && Math.abs(pa.col - pb.col) > 1) {
      const colSpan = Math.abs(pa.col - pb.col)
      const slot = rowArcSlots[pa.row] || 0
      rowArcSlots[pa.row] = slot + 1
      const lift = 48 + (colSpan - 2) * 18 + (slot % 3) * 16
      return { kind: 'arc', row: pa.row, lift, clearance: Math.ceil(lift / 2) + 10 }
    }
    if (pa.row === pb.row) {
      return { kind: 'adjacent', row: pa.row, offset: 22 + (idx % 3) * 8, clearance: 0 }
    }
    return { kind: 'cross', row: pa.row, clearance: 0 }
  })
  let maxRow0Clearance = 0
  let maxInnerRowClearance = 0
  for (const meta of arcMeta) {
    if (!meta || !meta.clearance) continue
    if (meta.row === 0) maxRow0Clearance = Math.max(maxRow0Clearance, meta.clearance)
    else maxInnerRowClearance = Math.max(maxInnerRowClearance, meta.clearance)
  }
  const padTop = Math.max(20, maxRow0Clearance)
  const gapY = Math.max(42, maxInnerRowClearance + 14)
  const nodes = blocks.map((b, i) => {
    const col = i % cols
    const row = Math.floor(i / cols)
    const x = padX + col * (nodeW + gapX)
    const y = padTop + row * (nodeH + gapY)
    const riskCount = risks.filter(r => r.block_id === b.id).length
    const title = blockTitles[b.id] || b.title || `Раздел ${i + 1}`
    const edgeHighlighted = Boolean(selectedEdge && (selectedEdge.left_id === b.id || selectedEdge.right_id === b.id))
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
  const edges = relations.map((r, idx) => {
    const a = byId[r.left_id]
    const b = byId[r.right_id]
    const meta = arcMeta[idx]
    if (!a || !b || !meta) return null
    let d
    if (meta.kind === 'self') {
      d = `M ${a.cx - 16} ${a.y} Q ${a.cx} ${a.y - 34} ${a.cx + 16} ${a.y}`
    } else if (meta.kind === 'arc') {
      const mx = (a.cx + b.cx) / 2
      d = `M ${a.cx} ${a.y} Q ${mx} ${a.y - meta.lift} ${b.cx} ${b.y}`
    } else if (meta.kind === 'adjacent') {
      const mx = (a.cx + b.cx) / 2
      const my = (a.cy + b.cy) / 2
      d = `M ${a.cx} ${a.cy} Q ${mx} ${my - meta.offset} ${b.cx} ${b.cy}`
    } else {
      const mx = (a.cx + b.cx) / 2
      const my = (a.cy + b.cy) / 2
      const ctrlX = mx + (idx % 2 === 0 ? -24 : 24)
      d = `M ${a.cx} ${a.cy} Q ${ctrlX} ${my} ${b.cx} ${b.cy}`
    }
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
    height: padTop + padBottom + rows * nodeH + Math.max(0, rows - 1) * gapY,
    nodes,
    edges,
  }
}

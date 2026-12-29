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

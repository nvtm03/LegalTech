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

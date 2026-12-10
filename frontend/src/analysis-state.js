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

export async function request(url, options) {
  const response = await fetch(url, options)
  if (response.status === 204 && response.ok) return null
  const data = await response.json()
  if (!response.ok) {const e=new Error(typeof data.detail === 'string' ? data.detail : 'Проверьте текст и настройки запроса.'); e.status=response.status; throw e}
  return data
}

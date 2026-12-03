export function relatedExceptions(risk, relations) {
  return relations.filter(relation =>
    relation.kind === 'exception'
    && relation.left_id === risk.block_id
    && relation.left_start < risk.quote_end
    && relation.left_end > risk.quote_start
  )
}

export function sourceSegments(text, quotes) {
  // The Python pipeline records offsets in Unicode code points.
  const characters = Array.from(text)
  const segments = []
  const ranges = quotes
    .map((range, highlight) => ({ ...range, highlight }))
    .sort((left, right) => left.start - right.start)
  let cursor = 0

  for (const { start, end, quote, highlight } of ranges) {
    if (!Number.isInteger(start) || !Number.isInteger(end) || start < cursor || end <= start || end > characters.length) {
      continue
    }
    const excerpt = characters.slice(start, end).join('')
    if (excerpt !== quote) continue

    if (start > cursor) segments.push({ text: characters.slice(cursor, start).join('') })
    segments.push({ text: excerpt, highlight })
    cursor = end
  }

  if (cursor < characters.length) segments.push({ text: characters.slice(cursor).join('') })
  return segments
}

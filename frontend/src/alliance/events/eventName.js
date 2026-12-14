/*
 * An event's name in a language: the admins' translation where they gave one
 * (`name_i18n`, typed on the admin Events form), else the English `name`.
 * English itself is never in `name_i18n`.
 *
 * Only for showing. Anything that recognizes an event (its art, its color)
 * goes by the key and the English name, which are the same in every language.
 */
export function eventName(event, lang) {
  if (!event) return ''
  const own = event.name_i18n?.[lang]
  return (typeof own === 'string' && own.trim()) || event.name || ''
}

/**
 * The translations as the admin form sends them: trimmed, the blank ones left
 * out (blank means "use English"), and null when none is left.
 */
export function namesOf(names) {
  const kept = Object.entries(names ?? {})
    .map(([code, text]) => [code, String(text ?? '').trim()])
    .filter(([, text]) => text)
  return kept.length ? Object.fromEntries(kept) : null
}

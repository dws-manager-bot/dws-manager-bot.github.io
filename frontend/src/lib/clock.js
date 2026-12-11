/**
 * The reader's clock: 24-hour or 12-hour, for every time the site shows.
 *
 * One preference for the whole site, alliance and admin pages alike. It lives
 * here, outside React, because many admin pages format with plain functions
 * at module level; the I18n provider keeps this in step with its own state and
 * re-renders the shell, so those functions pick it up on the next render.
 *
 * 24-hour is the default: the game and server time are 24-hour, and so is
 * every time an admin types into a schedule.
 *
 * `hourCycle` rather than `hour12`: `hour12: false` reads "24:05" past
 * midnight in some engines and locales, and `hour12` overrides `hourCycle`
 * when both are given, so it is dropped here.
 */

export const CLOCKS = ['24', '12']
export const DEFAULT_CLOCK = '24'
const KEY = 'pou.clock'

export const isClock = (value) => CLOCKS.includes(value)

export function savedClock() {
  try {
    const value = localStorage.getItem(KEY)
    return isClock(value) ? value : null
  } catch {
    return null
  }
}

export function saveClock(value) {
  try {
    localStorage.setItem(KEY, value)
  } catch {
    // Storage off: the choice holds until the page closes.
  }
}

let current = savedClock() ?? DEFAULT_CLOCK

export const currentClock = () => current

/** Set the clock every formatter here reads. The provider calls this; pages use `setClock` from `useI18n`. */
export function applyClock(value) {
  if (isClock(value)) current = value
}

/**
 * Intl options with the clock applied, whenever they format an hour. A
 * 24-hour hour is always two digits ("09:05", as the game writes it); a
 * 12-hour one is not ("9:05 PM", as people write it).
 */
export function clockOptions(options = {}, clock = current) {
  if (!options.hour && !options.timeStyle) return options
  const rest = { ...options }
  delete rest.hour12
  delete rest.hourCycle
  const twelve = clock === '12'
  const out = { ...rest, hourCycle: twelve ? 'h12' : 'h23' }
  if (rest.hour) out.hour = twelve ? 'numeric' : '2-digit'
  return out
}

const cache = new Map()

/** An Intl.DateTimeFormat with the clock applied; cached, since lists call it per row. */
export function dateTimeFormat(locale, options = {}, clock = current) {
  const key = `${locale ?? ''}|${clock}|${JSON.stringify(options)}`
  let f = cache.get(key)
  if (!f) {
    f = new Intl.DateTimeFormat(locale, clockOptions(options, clock))
    if (cache.size > 200) cache.clear()
    cache.set(key, f)
  }
  return f
}

/** An instant (ISO string, Date or epoch ms) written with the clock applied; '' when it cannot be. */
export function formatAt(instant, options, { locale, clock = current } = {}) {
  if (instant === null || instant === undefined || instant === '') return ''
  const d = instant instanceof Date ? instant : new Date(instant)
  if (Number.isNaN(d.getTime())) return ''
  try {
    return dateTimeFormat(locale, options, clock).format(d)
  } catch {
    return ''
  }
}

/**
 * A wall-clock "HH:MM" (no date, no zone) written with the clock applied:
 * "21:30" or "9:30 PM". Read as UTC, which cannot shift it. Anything that is
 * not a time is returned as it came.
 */
export function formatWall(hhmm, { locale, clock = current } = {}) {
  const m = /^(\d{1,2}):(\d{2})/.exec(String(hhmm ?? ''))
  if (!m || +m[1] > 23 || +m[2] > 59) return hhmm ?? ''
  return formatAt(Date.UTC(2026, 0, 1, +m[1], +m[2]), { hour: '2-digit', minute: '2-digit', timeZone: 'UTC' }, { locale, clock })
}

/* ---------- the time input's halves ---------- */

const pad = (n) => String(n).padStart(2, '0')

/**
 * "HH:MM" (24-hour, as every form stores it) into what the input shows:
 * `{ hour, minute, period }`, hour 0–23 on a 24-hour clock or 1–12 with
 * 'AM' / 'PM' on a 12-hour one. Midnight is 12 AM, noon 12 PM. Null when the
 * value is empty or not a time.
 */
export function splitTime(hhmm, clock = current) {
  const m = /^(\d{1,2}):(\d{2})$/.exec(String(hhmm ?? '').trim())
  if (!m) return null
  const h = Number(m[1])
  const minute = Number(m[2])
  if (h > 23 || minute > 59) return null
  if (clock !== '12') return { hour: h, minute, period: null }
  return { hour: h % 12 === 0 ? 12 : h % 12, minute, period: h < 12 ? 'AM' : 'PM' }
}

/** The inverse: back to "HH:MM", 24-hour. 12 AM is 00, 12 PM is 12. */
export function joinTime({ hour, minute, period }, clock = current) {
  let h = Number(hour)
  const m = Number(minute)
  if (!Number.isInteger(h) || !Number.isInteger(m) || m < 0 || m > 59) return ''
  if (clock === '12') {
    if (h < 1 || h > 12) return ''
    h = (h % 12) + (period === 'PM' ? 12 : 0)
  } else if (h < 0 || h > 23) {
    return ''
  }
  return `${pad(h)}:${pad(m)}`
}

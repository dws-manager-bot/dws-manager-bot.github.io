/*
 * The week as one picture, for the R5 to post in the game's chat: what it
 * says (the model) and where each thing goes (the layout), as plain
 * functions. The drawing itself is in drawWeek.js, which needs a canvas.
 *
 * The model holds every word already written the reader's way: their
 * language, their zone, their clock. The page builds it with the same `t` and
 * `time` it uses for itself, so the picture says exactly what the page says.
 *
 * The layout works in logical coordinates: `x` is measured from the start
 * side, which is the right-hand side in Arabic. The drawing mirrors it.
 */
import { formatAt } from '../../lib/clock.js'
import { SERVER_ZONE } from '../../lib/zones.js'
import { artFor } from './art.js'
import { endsOn } from './calendar.js'
import { eventName } from './eventName.js'
import { endsAt } from './schedule.js'

export const SITE = 'pou.migrate413.com/events'
export const BRAND = '[PoU] Path of Unity'

/** "pou-events-2026-12-07-ko.png", named for the week's Monday and the picture's language. */
export const imageName = (dates, lang) => `pou-events-${dates[0]}${lang ? `-${lang}` : ''}.png`

/**
 * The two zones the sheet offers, as the header toggle does: server time,
 * and the reader's own (the page's zone when it is not server time, else
 * `local`, their last own pick or the device's). The two can be the same.
 */
export const shareZones = (pageZone, local) => [SERVER_ZONE, pageZone !== SERVER_ZONE ? pageZone : local]

/** A `time(instant, options)` like the page's, for a zone, locale and clock of the picture's own. */
export const timeWriter = ({ zone, locale, clock }) => (instant, options) =>
  formatAt(instant, { timeZone: zone, ...options }, { locale, clock })

const HM = { hour: '2-digit', minute: '2-digit' }
const noonUtc = (day) => Date.parse(`${day}T12:00:00Z`)

/**
 * "12:00 – 13:00", or "22:30 – Sun 00:30" when it runs into another day, or
 * just "12:00" for one with no length. `time` is the page's own: the zone and
 * the clock are already in it.
 */
export function whenText(item, zone, time) {
  const start = time(item.starts_at, HM)
  if (!(item.duration_minutes > 0)) return start
  const end = endsAt(item)
  const spans = endsOn(item, zone)
  return `${start} – ${time(end, spans ? { weekday: 'short', ...HM } : HM)}`
}

/** "Dec 7 – 13, 2026": the week, year always, since a picture outlives the week. */
export function rangeText(dates, locale) {
  const options = { timeZone: 'UTC', month: 'short', day: 'numeric', year: 'numeric' }
  const [a, b] = [noonUtc(dates[0]), noonUtc(dates[dates.length - 1])]
  try {
    return new Intl.DateTimeFormat(locale, options).formatRange(a, b)
  } catch {
    const f = new Intl.DateTimeFormat(locale, options)
    return `${f.format(a)} – ${f.format(b)}`
  }
}

/**
 * Everything the picture says. `days` is the page's map of day → items, with
 * the events the reader hid already left out; `color(item)` is the
 * calendar's color for it. `lang` is the picture's language, which names the
 * events: it can differ from the page's.
 */
export function weekModel({ dates, days, zone, locale, lang, dir = 'ltr', t, time, color, zoneName, showEmpty = true }) {
  const dateText = (day, options) => {
    try {
      return new Intl.DateTimeFormat(locale, { timeZone: 'UTC', ...options }).format(noonUtc(day))
    } catch {
      return day
    }
  }
  return {
    dir,
    brand: BRAND,
    title: t('events.image_title'),
    range: rangeText(dates, locale),
    zone: zoneName,
    zoneLine: t('events.zone', { zone: zoneName }),
    none: t('events.day_none'),
    weekNone: t('events.week_none'),
    site: SITE,
    // Days with nothing on are left out when asked; if that is every day, the
    // drawing says the week is empty rather than leaving a blank poster.
    days: dates.filter((day) => showEmpty || days.get(day)?.length).map((day) => ({
      day,
      weekday: dateText(day, { weekday: 'short' }).toLocaleUpperCase(locale),
      date: String(Number(day.slice(8))),
      month: dateText(day, { month: 'short' }),
      weekend: [0, 6].includes(new Date(noonUtc(day)).getUTCDay()),
      items: (days.get(day) ?? []).map((item) => {
        const art = artFor(item)
        return {
          id: `${item.event_id}-${item.starts_at}`,
          name: eventName(item, lang),
          color: color(item),
          when: whenText(item, zone, time),
          note: item.moved ? `${t('events.moved')}${item.note ? ` · ${item.note}` : ''}` : '',
          art: art ? { id: art.id, icon: art.icon, banner: art.banner, focus: art.focus, round: Boolean(art.round) } : null,
        }
      }),
    })),
  }
}

/** The game art the week has, once each, in the order it first appears; at most `max`. */
export function weekArt(model, max = 4) {
  const out = []
  for (const day of model.days) {
    for (const item of day.items) {
      if (item.art && !out.some((a) => a.id === item.art.id)) out.push(item.art)
    }
  }
  return out.slice(0, max)
}

/* ---------------------------------------------------------------- text */

const pieces = (text, locale) => {
  if (typeof Intl.Segmenter === 'function') {
    // Words where the script has them, and Thai and CJK broken where a reader would.
    return [...new Intl.Segmenter(locale, { granularity: 'word' }).segment(text)].map((s) => s.segment)
  }
  return text.split(/(\s+)/).filter(Boolean)
}

const chars = (text) => Array.from(text)

/** As much of `text` as fits in `width` with "…" after it. */
export function ellipsize(text, width, measure) {
  if (measure(text) <= width) return text
  const all = chars(text)
  while (all.length && measure(`${all.join('').trimEnd()}…`) > width) all.pop()
  return `${all.join('').trimEnd()}…`
}

/**
 * `text` in lines no wider than `width`, at most `maxLines`, the last cut
 * with "…" if the rest does not fit. Breaks between words, and inside a word
 * only when the word alone is too wide. `measure(text)` gives a width.
 */
export function wrapText(text, width, measure, { maxLines = 2, locale } = {}) {
  const source = String(text ?? '').trim()
  if (!source) return ['']
  const lines = []
  const starts = [] // where each line begins in `source`, for the cut
  let line = ''
  let pos = 0
  const add = (piece) => {
    if (!line && !piece.trim()) return // no line opens on a space
    if (!line) starts.push(pos)
    line += piece
  }
  const push = () => {
    lines.push(line.trimEnd())
    line = ''
  }
  for (const piece of pieces(source, locale)) {
    if (line && piece.trim() && measure(line + piece) > width) push()
    if (!line && measure(piece) > width) {
      // A word wider than the line: broken where it has to be.
      for (const ch of chars(piece)) {
        if (line && measure(line + ch) > width) push()
        add(ch)
        pos += ch.length
      }
      continue
    }
    add(piece)
    pos += piece.length
  }
  if (line.trim()) push()
  if (lines.length <= maxLines) return lines
  const kept = lines.slice(0, maxLines)
  kept[maxLines - 1] = ellipsize(source.slice(starts[maxLines - 1]).trim(), width, measure)
  return kept
}

/* -------------------------------------------------------------- layout */

export const W = 1080
/* Past this, rows go to one line each, so a crowded week stays a picture a
   chat app will show at a readable size. */
export const MAX_H = 3400

/* Sizes, one place for the layout and the drawing to agree on. */
export const SIZE = {
  frame: 22,
  headTop: 44,
  headH: 380,
  cardX: 56,
  cardW: W - 2 * 56,
  gap: 14,
  footH: 210,
  normal: {
    dateW: 156, padX: 22, padY: 22, icon: 66, iconGap: 22,
    name: 36, nameLine: 44, when: 30, whenLine: 40, note: 25, noteLine: 34, minRow: 112,
  },
  compact: {
    dateW: 132, padX: 18, padY: 12, icon: 42, iconGap: 14, timeGap: 18,
    name: 29, nameLine: 36, when: 27, note: 22, noteLine: 28, minRow: 62,
  },
  emptyH: 82,
  weekNoneH: 150,
  minCard: 160,
}

/**
 * Where everything goes: `{ height, compact, days: [{ y, h, rows: [...] }] }`,
 * rows with their own `y` and `h` and the name already in lines.
 * `measure(text, kind)` gives the width of `text` in the font for `kind`
 * ('name', 'when', 'cname', 'cwhen', 'note', 'cnote').
 */
export function layoutWeek(model, measure, { maxHeight = MAX_H, locale } = {}) {
  const normal = place(model, measure, false, locale)
  if (normal.height <= maxHeight) return normal
  return place(model, measure, true, locale)
}

function place(model, measure, compact, locale) {
  const s = compact ? SIZE.compact : SIZE.normal
  const rowsX = SIZE.cardX + s.dateW
  const rowsW = SIZE.cardW - s.dateW
  const textX = rowsX + s.padX + s.icon + s.iconGap
  let timeW = 0
  if (compact) {
    const widest = Math.max(0, ...model.days.flatMap((d) => d.items.map((i) => measure(i.when, 'cwhen'))))
    timeW = Math.min(Math.ceil(widest), Math.round(rowsW * 0.42))
  }
  const nameX = compact ? rowsX + s.padX + timeW + s.timeGap + s.icon + s.iconGap : textX
  const nameW = SIZE.cardX + SIZE.cardW - s.padX - nameX

  let y = SIZE.headTop + SIZE.headH
  const days = model.days.map((day) => {
    if (!day.items.length) {
      const box = { day, y, h: SIZE.emptyH, rows: [], empty: true }
      y += SIZE.emptyH + SIZE.gap
      return box
    }
    let rowY = 0
    const rows = day.items.map((item) => {
      const lines = wrapText(item.name, nameW, (txt) => measure(txt, compact ? 'cname' : 'name'), {
        maxLines: compact ? 1 : 2, locale,
      })
      const note = item.note
        ? ellipsize(item.note, compact ? nameW : SIZE.cardX + SIZE.cardW - s.padX - textX, (txt) => measure(txt, compact ? 'cnote' : 'note'))
        : ''
      const content = compact
        ? s.nameLine + (note ? s.noteLine : 0)
        : lines.length * s.nameLine + s.whenLine + (note ? s.noteLine : 0)
      const h = Math.max(s.minRow, content + 2 * s.padY)
      const when = compact ? ellipsize(item.when, timeW, (txt) => measure(txt, 'cwhen')) : item.when
      const row = { item, y: rowY, h, lines, note, when }
      rowY += h
      return row
    })
    const h = Math.max(compact ? s.minRow : SIZE.minCard, rowY)
    // A short day's one row grows to fill the card, so its line sits in the middle.
    if (rowY < h) rows[rows.length - 1].h += h - rowY
    const box = { day, y, h, rows, empty: false }
    y += h + SIZE.gap
    return box
  })
  if (!days.length) {
    // Every day empty and empty days left out: one card for the whole week.
    days.push({ day: null, y, h: SIZE.weekNoneH, rows: [], empty: true, whole: true })
    y += SIZE.weekNoneH + SIZE.gap
  }
  return {
    compact,
    days,
    height: y - SIZE.gap + SIZE.footH,
    columns: { rowsX, rowsW, textX, nameX, nameW, timeW, s },
  }
}

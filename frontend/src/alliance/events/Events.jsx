/*
 * What is on, for every member: the calendar the admins keep on the admin
 * Events page, read-only, in the reader's language and time zone. Event names
 * are as the admins typed them: in the reader's language where they gave one,
 * else in English (eventName.js). A name sits in a <bdi>, so an English name on
 * an Arabic page, or the other way round, keeps its own direction.
 *
 * Four views of the same dates: a month to see the shape of it, a week and a
 * day on a timeline, and the list of what is coming, which is the one a phone
 * reads best. Every day is the reader's own day, in their zone.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useI18n } from '../../i18n/I18n.jsx'
import { api } from '../../lib/api.js'
import { SERVER_ZONE, zoneLabel } from '../../lib/zones.js'
import {
  PALETTE, VIEWS, addDays, addMonths, assignColors, bucket, endsOn, hourRange, layoutDay, minuteOfDay,
  monthGrid, readView, startOfDay, utcNoon, weekOf, writeView,
} from './calendar.js'
import { artFor } from './art.js'
import { eventName } from './eventName.js'
import { byDay, dayIn, daysBetween, duration, endsAt, isOn, startsIn } from './schedule.js'
import ShareWeek from './ShareWeek.jsx'
import { localZone } from '../../components/Prefs.jsx'
import './events.css'

const DAYS = 14
/* A month grid is at most six weeks; the extra day covers a zone whose clocks
   change inside it. */
const GRID_DAYS = 43
// The most an API from before the calendar allows, and only from now.
const OLD_API_DAYS = 31
const VIEW_KEY = 'dws.events.view'
const HIDDEN_KEY = 'dws.events.hidden'
const COLORS_KEY = 'dws.events.colors'

const stored = (key) => {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}
const store = (key, value) => {
  try {
    localStorage.setItem(key, value)
  } catch {
    // Private windows can refuse storage; the choice lasts the visit.
  }
}
const savedColors = () => {
  try {
    const map = JSON.parse(stored(COLORS_KEY) || '{}')
    return map && typeof map === 'object' && !Array.isArray(map) ? map : {}
  } catch {
    return {}
  }
}
const savedHidden = () => {
  try {
    const list = JSON.parse(stored(HIDDEN_KEY) || '[]')
    return new Set(Array.isArray(list) ? list : [])
  } catch {
    return new Set()
  }
}

const cls = (...names) => names.filter(Boolean).join(' ')

/** The event's icon from the game, or nothing for one without art. */
function Icon({ event, size, className }) {
  const art = artFor(event)
  if (!art) return null
  return (
    <img
      className={cls('ev-ico', art.round && 'round', className)}
      src={art.icon}
      width={size}
      height={size}
      alt=""
      aria-hidden="true"
      decoding="async"
    />
  )
}

/** A picture frame, for the button that makes one. */
const ImageGlyph = () => (
  <svg className="ev-share-ico" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
    <rect x="3" y="4" width="18" height="16" rx="2.5" fill="none" stroke="currentColor" strokeWidth="2" />
    <circle cx="9" cy="10" r="2" fill="currentColor" />
    <path d="M4 18l5.5-5.5 3.5 3.5 2.5-2.5L20 18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
  </svg>
)

/** The icon where there is one, else the event's colored dot. */
const Mark = ({ event, size }) => (artFor(event) ? <Icon event={event} size={size} /> : <i className="ev-dot" aria-hidden="true" />)

function useMedia(query) {
  const [match, setMatch] = useState(() => window.matchMedia?.(query).matches ?? false)
  useEffect(() => {
    const list = window.matchMedia?.(query)
    if (!list) return undefined
    const sync = () => setMatch(list.matches)
    sync()
    list.addEventListener('change', sync)
    return () => list.removeEventListener('change', sync)
  }, [query])
  return match
}

export default function Events() {
  const { t, time, zone, locale, dir, hour12, lang } = useI18n()
  const [now, setNow] = useState(() => Date.now())
  const [{ view, date }, setNav] = useState(() => readView(window.location.search, stored(VIEW_KEY)))
  const [hidden, setHidden] = useState(savedHidden)
  const wide = useMedia('(min-width: 900px)')

  // Countdowns, "on now" and the now-line move on by themselves.
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30_000)
    return () => clearInterval(timer)
  }, [])

  const today = dayIn(new Date(now).toISOString(), zone)
  const anchor = date ?? today
  // Monday for everyone (the R5's call, 2026-12-09), so screenshots members share line up.
  const weekStart = 1
  const grid = useMemo(() => monthGrid(anchor, weekStart), [anchor, weekStart])
  const week = useMemo(() => weekOf(anchor, weekStart), [anchor, weekStart])
  const first = grid[0][0]

  // The address says what is on screen, so it can be shared.
  useEffect(() => {
    store(VIEW_KEY, view)
    const search = writeView(window.location.search, { view, date })
    if (search !== window.location.search) {
      window.history.replaceState(window.history.state, '', `${window.location.pathname}${search}${window.location.hash}`)
    }
  }, [view, date])

  /* What is coming, for the list and "Next up": from now, as it always was. */
  const [upcoming, setUpcoming] = useState(null)
  const [failed, setFailed] = useState(false)
  const loadUpcoming = useCallback(() => {
    setFailed(false)
    api.upcomingEvents(DAYS).then(setUpcoming).catch(() => setFailed(true))
  }, [])
  useEffect(loadUpcoming, [loadUpcoming])

  /* The month around the date on screen, past days included: one request per
     month grid, kept for the visit. A week or a day is always inside its
     month's grid, so they need no request of their own. */
  const months = useRef(new Map())
  const oldApi = useRef(false)
  const [span, setSpan] = useState({ key: null, items: null, failed: false })
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const key = `${zone}|${first}`
    let live = true
    const cached = months.current.get(key)
    setSpan({ key, items: cached ?? null, failed: false })
    if (cached) return undefined
    const fetchMonth = async () => {
      const start = startOfDay(first, zone)
      if (!oldApi.current && start) {
        try {
          return await api.upcomingEvents(GRID_DAYS, start)
        } catch (err) {
          // An API older than the calendar: take what it has, which is from now.
          if (err?.status !== 422) throw err
          oldApi.current = true
        }
      }
      return api.upcomingEvents(OLD_API_DAYS)
    }
    fetchMonth()
      .then((items) => {
        months.current.set(key, items)
        if (live) setSpan({ key, items, failed: false })
      })
      .catch(() => live && setSpan({ key, items: null, failed: true }))
    return () => {
      live = false
    }
  }, [first, zone, retry])

  const retryAll = () => {
    loadUpcoming()
    setRetry((n) => n + 1)
  }

  /* Every event seen, for the legend that hides and shows them. */
  const kinds = useMemo(() => {
    const seen = new Map()
    for (const item of [...(upcoming ?? []), ...(span.items ?? [])]) {
      if (!seen.has(item.key)) {
        seen.set(item.key, { key: item.key, name: item.name, name_i18n: item.name_i18n, event_id: item.event_id, color: item.color })
      }
    }
    return [...seen.values()].sort((a, b) => eventName(a, lang).localeCompare(eventName(b, lang), locale))
  }, [upcoming, span.items, locale, lang])
  /* Each event keeps the color it was first given on this device. */
  const colorsSaved = useRef(null)
  if (colorsSaved.current === null) colorsSaved.current = savedColors()
  const slots = useMemo(() => assignColors(kinds, colorsSaved.current), [kinds])
  useEffect(() => {
    const text = JSON.stringify(slots)
    if (text !== JSON.stringify(colorsSaved.current)) {
      colorsSaved.current = slots
      store(COLORS_KEY, text)
    }
  }, [slots])
  const color = (item) => PALETTE[slots[item.key] ?? 0]

  const toggle = (key) => {
    setHidden((was) => {
      const next = new Set(was)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      store(HIDDEN_KEY, JSON.stringify([...next]))
      return next
    })
  }
  const shown = (items) => (items ?? []).filter((item) => !hidden.has(item.key))

  const days = useMemo(
    () => bucket((span.items ?? []).filter((item) => !hidden.has(item.key)), zone),
    [span.items, zone, hidden],
  )
  const groups = upcoming ? byDay(shown(upcoming), zone, now) : []
  const next = groups[0]?.items[0]

  /* Words and times, the reader's way. A calendar date has no zone, so it is
     named in UTC, which cannot shift it. */
  const clock = (instant) => time(instant, { hour: '2-digit', minute: '2-digit' })
  const serverClock = (instant) => {
    if (zone === SERVER_ZONE) return null
    return t('events.server_at', { time: time(instant, { timeZone: SERVER_ZONE, hour: '2-digit', minute: '2-digit' }) })
  }
  const dayLabel = (day, options) => {
    try {
      return new Intl.DateTimeFormat(locale, { timeZone: 'UTC', ...options }).format(utcNoon(day))
    } catch {
      return day
    }
  }
  const sameYear = (day) => day.slice(0, 4) === today.slice(0, 4)
  const dayHead = (day) => {
    const ahead = daysBetween(today, day)
    const full = dayLabel(day, { weekday: 'long', month: 'long', day: 'numeric', year: sameYear(day) ? undefined : 'numeric' })
    if (ahead === 0 || ahead === 1) {
      return (
        <>
          {t(ahead === 0 ? 'events.today' : 'events.tomorrow')}{' '}
          <span className="ev-date">{full}</span>
        </>
      )
    }
    return full
  }
  const nameOf = (item) => eventName(item, lang)
  const ctx = { t, time, zone, locale, hour12, now, today, clock, serverClock, dayLabel, dayHead, color, nameOf }

  /* Moving through time. */
  const setView = (v) => setNav((n) => ({ ...n, view: v }))
  const setDate = (d) => setNav((n) => ({ ...n, date: d === today ? null : d }))
  const step = (by) => {
    if (view === 'month') {
      const month = addMonths(`${anchor.slice(0, 8)}01`, by)
      setDate(month.slice(0, 7) === today.slice(0, 7) ? today : month)
    } else {
      setDate(addDays(anchor, by * (view === 'week' ? 7 : 1)))
    }
  }
  const openDay = (d) => setNav({ view: 'day', date: d === today ? null : d })

  let period = ''
  if (view === 'month') {
    period = dayLabel(anchor, { month: 'long', year: 'numeric' })
  } else if (view === 'week') {
    const range = { timeZone: 'UTC', month: 'short', day: 'numeric', year: sameYear(week[0]) && sameYear(week[6]) ? undefined : 'numeric' }
    try {
      period = new Intl.DateTimeFormat(locale, range).formatRange(utcNoon(week[0]), utcNoon(week[6]))
    } catch {
      period = `${dayLabel(week[0], range)} – ${dayLabel(week[6], range)}`
    }
  } else if (view === 'day') {
    period = dayLabel(anchor, { weekday: 'short', month: 'short', day: 'numeric', year: sameYear(anchor) ? undefined : 'numeric' })
  }

  const loading = span.items === null && !span.failed

  /* The week on screen as a picture for the game's chat, starting in the
     reader's language, zone and clock, without the events they hid. The
     sheet can ask for the same week in the other zone it offers. */
  const [sharing, setSharing] = useState(false)
  const zoneName = zone === SERVER_ZONE ? t('shell.prefs.server_time') : zoneLabel(zone)
  const canShare = view === 'week' && span.items !== null
  const notHidden = useCallback((list) => (list ?? []).filter((item) => !hidden.has(item.key)), [hidden])
  const shareItems = useMemo(() => notHidden(span.items), [notHidden, span.items])
  const fetchWeek = useCallback((z) => api.upcomingEvents(8, startOfDay(week[0], z)), [week])

  return (
    <div className="ev" data-clock={hour12 ? '12' : '24'}>
      <div className="page-head ev-head">
        <h2>{t('events.title')}</h2>
        <div className="ev-seg" role="group" aria-label={t('events.view_label')}>
          {VIEWS.map((v) => (
            <button key={v} type="button" className={view === v ? 'on' : undefined} aria-pressed={view === v} onClick={() => setView(v)}>
              {t(`events.view_${v}`)}
            </button>
          ))}
        </div>
      </div>
      <p className="muted small ev-caption">
        {view === 'list' && `${t('events.caption', { days: DAYS })} `}
        {t('events.zone', { zone: zoneName })}
      </p>

      {(failed || span.failed) && (
        <div className="panel ev-failed">
          <p className="error">{t('events.failed')}</p>
          <button className="btn" onClick={retryAll}>{t('events.retry')}</button>
        </div>
      )}

      {next && (
        <section className={cls('card ev-next', artFor(next) && 'art')} style={{ '--ev': color(next) }}>
          {/* Only the next event's banner is ever on the page, so only it loads. */}
          {artFor(next) && (
            <img
              className="ev-next-art"
              src={artFor(next).banner}
              style={{ objectPosition: artFor(next).focus }}
              alt=""
              aria-hidden="true"
              decoding="async"
            />
          )}
          <div className="ev-label">{t('events.next')}</div>
          <div className="ev-next-name"><Mark event={next} size={28} /><bdi>{nameOf(next)}</bdi></div>
          <div className="ev-next-when">
            {time(next.starts_at, { weekday: 'short', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}
          </div>
          <div className="ev-next-meta">
            {isOn(next, now)
              ? <span className="ev-on">{t('events.on_now')}</span>
              : <span className="ev-soon">{startsIn(next, now, locale)}</span>}
            {serverClock(next.starts_at) && <span className="muted">{serverClock(next.starts_at)}</span>}
          </div>
        </section>
      )}

      {view !== 'list' && (
        <div className="ev-nav">
          <div className="ev-nav-btns">
            <button type="button" className="btn ev-arrow" aria-label={t('events.prev_period')} onClick={() => step(-1)}>
              <span aria-hidden="true">‹</span>
            </button>
            <button type="button" className="btn" onClick={() => setDate(today)} disabled={date === null}>
              {t('events.today')}
            </button>
            <button type="button" className="btn ev-arrow" aria-label={t('events.next_period')} onClick={() => step(1)}>
              <span aria-hidden="true">›</span>
            </button>
          </div>
          <h3 className="ev-period" aria-live="polite">{period}</h3>
          {loading && <span className="muted small">{t('shell.loading')}</span>}
          {canShare && (
            <button type="button" className="btn ev-share" onClick={() => setSharing(true)}>
              <ImageGlyph />
              {t('events.share_open')}
            </button>
          )}
        </div>
      )}

      {kinds.length > 0 && (
        <div className="ev-legend">
          <div className="ev-legend-chips" role="group" aria-label={t('events.filter_hint')}>
            {kinds.map((k) => (
              <button
                key={k.key}
                type="button"
                className={cls('ev-key', hidden.has(k.key) && 'off')}
                style={{ '--ev': color(k) }}
                aria-pressed={!hidden.has(k.key)}
                onClick={() => toggle(k.key)}
              >
                <Mark event={k} size={22} />
                <bdi>{nameOf(k)}</bdi>
              </button>
            ))}
          </div>
          <p className="muted small ev-legend-hint">{t('events.filter_hint')}</p>
        </div>
      )}

      {view === 'month' && (
        <MonthView grid={grid} anchor={anchor} days={days} ctx={ctx} rtl={dir === 'rtl'} onPick={setDate} />
      )}
      {view === 'week' && (wide
        ? <Timeline dates={week} days={days} ctx={ctx} hourPx={32} onOpenDay={openDay} />
        : <WeekList dates={week} days={days} ctx={ctx} />)}
      {view === 'day' && <DayView day={anchor} items={days.get(anchor) ?? []} ctx={ctx} wide={wide} />}
      {sharing && canShare && (
        <ShareWeek
          dates={week}
          items={shareItems}
          pageZone={zone}
          localZone={localZone()}
          fetchWeek={fetchWeek}
          shown={notHidden}
          color={color}
          lang={lang}
          clock={hour12 ? '12' : '24'}
          hiddenNote={hidden.size > 0}
          t={t}
          onClose={() => setSharing(false)}
        />
      )}
      {view === 'list' && (
        <>
          {!upcoming && !failed && <p className="muted">{t('shell.loading')}</p>}
          {upcoming && !groups.length && <p className="muted ev-none">{t('events.none')}</p>}
          {groups.map((group) => (
            <section className="ev-day" key={group.day}>
              <h3>{dayHead(group.day)}</h3>
              <Agenda items={group.items} ctx={ctx} />
            </section>
          ))}
        </>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ rows */

function Agenda({ items, ctx }) {
  return (
    <ul className="ev-list">
      {items.map((item) => <Row key={`${item.event_id}-${item.starts_at}`} item={item} ctx={ctx} />)}
    </ul>
  )
}

function Row({ item, ctx }) {
  const { t, time, zone, locale, now, clock, serverClock, color, nameOf } = ctx
  const on = isOn(item, now)
  const over = endsAt(item) <= now
  const spans = endsOn(item, zone)
  return (
    <li className={cls('ev-row', on && 'on', over && 'over')} style={{ '--ev': color(item) }}>
      <span className="ev-time">{clock(item.starts_at)}</span>
      <span className="ev-body">
        <span className="ev-name"><Icon event={item} size={24} /><bdi>{nameOf(item)}</bdi></span>
        <span className="ev-meta muted">
          {on && <span className="ev-on">{t('events.on_now')}</span>}
          <span>{duration(item.duration_minutes, locale)}</span>
          {spans && (
            <span>{t('events.until', { time: time(endsAt(item), { weekday: 'short', hour: '2-digit', minute: '2-digit' }) })}</span>
          )}
          {serverClock(item.starts_at) && <span>{serverClock(item.starts_at)}</span>}
          {item.moved && (
            <span className="ev-moved">
              {t('events.moved')}{item.note ? ` · ${item.note}` : ''}
            </span>
          )}
        </span>
      </span>
    </li>
  )
}

function DayAgenda({ day, items, ctx, compact = false }) {
  const { t, today, dayHead } = ctx
  return (
    <section className={cls('ev-day', day < today && 'past', compact && !items.length && 'empty')}>
      <h3>
        {dayHead(day)}
        {compact && !items.length && <span className="ev-day-none"> · {t('events.day_none')}</span>}
      </h3>
      {items.length > 0 && <Agenda items={items} ctx={ctx} />}
      {!compact && !items.length && <p className="muted ev-empty">{t('events.day_none')}</p>}
    </section>
  )
}

/* ----------------------------------------------------------------- month */

const CHIPS = 3

function MonthView({ grid, anchor, days, ctx, rtl, onPick }) {
  const { t, now, today, clock, dayLabel, color, nameOf } = ctx
  const month = anchor.slice(0, 7)
  const body = useRef(null)
  const [focusOn, setFocusOn] = useState(null)

  // Arrow keys walk the days, and the focus follows into the next month.
  useEffect(() => {
    if (focusOn) body.current?.querySelector(`[data-day="${focusOn}"]`)?.focus()
  }, [focusOn, grid])
  const onKeyDown = (e) => {
    const side = rtl ? -1 : 1
    const by = { ArrowLeft: -side, ArrowRight: side, ArrowUp: -7, ArrowDown: 7 }[e.key]
    if (!by) return
    e.preventDefault()
    const to = addDays(anchor, by)
    onPick(to)
    setFocusOn(to)
  }

  const picked = days.get(anchor) ?? []
  return (
    <>
      <div className="ev-month">
        <div className="ev-wdays" aria-hidden="true">
          {grid[0].map((d) => (
            <span key={d}>
              <span className="ev-wide">{dayLabel(d, { weekday: 'short' })}</span>
              <span className="ev-narrow">{dayLabel(d, { weekday: 'narrow' })}</span>
            </span>
          ))}
        </div>
        <div className="ev-mgrid" ref={body} onKeyDown={onKeyDown}>
          {grid.flat().map((day) => {
            const items = days.get(day) ?? []
            const label = `${dayLabel(day, { weekday: 'long', month: 'long', day: 'numeric' })}, ${
              items.length ? t('events.count', { count: items.length }) : t('events.day_none')}`
            return (
              <button
                key={day}
                type="button"
                data-day={day}
                className={cls(
                  'ev-cell',
                  !day.startsWith(month) && 'out',
                  day < today && 'past',
                  day === today && 'today',
                  day === anchor && 'picked',
                )}
                aria-label={label}
                aria-pressed={day === anchor}
                aria-current={day === today ? 'date' : undefined}
                tabIndex={day === anchor ? 0 : -1}
                onClick={() => onPick(day)}
              >
                <span className="ev-mnum">{Number(day.slice(8))}</span>
                <span className="ev-chips" aria-hidden="true">
                  {items.slice(0, CHIPS).map((item) => (
                    <span
                      key={`${item.event_id}-${item.starts_at}`}
                      className={cls('ev-chip', isOn(item, now) && 'on', item.moved && 'moved')}
                      style={{ '--ev': color(item) }}
                    >
                      <Icon event={item} size={14} />
                      <b>{clock(item.starts_at)}</b> <bdi>{nameOf(item)}</bdi>
                    </span>
                  ))}
                  {items.length > CHIPS && <span className="ev-more">+{items.length - CHIPS}</span>}
                </span>
                <span className="ev-dots" aria-hidden="true">
                  {items.slice(0, CHIPS).map((item) => (
                    <i
                      key={`${item.event_id}-${item.starts_at}`}
                      className={cls('ev-dot', isOn(item, now) && 'on')}
                      style={{ '--ev': color(item) }}
                    />
                  ))}
                  {items.length > CHIPS && <span className="ev-more">+{items.length - CHIPS}</span>}
                </span>
              </button>
            )
          })}
        </div>
      </div>
      <DayAgenda day={anchor} items={picked} ctx={ctx} />
    </>
  )
}

/* ------------------------------------------------------------ week / day */

function WeekList({ dates, days, ctx }) {
  return (
    <div className="ev-weeklist">
      {dates.map((day) => <DayAgenda key={day} day={day} items={days.get(day) ?? []} ctx={ctx} compact />)}
    </div>
  )
}

function DayView({ day, items, ctx, wide }) {
  const { t } = ctx
  if (!items.length) return <p className="muted ev-none">{t('events.day_none')}</p>
  return (
    <div className={cls('ev-dayview', wide && 'wide')}>
      <Timeline dates={[day]} days={new Map([[day, items]])} ctx={ctx} hourPx={48} />
      <Agenda items={items} ctx={ctx} />
    </div>
  )
}

// A block is drawn at least this tall, so a short event still has its name.
const MIN_BLOCK_PX = 24

/**
 * Days side by side on an axis of hours, each event a block where it falls.
 * The axis covers the hours that have something in them (and now), so a day
 * with one event at 22:00 is not a screen of empty morning.
 */
function Timeline({ dates, days, ctx, hourPx, onOpenDay }) {
  const { t, time, now, today, zone, hour12, clock, dayLabel, color, nameOf } = ctx
  const pxPerMin = hourPx / 60
  const layouts = dates.map((day) => layoutDay(days.get(day) ?? [], zone, { minMinutes: MIN_BLOCK_PX / pxPerMin }))
  const nowMin = dates.includes(today) ? minuteOfDay(new Date(now).toISOString(), zone) : null
  const [from, to] = hourRange(layouts.flat(), { also: nowMin === null ? [] : [nowMin] })
  const y = (minutes) => (minutes - from * 60) * pxPerMin

  /* "13:00" on a 24-hour clock, "1 PM" on a 12-hour one: the minutes are
     always :00 on the axis, and the narrow column has no room for them. */
  const hourLabel = (h) =>
    time(Date.UTC(2026, 0, 1, h), hour12 ? { timeZone: 'UTC', hour: 'numeric' } : { timeZone: 'UTC', hour: '2-digit', minute: '2-digit' })
      || `${String(h).padStart(2, '0')}:00`
  const hours = Array.from({ length: to - from - 1 }, (_, i) => from + i + 1)

  return (
    <div className="ev-tl" style={{ '--cols': dates.length, '--hour': `${hourPx}px` }}>
      {dates.length > 1 && (
        <div className="ev-tl-heads">
          <span />
          {dates.map((day) => (
            <button
              key={day}
              type="button"
              className={cls('ev-tl-head', day < today && 'past', day === today && 'today')}
              aria-current={day === today ? 'date' : undefined}
              onClick={() => onOpenDay?.(day)}
            >
              <span>{dayLabel(day, { weekday: 'short' })}</span>
              <b>{dayLabel(day, { day: 'numeric' })}</b>
            </button>
          ))}
        </div>
      )}
      <div className="ev-tl-scroll">
        <div className="ev-tl-body" style={{ height: (to - from) * hourPx }}>
          <div className="ev-tl-axis" aria-hidden="true">
            {hours.map((h) => (
              <span key={h} style={{ top: y(h * 60) }}>{hourLabel(h)}</span>
            ))}
          </div>
          {dates.map((day, i) => (
            <div key={day} className={cls('ev-tl-col', day < today && 'past', day === today && 'today')}>
              {day === today && nowMin !== null && <div className="ev-now" style={{ top: y(nowMin) }} aria-hidden="true" />}
              {layouts[i].map((b) => {
                const { item } = b
                const tall = Math.max(b.height * pxPerMin, MIN_BLOCK_PX)
                const cramped = tall < 36 || (b.cols > 1 && dates.length > 1)
                // An icon where the block has room: always on a day's wide column,
                // on a week only in a block of its own that is more than one line.
                const iconSize = dates.length === 1 ? (tall < 36 ? 16 : 20) : (!cramped && b.cols === 1 ? 16 : 0)
                const style = {
                  '--ev': color(item),
                  top: y(b.top),
                  height: tall,
                  insetInlineStart: `calc(${(b.col / b.cols) * 100}% + 2px)`,
                  width: `calc(${100 / b.cols}% - 4px)`,
                }
                const on = isOn(item, now)
                const label = `${clock(item.starts_at)} ${nameOf(item)}${on ? ` · ${t('events.on_now')}` : ''}${item.moved ? ` · ${t('events.moved')}` : ''}`
                const Block = onOpenDay ? 'button' : 'div'
                return (
                  <Block
                    key={`${item.event_id}-${item.starts_at}`}
                    type={onOpenDay ? 'button' : undefined}
                    className={cls(
                      'ev-block', cramped && 'short', on && 'on', endsAt(item) <= now && 'over',
                      item.moved && 'moved', b.clipped && 'clipped',
                    )}
                    style={style}
                    title={label}
                    aria-label={onOpenDay ? label : undefined}
                    aria-hidden={onOpenDay ? undefined : 'true'}
                    onClick={onOpenDay ? () => onOpenDay(day) : undefined}
                  >
                    {iconSize > 0 && <Icon event={item} size={iconSize} />}
                    <b>{clock(item.starts_at)}</b> <bdi>{nameOf(item)}</bdi>
                  </Block>
                )
              })}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

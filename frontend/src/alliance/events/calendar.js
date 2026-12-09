/*
 * The Events calendar as plain functions: which days a month or a week shows,
 * which day an occurrence falls on in the reader's zone, where it sits on a
 * day's timeline, and what color it is.
 *
 * A day here is a calendar date, "2026-12-09", with no zone of its own: the
 * arithmetic on it is done on UTC midnights, which no zone can shift. Turning
 * an instant into a day, or a day's start into an instant, goes through
 * lib/tz.js against the reader's zone, as every time in the app does.
 */
import { utcToZoned, zonedToIso } from '../../lib/tz.js'
import { dayIn, endsAt } from './schedule.js'

const DAY_MS = 24 * 60 * 60_000
const pad = (n) => String(n).padStart(2, '0')

export const VIEWS = ['month', 'week', 'day', 'list']

const parts = (day) => day.split('-').map(Number)
const utcOf = (day) => {
  const [y, m, d] = parts(day)
  return Date.UTC(y, m - 1, d)
}
const fromUtc = (ms) => new Date(ms).toISOString().slice(0, 10)

/** A real calendar date written "YYYY-MM-DD", and nothing else. */
export function isDay(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  return fromUtc(utcOf(value)) === value
}

export const addDays = (day, n) => fromUtc(utcOf(day) + n * DAY_MS)

/** 0 = Sunday … 6 = Saturday, as Date and Intl number them. */
export const weekday = (day) => new Date(utcOf(day)).getUTCDay()

/** The same day `n` months on, or the month's last day when it is shorter. */
export function addMonths(day, n) {
  const [y, m, d] = parts(day)
  const first = new Date(Date.UTC(y, m - 1 + n, 1))
  const last = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0)).getUTCDate()
  return `${first.getUTCFullYear()}-${pad(first.getUTCMonth() + 1)}-${pad(Math.min(d, last))}`
}

/** Noon UTC on `day`: an instant Intl can name the date of, written in UTC. */
export const utcNoon = (day) => utcOf(day) + DAY_MS / 2

/** The seven days of the week `day` is in. */
export function weekOf(day, weekStart = 1) {
  const back = (weekday(day) - weekStart + 7) % 7
  const first = addDays(day, -back)
  return Array.from({ length: 7 }, (_, i) => addDays(first, i))
}

/** The month `day` is in, as whole weeks: four to six rows of seven days. */
export function monthGrid(day, weekStart = 1) {
  const first = `${day.slice(0, 8)}01`
  const last = addDays(addMonths(first, 1), -1)
  const rows = []
  for (let start = weekOf(first, weekStart)[0]; start <= last; start = addDays(start, 7)) {
    rows.push(Array.from({ length: 7 }, (_, i) => addDays(start, i)))
  }
  return rows
}

/** The instant `day` begins in `zone`, as ISO for the API. */
export const startOfDay = (day, zone) => zonedToIso(`${day}T00:00`, zone)

/** Minutes past midnight on the wall clock of `zone`. */
export function minuteOfDay(instant, zone) {
  const wall = utcToZoned(instant, zone)
  return Number(wall.slice(11, 13)) * 60 + Number(wall.slice(14, 16))
}

/** The items under each day they start on in `zone`, soonest first. */
export function bucket(items, zone) {
  const out = new Map()
  for (const item of [...items].sort((a, b) => new Date(a.starts_at) - new Date(b.starts_at))) {
    const day = dayIn(item.starts_at, zone)
    if (!out.has(day)) out.set(day, [])
    out.get(day).push(item)
  }
  return out
}

/** The day an item ends on in `zone`, when that is not the day it starts. */
export function endsOn(item, zone) {
  if (item.duration_minutes <= 0) return null
  // The last minute it is on: one ending at midnight did not run into the next day.
  const end = dayIn(new Date(endsAt(item) - 60_000).toISOString(), zone)
  return end === dayIn(item.starts_at, zone) ? null : end
}

/**
 * Where a day's items sit on its timeline: `top` and `height` in minutes from
 * midnight, cut at midnight, and side by side where they overlap. An item is
 * treated as at least `minMinutes` long, so two short ones drawn taller than
 * they last do not cover each other.
 */
export function layoutDay(items, zone, { minMinutes = 0 } = {}) {
  const boxes = items
    .map((item) => {
      const top = minuteOfDay(item.starts_at, zone)
      const end = Math.min(24 * 60, top + item.duration_minutes)
      return { item, top, height: Math.max(0, end - top), clipped: top + item.duration_minutes > 24 * 60 }
    })
    .sort((a, b) => a.top - b.top || b.height - a.height)

  const out = []
  let cluster = []
  let clusterEnd = -1
  const close = () => {
    const cols = Math.max(1, ...cluster.map((b) => b.col + 1))
    for (const b of cluster) out.push({ ...b, cols })
    cluster = []
  }
  for (const box of boxes) {
    const bottom = box.top + Math.max(box.height, minMinutes)
    if (cluster.length && box.top >= clusterEnd) close()
    const taken = new Set(cluster.filter((b) => b.top + Math.max(b.height, minMinutes) > box.top).map((b) => b.col))
    let col = 0
    while (taken.has(col)) col += 1
    cluster.push({ ...box, col })
    clusterEnd = Math.max(clusterEnd, bottom)
  }
  if (cluster.length) close()
  return out
}

/* Colors that read on the zinc cards and stay clear of the gold accent, the
   green of "on now" and the red now-line. */
export const PALETTE = ['#60a5fa', '#c084fc', '#f472b6', '#2dd4bf', '#fb923c', '#a3e635', '#818cf8', '#22d3ee']

/**
 * A palette slot for every event, keeping the ones already given (`saved`,
 * key → slot) so an event stays the color the reader learned. A new event
 * takes the first free slot, in event-id order; with none free, one whose event
 * is not on screen, and only then a shared one.
 */
export function assignColors(kinds, saved = {}) {
  // The server numbers the events itself (`color`), the same for everyone; an
  // API from before that falls back to numbering what this device has seen.
  if (kinds.length && kinds.every((k) => Number.isInteger(k.color))) {
    return Object.fromEntries(kinds.map((k) => [k.key, k.color % PALETTE.length]))
  }
  const out = {}
  for (const [key, slot] of Object.entries(saved ?? {})) {
    if (Number.isInteger(slot) && slot >= 0 && slot < PALETTE.length) out[key] = slot
  }
  const seen = new Set(kinds.map((k) => k.key))
  for (const kind of [...kinds].sort((a, b) => a.event_id - b.event_id)) {
    if (kind.key in out) continue
    const used = new Set(Object.values(out))
    let slot = PALETTE.findIndex((_, i) => !used.has(i))
    if (slot < 0) {
      const stale = Object.keys(out).find((key) => !seen.has(key))
      if (stale !== undefined) {
        slot = out[stale]
        delete out[stale]
      } else {
        slot = Math.abs(Number(kind.event_id) || 0) % PALETTE.length
      }
    }
    out[kind.key] = slot
  }
  return out
}

/**
 * The hours a timeline needs: from an hour before the first box (or `also`,
 * minutes such as now) to an hour after the last, at least `minHours` long.
 * Without anything to show, the working day.
 */
export function hourRange(boxes, { also = [], minHours = 6 } = {}) {
  const tops = [...boxes.map((b) => b.top), ...also]
  const bottoms = [...boxes.map((b) => b.top + b.height), ...also]
  if (!tops.length) return [8, 20]
  let start = Math.max(0, Math.floor(Math.min(...tops) / 60) - 1)
  let end = Math.min(24, Math.ceil(Math.max(...bottoms) / 60) + 1)
  while (end - start < minHours) {
    if (end < 24) end += 1
    else start -= 1
  }
  return [start, end]
}

/** The view and date a URL names, or else the one last used and today. */
export function readView(search, saved) {
  const q = new URLSearchParams(search)
  const view = [q.get('view'), saved].find((v) => VIEWS.includes(v)) ?? 'week'
  const date = isDay(q.get('date')) ? q.get('date') : null
  return { view, date }
}

/** `search` with the view and date written in, the rest left as it was. */
export function writeView(search, { view, date }) {
  const q = new URLSearchParams(search)
  q.set('view', view)
  if (date) q.set('date', date)
  else q.delete('date')
  const s = q.toString()
  return s ? `?${s}` : ''
}

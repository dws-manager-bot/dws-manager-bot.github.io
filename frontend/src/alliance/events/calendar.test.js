import { describe, it, expect } from 'vitest'
import {
  PALETTE, addDays, addMonths, assignColors, bucket, endsOn, hourRange, isDay, layoutDay, minuteOfDay, monthGrid,
  readView, startOfDay, weekOf, weekday, writeView,
} from './calendar.js'

const item = (starts_at, duration_minutes = 60, event_id = 1) => ({ starts_at, duration_minutes, event_id, name: 'x' })

describe('days', () => {
  it('steps across month and year ends', () => {
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01')
    expect(addDays('2026-03-01', -1)).toBe('2026-02-28')
    expect(addMonths('2026-01-31', 1)).toBe('2026-02-28')
    expect(addMonths('2026-12-09', 1)).toBe('2027-01-09')
    expect(addMonths('2026-01-15', -1)).toBe('2025-12-15')
  })

  it('knows a real date from anything else', () => {
    expect(isDay('2026-12-09')).toBe(true)
    expect(isDay('2026-02-30')).toBe(false)
    expect(isDay('2026-12-9')).toBe(false)
    expect(isDay(null)).toBe(false)
  })

  it('numbers weekdays from Sunday', () => {
    expect(weekday('2026-12-06')).toBe(0)
    expect(weekday('2026-12-09')).toBe(3)
  })
})

describe('weeks and months', () => {
  it('starts a week on the day asked', () => {
    expect(weekOf('2026-12-09', 1)).toEqual([
      '2026-12-07', '2026-12-08', '2026-12-09', '2026-12-10', '2026-12-11', '2026-12-12', '2026-12-13',
    ])
    expect(weekOf('2026-12-09', 0)[0]).toBe('2026-12-06')
    // A Sunday is the last day of a Monday week, the first of a Sunday one.
    expect(weekOf('2026-12-13', 1)[0]).toBe('2026-12-07')
    expect(weekOf('2026-12-13', 0)[0]).toBe('2026-12-13')
  })

  it('lays a month out in whole weeks', () => {
    const dec = monthGrid('2026-12-09', 1)
    expect(dec.length).toBe(5)
    expect(dec[0][0]).toBe('2026-11-30')
    expect(dec[4][6]).toBe('2027-01-03')
    // March 2026 starts on a Sunday: six rows from Monday, five from Sunday.
    expect(monthGrid('2026-03-10', 1).length).toBe(6)
    expect(monthGrid('2026-03-10', 0).length).toBe(5)
    // February 2026, also from a Sunday, is exactly four weeks.
    expect(monthGrid('2026-02-10', 0).length).toBe(4)
    expect(monthGrid('2026-02-10', 0)[0][0]).toBe('2026-02-01')
  })

  it("holds every week of the month, so a week view's data is in its month's", () => {
    const flat = monthGrid('2026-12-31', 1).flat()
    expect(weekOf('2026-12-31', 1).every((d) => flat.includes(d))).toBe(true)
  })
})

describe('zones', () => {
  // Frankenstein Round 2 at 23:00 server time (UTC−2) is 01:00 UTC and 10:00 in Seoul.
  const round2 = item('2026-12-10T01:00:00Z', 42)

  it("files an occurrence under the reader's day", () => {
    expect([...bucket([round2], 'Etc/GMT+2').keys()]).toEqual(['2026-12-09'])
    expect([...bucket([round2], 'Asia/Seoul').keys()]).toEqual(['2026-12-10'])
  })

  it('sorts each day soonest first', () => {
    const later = item('2026-12-09T14:00:00Z')
    const sooner = item('2026-12-09T13:00:00Z')
    expect(bucket([later, sooner], 'UTC').get('2026-12-09')).toEqual([sooner, later])
  })

  it('finds where a day begins in a zone', () => {
    expect(startOfDay('2026-12-09', 'Asia/Seoul')).toBe('2026-12-08T15:00:00.000Z')
    expect(startOfDay('2026-12-09', 'Etc/GMT+2')).toBe('2026-12-09T02:00:00.000Z')
  })

  it('reads the wall clock in the zone', () => {
    expect(minuteOfDay(round2.starts_at, 'Etc/GMT+2')).toBe(23 * 60)
    expect(minuteOfDay(round2.starts_at, 'Asia/Seoul')).toBe(10 * 60)
  })

  it('says when an occurrence runs past midnight', () => {
    const lateRun = item('2026-12-10T01:30:00Z', 60)      // 23:30–00:30 ST
    expect(endsOn(lateRun, 'Etc/GMT+2')).toBe('2026-12-10')
    expect(endsOn(lateRun, 'Asia/Seoul')).toBe(null)
    expect(endsOn(round2, 'Etc/GMT+2')).toBe(null)
    // Ending on the stroke of midnight is not running into the next day.
    expect(endsOn(item('2026-12-09T23:00:00Z', 60), 'UTC')).toBe(null)
  })
})

describe('layoutDay', () => {
  const at = (hhmm, len = 60, id = 1) => item(`2026-12-09T${hhmm}:00Z`, len, id)

  it('gives lone items the whole width', () => {
    const [a, b] = layoutDay([at('10:00'), at('12:00')], 'UTC')
    expect([a.top, a.height, a.col, a.cols]).toEqual([600, 60, 0, 1])
    expect([b.col, b.cols]).toEqual([0, 1])
  })

  it('puts overlapping items side by side, and only those', () => {
    const boxes = layoutDay([at('10:00', 120), at('11:00'), at('11:30'), at('15:00')], 'UTC')
    expect(boxes.map((b) => [b.top, b.col, b.cols])).toEqual([
      [600, 0, 3], [660, 1, 3], [690, 2, 3], [900, 0, 1],
    ])
  })

  it('reuses a column once it is free', () => {
    const boxes = layoutDay([at('10:00', 120), at('10:30', 30), at('11:00', 30)], 'UTC')
    expect(boxes.map((b) => [b.top, b.col, b.cols])).toEqual([[600, 0, 2], [630, 1, 2], [660, 1, 2]])
  })

  it('keeps short items drawn taller than they last apart', () => {
    const two = [at('10:00', 10), at('10:15', 10)]
    expect(layoutDay(two, 'UTC').map((b) => b.cols)).toEqual([1, 1])
    expect(layoutDay(two, 'UTC', { minMinutes: 30 }).map((b) => [b.col, b.cols])).toEqual([[0, 2], [1, 2]])
  })

  it('cuts an item at midnight', () => {
    const [box] = layoutDay([at('23:00', 42)], 'Etc/GMT+2')
    expect([box.top, box.height, box.clipped]).toEqual([21 * 60, 42, false])
    const [late] = layoutDay([item('2026-12-10T01:00:00Z', 42)], 'Etc/GMT+2')
    expect([late.top, late.height, late.clipped]).toEqual([23 * 60, 42, false])
    const [over] = layoutDay([item('2026-12-09T23:30:00Z', 60)], 'UTC')
    expect([over.height, over.clipped]).toEqual([30, true])
  })
})

describe('colors', () => {
  const kind = (key, event_id) => ({ key, event_id })

  it('gives each event its own, in event-id order', () => {
    expect(assignColors([kind('b', 9), kind('a', 4)])).toEqual({ a: 0, b: 1 })
  })

  it('keeps the colors already given, and fills the gaps', () => {
    expect(assignColors([kind('a', 4), kind('c', 12)], { a: 1 })).toEqual({ a: 1, c: 0 })
  })

  it('reuses the color of an event no longer seen before sharing one', () => {
    const full = Object.fromEntries(PALETTE.map((_, i) => [`old${i}`, i]))
    const kinds = PALETTE.map((_, i) => kind(`old${i}`, i)).slice(1).concat(kind('new', 99))
    expect(assignColors(kinds, full).new).toBe(0)
    expect(assignColors(kinds, full).old0).toBeUndefined()
  })

  it('ignores a saved slot that is no color', () => {
    expect(assignColors([kind('a', 1)], { a: 42 })).toEqual({ a: 0 })
  })
})

describe('hourRange', () => {
  const box = (top, height) => ({ top, height })

  it('runs from an hour before the first to an hour after the last', () => {
    expect(hourRange([box(10 * 60, 42), box(22 * 60, 42)])).toEqual([9, 24])
    expect(hourRange([box(13 * 60 + 34, 60)], { also: [13 * 60 + 49] })).toEqual([12, 18])
  })

  it('is at least six hours, even against the end of the day', () => {
    expect(hourRange([box(23 * 60, 42)])).toEqual([18, 24])
    expect(hourRange([box(0, 30)])).toEqual([0, 6])
  })

  it('shows the working day when there is nothing', () => {
    expect(hourRange([])).toEqual([8, 20])
  })
})

describe('the address', () => {
  it('reads the view and date, falling back to the saved view', () => {
    expect(readView('?view=week&date=2026-12-09', 'day')).toEqual({ view: 'week', date: '2026-12-09' })
    expect(readView('?date=nonsense', 'day')).toEqual({ view: 'day', date: null })
    expect(readView('', null)).toEqual({ view: 'week', date: null })
    expect(readView('?view=year', 'list').view).toBe('list')
  })

  it('writes them in and leaves the rest', () => {
    expect(writeView('?lang=ko', { view: 'day', date: '2026-12-09' })).toBe('?lang=ko&view=day&date=2026-12-09')
    expect(writeView('?view=day&date=2026-12-09', { view: 'month', date: null })).toBe('?view=month')
  })
})

describe('assignColors from the server', () => {
  it('uses the color the server numbered, the same for every reader', () => {
    const kinds = [{ key: 'a', event_id: 1, color: 0 }, { key: 'b', event_id: 10, color: 9 }]
    expect(assignColors(kinds, { a: 5 })).toEqual({ a: 0, b: 1 })
  })
})

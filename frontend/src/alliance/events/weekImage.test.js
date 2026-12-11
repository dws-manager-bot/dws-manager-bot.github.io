import { describe, expect, it } from 'vitest'
import { formatAt } from '../../lib/clock.js'
import { translator } from '../../i18n/translate.js'
import { english } from '../../i18n/catalogs.js'
import { bucket, weekOf } from './calendar.js'
import {
  SIZE, ellipsize, imageName, layoutWeek, rangeText, shareZones, timeWriter, weekArt, weekModel, whenText, wrapText,
} from './weekImage.js'

const ST = 'Etc/GMT+2'
const timeIn = (zone, clock = '24', locale = 'en') => (instant, options) =>
  formatAt(instant, { timeZone: zone, ...options }, { locale, clock })

const item = (over) => ({
  event_id: 1, key: 'core-embers', name: 'Core Embers', starts_at: '2026-12-09T14:00:00Z',
  duration_minutes: 60, moved: false, note: null, ...over,
})

// One character, one unit: easy to reason about widths.
const mono = (text) => Array.from(text).length

describe('whenText', () => {
  it('writes start and end on the reader’s clock, in their zone', () => {
    expect(whenText(item(), ST, timeIn(ST))).toBe('12:00 – 13:00')
    expect(whenText(item(), 'Asia/Seoul', timeIn('Asia/Seoul'))).toBe('23:00 – 00:00')
    expect(whenText(item(), ST, timeIn(ST, '12'))).toMatch(/^12:00\sPM – 1:00\sPM$/u)
  })

  it('names the end’s weekday when it runs into another day', () => {
    const late = item({ starts_at: '2026-12-13T00:30:00Z', duration_minutes: 120 }) // Sat 22:30 ST
    expect(whenText(late, ST, timeIn(ST))).toBe('22:30 – Sun 00:30')
  })

  it('does not call an event ending at midnight a second day', () => {
    const toMidnight = item({ starts_at: '2026-12-12T00:00:00Z', duration_minutes: 120 }) // 22:00–24:00 ST
    expect(whenText(toMidnight, ST, timeIn(ST))).toBe('22:00 – 00:00')
  })

  it('gives only the start for an event with no length', () => {
    expect(whenText(item({ duration_minutes: 0 }), ST, timeIn(ST))).toBe('12:00')
  })
})

describe('the week', () => {
  const dates = weekOf('2026-12-09', 1)

  it('is named for its Monday', () => {
    expect(dates[0]).toBe('2026-12-07')
    expect(imageName(dates)).toBe('pou-events-2026-12-07.png')
    expect(imageName(dates, 'ko')).toBe('pou-events-2026-12-07-ko.png')
  })

  it('is written with its year', () => {
    expect(rangeText(dates, 'en')).toMatch(/Dec 7\s?–\s?13, 2026/u)
  })

  const items = [
    item(),
    item({ event_id: 2, key: 'temple-strife', name: 'Temple Strife', starts_at: '2026-12-12T14:00:00Z', duration_minutes: 120, moved: true, note: 'Maintenance' }),
    item({ event_id: 3, key: 'frankenstein-round1', name: 'Frankenstein Round 1', starts_at: '2026-12-11T13:00:00Z', duration_minutes: 42 }),
  ]
  const t = translator({ lang: 'en', locale: 'en', messages: english, fallback: english })
  const model = weekModel({
    dates, days: bucket(items, ST), zone: ST, locale: 'en', t, time: timeIn(ST), color: () => '#60a5fa', zoneName: 'Server time (UTC−2)',
  })

  it('has all seven days, the empty ones too', () => {
    expect(model.days.map((d) => d.day)).toEqual(dates)
    expect(model.days.map((d) => d.items.length)).toEqual([0, 0, 1, 0, 1, 1, 0])
    expect(model.days[0]).toMatchObject({ weekday: 'MON', date: '7', month: 'Dec', weekend: false })
    expect(model.days[6]).toMatchObject({ weekday: 'SUN', date: '13', weekend: true })
  })

  it('says what the page says', () => {
    expect(model.title).toBe('Weekly Events')
    expect(model.zoneLine).toBe('Times in Server time (UTC−2).')
    expect(model.none).toBe('No events')
    const temple = model.days[5].items[0]
    expect(temple).toMatchObject({ name: 'Temple Strife', when: '12:00 – 14:00', note: 'Moved · Maintenance', art: null })
    expect(model.days[2].items[0].art.id).toBe('core-embers')
  })

  it('lists the art once each, in the order it appears', () => {
    expect(weekArt(model).map((a) => a.id)).toEqual(['core-embers', 'frankenstein'])
  })
})

describe('wrapText', () => {
  it('keeps a name that fits on one line', () => {
    expect(wrapText('Core Embers', 20, mono)).toEqual(['Core Embers'])
  })

  it('breaks between words', () => {
    expect(wrapText('BlackGold Battlefield Team A', 16, mono, { maxLines: 3 })).toEqual(['BlackGold', 'Battlefield Team', 'A'])
    expect(wrapText('BlackGold Battlefield Team A', 16, mono)).toEqual(['BlackGold', 'Battlefield Tea…'])
  })

  it('breaks a word only when it alone is too wide', () => {
    expect(wrapText('Supercalifragilistic', 8, mono, { maxLines: 3 })).toEqual(['Supercal', 'ifragili', 'stic'])
  })

  it('breaks text without spaces, as Chinese and Japanese are written', () => {
    const lines = wrapText('黑金战场A队报名开始', 5, mono, { locale: 'zh-Hans' })
    expect(lines).toHaveLength(2)
    lines.forEach((line) => expect(mono(line)).toBeLessThanOrEqual(5))
  })

  it('cuts the last line with an ellipsis', () => {
    const lines = wrapText('one two three four five six', 9, mono)
    expect(lines).toEqual(['one two', 'three fo…'])
  })

  it('ellipsizes only what does not fit', () => {
    expect(ellipsize('short', 10, mono)).toBe('short')
    expect(ellipsize('much too long', 6, mono)).toBe('much…')
  })
})

describe('layoutWeek', () => {
  const day = (n, items = 0) => ({
    day: `2026-12-${String(7 + n).padStart(2, '0')}`, weekday: 'MON', date: '7', month: 'Dec', weekend: false,
    items: Array.from({ length: items }, (_, i) => ({ id: `${n}-${i}`, name: `Event ${i}`, color: '#fff', when: '12:00 – 13:00', note: '', art: null })),
  })
  const model = (counts) => ({ dir: 'ltr', days: counts.map((c, i) => day(i, c)) })
  const measure = (text) => mono(text) * 18

  it('keeps an empty day short, and a day with events at least a card tall', () => {
    const lay = layoutWeek(model([0, 1, 0, 0, 0, 0, 0]), measure)
    expect(lay.compact).toBe(false)
    expect(lay.days[0].h).toBe(SIZE.emptyH)
    expect(lay.days[1].h).toBeGreaterThanOrEqual(SIZE.minCard)
    expect(lay.days[1].y).toBe(lay.days[0].y + SIZE.emptyH + SIZE.gap)
  })

  it('stacks each day’s rows inside its card', () => {
    const lay = layoutWeek(model([3, 0, 0, 0, 0, 0, 0]), measure)
    const { rows, h } = lay.days[0]
    expect(rows.map((r) => r.y)).toEqual([0, rows[0].h, rows[0].h + rows[1].h])
    expect(rows.reduce((sum, r) => sum + r.h, 0)).toBe(h)
  })

  it('goes to one line a row when the week would be too tall', () => {
    const busy = model([8, 8, 8, 8, 8, 8, 8])
    const lay = layoutWeek(busy, measure)
    expect(lay.compact).toBe(true)
    expect(lay.days[0].rows[0].lines).toHaveLength(1)
    expect(lay.height).toBeLessThan(layoutWeek(busy, measure, { maxHeight: Infinity }).height)
  })
})

describe('the sheet’s options', () => {
  const dates = weekOf('2026-12-09', 1)
  const t = translator({ lang: 'en', locale: 'en', messages: english, fallback: english })
  const build = (items, over = {}) => weekModel({
    dates, days: bucket(items, ST), zone: ST, locale: 'en', t, time: timeIn(ST), color: () => '#fff', zoneName: 'ST', ...over,
  })

  it('offers server time and the reader’s own zone, as the header toggle does', () => {
    expect(shareZones(ST, 'Asia/Seoul')).toEqual([ST, 'Asia/Seoul'])
    // A page already in another zone offers that one.
    expect(shareZones('Europe/Paris', 'Asia/Seoul')).toEqual([ST, 'Europe/Paris'])
    // A device on UTC−2: both are server time, and both are still offered.
    expect(shareZones(ST, ST)).toEqual([ST, ST])
  })

  it('writes times in the picture’s own zone, locale and clock', () => {
    const seoul12 = timeWriter({ zone: 'Asia/Seoul', locale: 'en', clock: '12' })
    expect(whenText(item(), 'Asia/Seoul', seoul12)).toMatch(/^11:00\sPM – 12:00\sAM$/u)
    const ko = timeWriter({ zone: ST, locale: 'ko', clock: '24' })
    expect(whenText(item(), ST, ko)).toBe('12:00 – 13:00')
  })

  it('cuts the days at the picture zone’s midnights', () => {
    const late = item({ starts_at: '2026-12-09T23:30:00Z' }) // Wed 21:30 ST, Thu 08:30 Seoul
    const st = build([late])
    const seoul = build([late], { days: bucket([late], 'Asia/Seoul'), zone: 'Asia/Seoul' })
    expect(st.days.findIndex((d) => d.items.length)).toBe(2)
    expect(seoul.days.findIndex((d) => d.items.length)).toBe(3)
  })

  it('leaves out the empty days when asked', () => {
    const model = build([item()], { showEmpty: false })
    expect(model.days.map((d) => d.day)).toEqual(['2026-12-09'])
    expect(build([item()]).days).toHaveLength(7)
  })

  it('says the week is empty instead of drawing nothing', () => {
    const model = build([], { showEmpty: false })
    expect(model.days).toEqual([])
    expect(model.weekNone).toBe('No events this week')
    const lay = layoutWeek(model, mono)
    expect(lay.days).toHaveLength(1)
    expect(lay.days[0]).toMatchObject({ whole: true, empty: true, h: SIZE.weekNoneH })
  })
})

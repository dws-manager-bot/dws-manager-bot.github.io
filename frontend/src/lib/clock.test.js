import { afterEach, describe, it, expect } from 'vitest'
import {
  DEFAULT_CLOCK, applyClock, clockOptions, currentClock, formatAt, formatWall, joinTime, splitTime,
} from './clock.js'
import { fmtServerTime } from './servertime.js'
import { fillTokens } from './discordtime.js'

// 13:05 and 00:05 UTC on 1 Jan 2026.
const AFTERNOON = Date.UTC(2026, 0, 1, 13, 5)
const MIDNIGHT = Date.UTC(2026, 0, 1, 0, 5)
const NOON = Date.UTC(2026, 0, 1, 12, 5)
const HM = { timeZone: 'UTC', hour: '2-digit', minute: '2-digit' }

afterEach(() => applyClock(DEFAULT_CLOCK))

describe('the clock', () => {
  it('is 24-hour until someone picks otherwise', () => {
    expect(DEFAULT_CLOCK).toBe('24')
    expect(currentClock()).toBe('24')
  })

  it('ignores anything that is not a clock', () => {
    applyClock('13')
    expect(currentClock()).toBe('24')
    applyClock('12')
    expect(currentClock()).toBe('12')
  })
})

describe('clockOptions', () => {
  it('leaves options without an hour alone', () => {
    const o = { weekday: 'short', day: 'numeric' }
    expect(clockOptions(o, '12')).toBe(o)
  })

  it('sets the hour cycle and drops hour12, which would override it', () => {
    expect(clockOptions({ hour: 'numeric', minute: '2-digit', hour12: false }, '24'))
      .toEqual({ hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
    expect(clockOptions({ hour: '2-digit', minute: '2-digit', hour12: false }, '12'))
      .toEqual({ hour: 'numeric', minute: '2-digit', hourCycle: 'h12' })
  })

  it('applies to timeStyle too', () => {
    expect(clockOptions({ dateStyle: 'medium', timeStyle: 'short' }, '12').hourCycle).toBe('h12')
  })
})

describe('formatAt', () => {
  /* [locale, 24-hour afternoon, 12-hour afternoon, 12-hour 00:05] */
  const CASES = [
    ['en', '13:05', '1:05 PM', '12:05 AM'],
    ['ko', '13:05', '오후 1:05', '오전 12:05'],
    ['ja', '13:05', '午後1:05', '午前12:05'],
    ['zh-Hans', '13:05', '下午1:05', '上午12:05'],
    ['zh-Hant', '13:05', '下午1:05', '上午12:05'],
    ['th', '13:05', '1:05 หลังเที่ยง', '12:05 ก่อนเที่ยง'],
    ['ar', '13:05', '1:05 م', '12:05 ص'],
  ]
  // Intl's spaces vary (narrow no-break before AM/PM); compare on plain ones.
  const plain = (s) => s.replace(/[  ‏؜]/g, (c) => (c === '‏' || c === '؜' ? '' : ' '))

  it.each(CASES)('%s writes the hour each way', (locale, h24, h12, midnight12) => {
    // Arabic digits are the locale's own choice; ask for Latin ones to compare.
    const loc = locale === 'ar' ? 'ar-u-nu-latn' : locale
    expect(plain(formatAt(AFTERNOON, HM, { locale: loc, clock: '24' }))).toBe(h24)
    // The AM/PM word comes from the engine's locale data, and older data writes
    // plain "PM" where newer writes "오후" (Node 20 in CI against a newer Mac).
    // Either is a 12-hour clock: accept the word this engine knows, or the one listed.
    const ownWord = (instant) => plain(new Intl.DateTimeFormat(loc, { ...HM, hour: 'numeric', hourCycle: 'h12' }).format(instant))
    expect([h12, ownWord(AFTERNOON)]).toContain(plain(formatAt(AFTERNOON, HM, { locale: loc, clock: '12' })))
    expect([midnight12, ownWord(MIDNIGHT)]).toContain(plain(formatAt(MIDNIGHT, HM, { locale: loc, clock: '12' })))
    expect(plain(formatAt(AFTERNOON, HM, { locale: loc, clock: '12' }))).toMatch(/(^|\D)1:05(\D|$)/)
    expect(plain(formatAt(MIDNIGHT, HM, { locale: loc, clock: '12' }))).toMatch(/(^|\D)12:05(\D|$)/)
  })

  it('writes midnight as 00, never 24, on a 24-hour clock', () => {
    for (const locale of ['en', 'ko', 'ja', 'de', 'zh-Hans', 'th']) {
      expect(formatAt(MIDNIGHT, { ...HM, hour12: false }, { locale, clock: '24' })).toBe('00:05')
    }
  })

  it('writes noon as 12 PM on a 12-hour clock', () => {
    expect(plain(formatAt(NOON, HM, { locale: 'en', clock: '12' }))).toBe('12:05 PM')
  })

  it('follows the clock picked when none is named', () => {
    expect(formatAt(AFTERNOON, HM, { locale: 'en' })).toBe('13:05')
    applyClock('12')
    expect(plain(formatAt(AFTERNOON, HM, { locale: 'en' }))).toBe('1:05 PM')
  })

  it('is empty for nothing or a bad date', () => {
    expect(formatAt(null, HM)).toBe('')
    expect(formatAt('not a date', HM)).toBe('')
  })
})

describe('formatWall', () => {
  it('writes an HH:MM on either clock', () => {
    expect(formatWall('20:30', { locale: 'en', clock: '24' })).toBe('20:30')
    expect(formatWall('20:30', { locale: 'en', clock: '12' }).replace(/\s/g, ' ')).toBe('8:30 PM')
    expect(formatWall('00:00', { locale: 'en', clock: '12' }).replace(/\s/g, ' ')).toBe('12:00 AM')
  })

  it('returns what is not a time as it came', () => {
    expect(formatWall('', { locale: 'en' })).toBe('')
    expect(formatWall('25:00', { locale: 'en' })).toBe('25:00')
    expect(formatWall(undefined, { locale: 'en' })).toBe('')
  })
})

describe('the time input halves', () => {
  it('reads HH:MM on a 24-hour clock as it is', () => {
    expect(splitTime('00:05', '24')).toEqual({ hour: 0, minute: 5, period: null })
    expect(splitTime('23:59', '24')).toEqual({ hour: 23, minute: 59, period: null })
    expect(joinTime({ hour: 0, minute: 5 }, '24')).toBe('00:05')
    expect(joinTime({ hour: 9, minute: 0 }, '24')).toBe('09:00')
  })

  it('maps 00:xx to 12 AM and 12:xx to 12 PM', () => {
    expect(splitTime('00:30', '12')).toEqual({ hour: 12, minute: 30, period: 'AM' })
    expect(splitTime('12:30', '12')).toEqual({ hour: 12, minute: 30, period: 'PM' })
    expect(splitTime('13:05', '12')).toEqual({ hour: 1, minute: 5, period: 'PM' })
    expect(splitTime('11:59', '12')).toEqual({ hour: 11, minute: 59, period: 'AM' })
    expect(joinTime({ hour: 12, minute: 30, period: 'AM' }, '12')).toBe('00:30')
    expect(joinTime({ hour: 12, minute: 30, period: 'PM' }, '12')).toBe('12:30')
    expect(joinTime({ hour: 1, minute: 5, period: 'PM' }, '12')).toBe('13:05')
    expect(joinTime({ hour: 11, minute: 59, period: 'AM' }, '12')).toBe('11:59')
  })

  it('round-trips every minute of the day on both clocks', () => {
    for (let h = 0; h < 24; h += 1) {
      for (let m = 0; m < 60; m += 1) {
        const hhmm = `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
        expect(joinTime(splitTime(hhmm, '12'), '12')).toBe(hhmm)
        expect(joinTime(splitTime(hhmm, '24'), '24')).toBe(hhmm)
      }
    }
  })

  it('refuses what is not a time', () => {
    expect(splitTime('', '24')).toBeNull()
    expect(splitTime('24:00', '24')).toBeNull()
    expect(splitTime('9am', '12')).toBeNull()
    expect(joinTime({ hour: 0, minute: 0, period: 'AM' }, '12')).toBe('')
    expect(joinTime({ hour: 13, minute: 0, period: 'PM' }, '12')).toBe('')
    expect(joinTime({ hour: 24, minute: 0 }, '24')).toBe('')
    expect(joinTime({ hour: 1, minute: 60 }, '24')).toBe('')
  })
})

describe('text the bot posts', () => {
  it('keeps {st} 24-hour, as the bot writes it, on any clock', () => {
    applyClock('12')
    const at = new Date(Date.UTC(2026, 0, 1, 15, 30)).toISOString()   // 13:30 ST
    expect(fillTokens('Starts {st}', at)).toBe('Starts 13:30 ST')
    expect(fmtServerTime(at)).toMatch(/1:30\s?PM ST$/)
  })
})

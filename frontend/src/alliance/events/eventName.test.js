import { describe, expect, it } from 'vitest'
import { eventName, namesOf } from './eventName.js'
import { weekModel } from './weekImage.js'

const embers = {
  key: 'core-embers',
  name: 'Core Embers',
  name_i18n: { ko: '코어 엠버', ar: 'جمرات النواة', 'zh-Hant': '核心餘燼' },
}

describe('eventName', () => {
  it('gives the translation for the language', () => {
    expect(eventName(embers, 'ko')).toBe('코어 엠버')
    expect(eventName(embers, 'ar')).toBe('جمرات النواة')
    expect(eventName(embers, 'zh-Hant')).toBe('核心餘燼')
  })

  it('falls back to English where there is none', () => {
    expect(eventName(embers, 'en')).toBe('Core Embers')
    expect(eventName(embers, 'ja')).toBe('Core Embers')
    expect(eventName(embers, undefined)).toBe('Core Embers')
    // zh-Hans is its own language, not a stand-in for zh-Hant.
    expect(eventName(embers, 'zh-Hans')).toBe('Core Embers')
  })

  it('takes an event with no translations, or a blank one', () => {
    expect(eventName({ name: 'Alliance Duel' }, 'ko')).toBe('Alliance Duel')
    expect(eventName({ name: 'Alliance Duel', name_i18n: null }, 'ko')).toBe('Alliance Duel')
    expect(eventName({ name: 'Alliance Duel', name_i18n: { ko: '  ' } }, 'ko')).toBe('Alliance Duel')
    expect(eventName({ name: 'Alliance Duel', name_i18n: { ko: 5 } }, 'ko')).toBe('Alliance Duel')
  })

  it('is empty for nothing', () => {
    expect(eventName(null, 'ko')).toBe('')
    expect(eventName({}, 'ko')).toBe('')
  })
})

describe('the week picture', () => {
  const day = '2026-12-14'
  const item = { ...embers, event_id: 1, starts_at: '2026-12-14T14:00:00Z', duration_minutes: 30 }
  const model = (lang) => weekModel({
    dates: [day],
    days: new Map([[day, [item]]]),
    zone: 'Etc/GMT+2',
    locale: 'en',
    lang,
    t: (k) => k,
    time: () => '12:00',
    color: () => '#fff',
    zoneName: 'ST',
  })

  it("names events in the picture's language", () => {
    expect(model('ko').days[0].items[0].name).toBe('코어 엠버')
    expect(model('ar').days[0].items[0].name).toBe('جمرات النواة')
    expect(model('en').days[0].items[0].name).toBe('Core Embers')
    expect(model(undefined).days[0].items[0].name).toBe('Core Embers')
  })

  it('keeps the art, which goes by the English name', () => {
    expect(model('ko').days[0].items[0].art?.id).toBe('core-embers')
    expect(model('ar').days[0].items[0].art?.id).toBe('core-embers')
  })
})

describe('namesOf, what the admin form sends', () => {
  it('trims and leaves the blank ones out', () => {
    expect(namesOf({ ko: ' 코어 엠버 ', ja: '', ar: '   ', de: null })).toEqual({ ko: '코어 엠버' })
  })

  it('is null when nothing is left', () => {
    expect(namesOf({})).toBeNull()
    expect(namesOf(null)).toBeNull()
    expect(namesOf(undefined)).toBeNull()
    expect(namesOf({ ko: '', ja: ' ' })).toBeNull()
  })
})

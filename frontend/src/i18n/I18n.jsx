/*
 * The reader's language, time zone and clock, for every alliance page: `t` for
 * its words, `number` and `time` for values written the reader's way and in
 * the reader's zone, and `setLanguage` / `setZone` / `setClock` for the
 * picker. The clock (24- or 12-hour) is site-wide: `time` applies it, and
 * admin pages read it through lib/clock.js. Without a provider (as in the
 * probe and in tests) a page is in English, in UTC, on a 24-hour clock.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { SERVER_ZONE, isZone } from '../lib/zones.js'
import { DEFAULT_CLOCK, applyClock, currentClock, formatAt, isClock, saveClock } from '../lib/clock.js'
import { english, loadMessages, saveLanguage, saveLocalZone, saveZone, savedLanguage, savedZone } from './catalogs.js'
import { fromTag, pickLanguage } from './detect.js'
import { languageOf } from './languages.js'
import { translator } from './translate.js'

function build(code, messages, zone, clock = DEFAULT_CLOCK) {
  const { code: lang, locale, dir = 'ltr' } = languageOf(code)
  const t = translator({ lang, locale, messages, fallback: english })
  return {
    lang,
    locale,
    dir,
    t,
    zone,
    clock,
    hour12: clock === '12',
    number: (n, options) => new Intl.NumberFormat(locale, options).format(n),
    /* An hour in `options` is written on the reader's clock. */
    time: (instant, options) => formatAt(instant, { timeZone: zone, ...options }, { locale, clock }),
  }
}

const I18nContext = createContext({
  ...build('en', english, 'UTC', currentClock()),
  setLanguage: () => {},
  setZone: () => {},
  setClock: () => {},
})

/** The language the page opens in; a link that names one is kept like a choice. */
export function startingLanguage({
  search = window.location.search,
  device = navigator.languages ?? [navigator.language],
} = {}) {
  const query = new URLSearchParams(search).get('lang')
  const lang = pickLanguage({ query, saved: savedLanguage(), device })
  if (fromTag(query)) saveLanguage(lang)
  return lang
}

/** The zone the page opens in: the member's own pick, else game server time
 *  (the R5's call, 2026-12-09: the alliance plans in ST, so that is what a
 *  member sees until they choose otherwise in the picker). */
export function startingZone() {
  const saved = savedZone()
  return saved && isZone(saved) ? saved : SERVER_ZONE
}

export function I18nProvider({ children }) {
  const [prefs, setPrefs] = useState(() => ({ code: 'en', messages: english, zone: startingZone(), clock: currentClock() }))
  const latest = useRef('en')

  const setLanguage = useCallback(async (code) => {
    latest.current = code
    const messages = await loadMessages(code)
    // A slow catalog must not overwrite a language picked after it.
    if (latest.current !== code) return
    setPrefs((p) => ({ ...p, code, messages }))
    saveLanguage(code)
  }, [])

  const setZone = useCallback((zone) => {
    if (!isZone(zone)) return
    setPrefs((p) => ({ ...p, zone }))
    saveZone(zone)
    if (zone !== SERVER_ZONE) saveLocalZone(zone)
  }, [])

  const setClock = useCallback((clock) => {
    if (!isClock(clock)) return
    applyClock(clock)
    saveClock(clock)
    setPrefs((p) => ({ ...p, clock }))
  }, [])

  // English shows while the reader's own language is fetched.
  useEffect(() => {
    const first = startingLanguage()
    if (first !== 'en') setLanguage(first)
  }, [setLanguage])

  const value = useMemo(
    () => ({ ...build(prefs.code, prefs.messages, prefs.zone, prefs.clock), setLanguage, setZone, setClock }),
    [prefs, setLanguage, setZone, setClock],
  )
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

export const useI18n = () => useContext(I18nContext)

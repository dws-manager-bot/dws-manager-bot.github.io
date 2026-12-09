import { afterEach, describe, expect, it } from 'vitest'
import { startingZone } from './I18n.jsx'
import { SERVER_ZONE } from '../lib/zones.js'

const store = (zone) => {
  globalThis.localStorage = {
    getItem: (k) => (k === 'pou.zone' ? zone : null),
    setItem: () => {},
  }
}

describe('startingZone', () => {
  afterEach(() => { delete globalThis.localStorage })

  it('opens in game server time when the member has not picked a zone', () => {
    store(null)
    expect(startingZone()).toBe(SERVER_ZONE)
  })

  it('keeps a zone the member picked', () => {
    store('Asia/Seoul')
    expect(startingZone()).toBe('Asia/Seoul')
  })

  it('falls back to server time when the saved zone is not a zone', () => {
    store('Mars/Olympus')
    expect(startingZone()).toBe(SERVER_ZONE)
  })
})

import { localZone, shortZone } from '../components/Prefs.jsx'

describe('zone toggle', () => {
  it('offers the member\'s last own zone, else the device zone', () => {
    expect(localZone({ saved: 'Asia/Manila', detected: 'Asia/Seoul' })).toBe('Asia/Manila')
    expect(localZone({ saved: null, detected: 'Asia/Seoul' })).toBe('Asia/Seoul')
    expect(localZone({ saved: SERVER_ZONE, detected: 'Asia/Seoul' })).toBe('Asia/Seoul')
    expect(localZone({ saved: 'Nope/Zone', detected: 'Europe/Paris' })).toBe('Europe/Paris')
  })

  it('labels a zone by its short offset', () => {
    expect(shortZone('Asia/Seoul', 'en', new Date('2026-12-09T00:00:00Z'))).toBe('GMT+9')
  })
})

import { describe, it, expect } from 'vitest'
import { artFor } from './art.js'

const id = (key, name = '') => artFor({ key, name })?.id ?? null

describe('artFor', () => {
  it('matches by key', () => {
    expect(id('frankenstein-round1')).toBe('frankenstein')
    expect(id('frankenstein-round2')).toBe('frankenstein')
    expect(id('frankenstein')).toBe('frankenstein')
    expect(id('core-embers')).toBe('core-embers')
    expect(id('capital-clash')).toBe('capital-clash')
    expect(id('blackgold-battlefield-team-a')).toBe('blackgold')
    expect(id('blackgold-battlefield-team-b')).toBe('blackgold')
  })

  it('falls back to the name the admins typed', () => {
    expect(id('fr1', 'Frankenstein Round 1')).toBe('frankenstein')
    expect(id('embers', 'Core Embers')).toBe('core-embers')
    expect(id('cc', 'Capital Clash (S6)')).toBe('capital-clash')
    expect(id('bg-a', 'BlackGold Battlefield Team A')).toBe('blackgold')
    expect(id('bg-b', 'Black Gold Battlefield')).toBe('blackgold')
    expect(id('sat', 'BGB Team B')).toBe('blackgold')
  })

  it('leaves everything else plain', () => {
    expect(id('temple-strife', 'Temple Strife')).toBe(null)
    expect(id('kill-day', 'Kill Day')).toBe(null)
    expect(id('bgbonus', 'Big Bonus')).toBe(null)
    expect(artFor(null)).toBe(null)
  })
})

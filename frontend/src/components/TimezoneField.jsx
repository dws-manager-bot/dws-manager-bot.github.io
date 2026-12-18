/**
 * Which clock a schedule is read against.
 *
 * A plain select of the three zones that matter, with "Other…" for any IANA
 * zone typed by hand (the API accepts any and rejects the rest by name). It
 * used to be a free-text input with a <datalist>, but browsers filter a
 * datalist by the text already in the box: holding "Asia/Seoul", the list
 * showed only Asia/Seoul, and reaching server time meant erasing it first.
 *
 * Etc/GMT+2 inverts the sign, as the Etc zones do: it is UTC−2, which is game
 * server time, and it has no daylight saving — matching the game.
 */
import { useState } from 'react'
import { zoneLabel } from '../lib/tz.js'

const PRESETS = [
  ['Asia/Seoul', 'Korea (Asia/Seoul)'],
  ['Etc/GMT+2', 'Game server time (Etc/GMT+2)'],
  ['UTC', 'UTC'],
]
const OTHER = '__other'

export default function TimezoneField({ value, onChange, label = 'Times are in' }) {
  const offset = zoneLabel(value)
  const preset = PRESETS.some(([z]) => z === value)
  // "Other…" picked while the value is still a preset: keep the text box open.
  const [typing, setTyping] = useState(false)
  const custom = typing || (Boolean(value) && !preset)

  return (
    <label>
      {label}
      <select
        value={custom ? OTHER : value ?? ''}
        onChange={(e) => {
          if (e.target.value === OTHER) setTyping(true)
          else { setTyping(false); onChange(e.target.value) }
        }}
      >
        {!value && !custom && <option value="" disabled>Choose a timezone</option>}
        {PRESETS.map(([z, name]) => <option key={z} value={z}>{name}</option>)}
        <option value={OTHER}>Other…</option>
      </select>
      {custom && (
        <input
          value={value ?? ''}
          onChange={(e) => onChange(e.target.value)}
          onFocus={(e) => e.target.select()}
          placeholder="e.g. Europe/Berlin"
          aria-label="IANA timezone"
          autoFocus={typing}
        />
      )}
      <small className="muted">
        {offset && `${offset} · `}every time on this form is read against it.
        {' '}Etc/GMT+2 is server time — 00:00 ST is 11:00 KST.
      </small>
    </label>
  )
}

import { useI18n } from '../i18n/I18n.jsx'
import { joinTime, splitTime } from '../lib/clock.js'

/**
 * A time of day, on the reader's clock: hour and minute on a 24-hour clock,
 * hour, minute and AM/PM on a 12-hour one.
 *
 * It replaces `<input type="time">`, which shows AM/PM whenever the browser's
 * locale says so and has no attribute to stop it. The value in and out is
 * always "HH:MM", 24-hour, exactly what the native input gave, so the forms
 * and the API never see the difference.
 *
 * Native selects: each has the phone's own wheel, takes typed digits on a
 * keyboard ("2", "0" lands on 20) and is labelled for a screen reader.
 */

const pad = (n) => String(n).padStart(2, '0')
const HOURS_24 = Array.from({ length: 24 }, (_, h) => h)
const HOURS_12 = [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
const MINUTES = Array.from({ length: 60 }, (_, m) => m)

export default function TimeInput({ value, onChange, label = 'Time', disabled = false, className = '' }) {
  const { clock } = useI18n()
  const twelve = clock === '12'
  const parts = splitTime(value, clock)
  // Nothing chosen yet: the first pick fills the rest in (minute :00, AM).
  const current = parts ?? { hour: null, minute: null, period: twelve ? 'AM' : null }

  const change = (patch) => {
    const next = { ...current, ...patch }
    if (next.hour === null) next.hour = twelve ? 12 : 0
    if (next.minute === null) next.minute = 0
    const hhmm = joinTime(next, clock)
    if (hhmm) onChange(hhmm)
  }

  return (
    <span className={`time-input ${className}`.trim()} role="group" aria-label={label}>
      <select
        aria-label={`${label}, hour`}
        value={current.hour ?? ''}
        disabled={disabled}
        onChange={(e) => change({ hour: Number(e.target.value) })}
      >
        {current.hour === null && <option value="">--</option>}
        {(twelve ? HOURS_12 : HOURS_24).map((h) => (
          <option key={h} value={h}>{twelve ? h : pad(h)}</option>
        ))}
      </select>
      <span className="time-input-sep" aria-hidden="true">:</span>
      <select
        aria-label={`${label}, minute`}
        value={current.minute ?? ''}
        disabled={disabled}
        onChange={(e) => change({ minute: Number(e.target.value) })}
      >
        {current.minute === null && <option value="">--</option>}
        {MINUTES.map((m) => (
          <option key={m} value={m}>{pad(m)}</option>
        ))}
      </select>
      {twelve && (
        <select
          aria-label={`${label}, AM or PM`}
          value={current.period}
          disabled={disabled}
          onChange={(e) => change({ period: e.target.value })}
        >
          <option value="AM">AM</option>
          <option value="PM">PM</option>
        </select>
      )}
    </span>
  )
}

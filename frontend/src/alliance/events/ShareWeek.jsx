/*
 * The week as a picture: a sheet with the preview, a row of options above it,
 * and the buttons to save it or hand it to another app. On a phone, Share is
 * how it reaches the gallery or the game; it is offered only where the
 * browser can share a file.
 *
 * The options start as the page is (its language, zone and clock) and change
 * only the picture, never the page: an R5 reading in Korean can post the week
 * in English. A picture in another language loads that language's words the
 * way the site does; one in another zone asks for that zone's week, so the
 * days are cut at that zone's midnights, as the week view would cut them.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { english, loadMessages } from '../../i18n/catalogs.js'
import { LANGUAGES, languageOf } from '../../i18n/languages.js'
import { translator } from '../../i18n/translate.js'
import { CLOCKS } from '../../lib/clock.js'
import { save } from '../../lib/files.js'
import { SERVER_ZONE, zoneLabel } from '../../lib/zones.js'
import { bucket } from './calendar.js'
import { drawWeek, toPng } from './drawWeek.js'
import { imageName, shareZones, timeWriter, weekModel } from './weekImage.js'

const canShareFile = (file) => {
  try {
    return Boolean(navigator.canShare?.({ files: [file] }))
  } catch {
    return false
  }
}

/** Buttons side by side, one pressed: the site's segmented control. */
function Seg({ label, id, options, value, onChange }) {
  return (
    <div className="evs-field">
      <span className="evs-label" id={id}>{label}</span>
      <div className="evs-seg" role="group" aria-labelledby={id}>
        {options.map((o) => (
          <button
            key={o.value}
            type="button"
            className={value === o.value ? 'on' : undefined}
            aria-pressed={value === o.value}
            title={o.title}
            onClick={() => onChange(o.value)}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  )
}

/**
 * `items` are the page's, the reader's hidden events already left out, read
 * in `pageZone`; `fetchWeek(zone)` asks for the week in another zone and
 * `shown(list)` leaves the hidden ones out of what it brings.
 */
export default function ShareWeek({
  dates, items, pageZone, localZone, fetchWeek, shown, color, lang, clock, hiddenNote, t, onClose,
}) {
  const dialog = useRef(null)
  // `where` rather than the zone itself: the two choices can be the same zone.
  const [server, local] = shareZones(pageZone, localZone)
  const [opts, setOpts] = useState({ lang, where: pageZone === SERVER_ZONE ? 'server' : 'local', clock, empty: true })
  const set = (key) => (value) => setOpts((o) => ({ ...o, [key]: value }))
  const zone = opts.where === 'server' ? server : local

  useEffect(() => {
    const el = dialog.current
    if (el && !el.open) {
      if (el.showModal) el.showModal()
      else el.setAttribute('open', '')
    }
  }, [])

  /* The picture's own language: English is in the bundle, the rest load on demand. */
  const [catalogs, setCatalogs] = useState({ en: english })
  useEffect(() => {
    if (catalogs[opts.lang]) return undefined
    let live = true
    loadMessages(opts.lang).then((messages) => live && setCatalogs((c) => ({ ...c, [opts.lang]: messages })))
    return () => {
      live = false
    }
  }, [opts.lang, catalogs])

  /* The week in another zone than the page's: asked for once per zone. If that
     fails, the page's own list, cut at the other zone's midnights. */
  const [weeks, setWeeks] = useState({})
  useEffect(() => {
    if (zone === pageZone || weeks[zone]) return undefined
    let live = true
    fetchWeek(zone)
      .then((list) => live && setWeeks((w) => ({ ...w, [zone]: shown(list) })))
      .catch(() => live && setWeeks((w) => ({ ...w, [zone]: items })))
    return () => {
      live = false
    }
  }, [zone, pageZone, weeks, fetchWeek, shown, items])

  const language = languageOf(opts.lang)
  const messages = catalogs[opts.lang]
  const list = zone === pageZone ? items : weeks[zone]
  const model = useMemo(() => {
    if (!messages || !list) return null
    const it = translator({ lang: language.code, locale: language.locale, messages, fallback: english })
    return weekModel({
      dates,
      days: bucket(list, zone),
      zone,
      locale: language.locale,
      lang: language.code,
      dir: language.dir ?? 'ltr',
      t: it,
      time: timeWriter({ zone, locale: language.locale, clock: opts.clock }),
      color,
      zoneName: zone === SERVER_ZONE ? it('shell.prefs.server_time') : zoneLabel(zone),
      showEmpty: opts.empty,
    })
  }, [messages, list, language, dates, zone, opts.clock, opts.empty, color])
  // The model is rebuilt with every render of the page; draw only when it says something new.
  const key = model ? JSON.stringify(model) : null
  const name = imageName(dates, language.code)

  /* The last picture stays up while the next is drawn, and a drawing that
     finishes after a newer one was asked for is dropped. */
  const [shot, setShot] = useState({ url: null, file: null })
  const [busy, setBusy] = useState(true)
  const [failed, setFailed] = useState(false)
  const seq = useRef(0)
  const urlRef = useRef(null)
  useEffect(() => {
    if (!key) return
    const n = ++seq.current
    setBusy(true)
    drawWeek(JSON.parse(key), { locale: language.locale })
      .then(toPng)
      .then((blob) => {
        if (n !== seq.current) return
        const url = URL.createObjectURL(blob)
        if (urlRef.current) URL.revokeObjectURL(urlRef.current)
        urlRef.current = url
        setShot({ url, file: new File([blob], name, { type: 'image/png' }) })
        setFailed(false)
        setBusy(false)
      })
      .catch(() => {
        if (n !== seq.current) return
        setFailed(true)
        setBusy(false)
      })
  }, [key, name, language.locale])
  useEffect(() => () => {
    if (urlRef.current) URL.revokeObjectURL(urlRef.current)
  }, [])

  const share = async () => {
    try {
      await navigator.share({ files: [shot.file], title: model?.title, text: model ? `${model.title} · ${model.range}` : undefined })
    } catch {
      // Cancelled, or refused: the sheet stays open and Save still works.
    }
  }

  return (
    <dialog
      ref={dialog}
      className="evs"
      aria-labelledby="evs-title"
      onClose={onClose}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        // A tap on the backdrop, outside the sheet, closes it.
        if (e.target === dialog.current) onClose()
      }}
    >
      <div className="evs-sheet">
        <div className="evs-head">
          <h3 id="evs-title">{t('events.share_title')}</h3>
          <button type="button" className="btn ghost evs-x" aria-label={t('events.share_close')} onClick={onClose}>
            <span aria-hidden="true">×</span>
          </button>
        </div>
        <div className="evs-body">
          <p className="muted small evs-hint">
            {t('events.share_hint')}
            {hiddenNote && <> {t('events.share_hidden')}</>}
          </p>
          <div className="evs-opts" role="group" aria-label={t('events.share_options')}>
            <label className="evs-field evs-wide">
              <span className="evs-label">{t('shell.prefs.language')}</span>
              <select value={opts.lang} onChange={(e) => set('lang')(e.target.value)}>
                {LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code} lang={l.code}>{l.name}</option>
                ))}
              </select>
            </label>
            <div className="evs-wide">
              <Seg
                id="evs-zone"
                label={t('shell.prefs.zone')}
                options={[
                  { value: 'server', label: t('shell.prefs.server_time') },
                  { value: 'local', label: zoneLabel(local), title: local },
                ]}
                value={opts.where}
                onChange={set('where')}
              />
            </div>
            <Seg
              id="evs-clock"
              label={t('shell.prefs.clock')}
              options={CLOCKS.map((c) => ({ value: c, label: t(`shell.prefs.clock_${c}`) }))}
              value={opts.clock}
              onChange={set('clock')}
            />
            <Seg
              id="evs-empty"
              label={t('events.share_empty')}
              options={[{ value: true, label: t('events.share_show') }, { value: false, label: t('events.share_hide') }]}
              value={opts.empty}
              onChange={set('empty')}
            />
          </div>
          <div className={busy && shot.url ? 'evs-preview busy' : 'evs-preview'} aria-busy={busy}>
            {shot.url && <img src={shot.url} alt={model ? `${model.title} · ${model.range}` : ''} />}
            {!shot.url && !failed && <p className="muted evs-wait">{t('events.share_drawing')}</p>}
            {failed && <p className="error evs-wait">{t('events.share_failed')}</p>}
          </div>
        </div>
        <div className="evs-actions">
          <button type="button" className="btn primary" disabled={!shot.file || busy} onClick={() => save(shot.file, shot.file.name)}>
            {t('events.share_save')}
          </button>
          {shot.file && canShareFile(shot.file) && (
            <button type="button" className="btn" disabled={busy} onClick={share}>{t('events.share_send')}</button>
          )}
          <button type="button" className="btn ghost" onClick={onClose}>{t('events.share_close')}</button>
        </div>
      </div>
    </dialog>
  )
}

import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api.js'
import Banner from '../components/Banner.jsx'
import ListRow from '../components/ListRow.jsx'

/**
 * Gift codes for the game's own redeem page, and the game accounts they are
 * redeemed for.
 *
 * Codes come in by themselves from the watched Discord channels; one added here
 * is redeemed straight away too. "Redeem now" walks every live code against
 * every game account with a login and auto-redeem on, skipping each pair that
 * is already finished, so pressing it twice costs nothing. A run takes about
 * six seconds per call, so it works in the background and this page polls.
 *
 * Game accounts are added by their owners with /giftcode login in Discord.
 * Here an admin can pause, resume or remove one. The login token is never sent
 * to this page.
 */

const fmtWhen = (iso) =>
  new Intl.DateTimeFormat(undefined, {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
  }).format(new Date(iso))

const CODE_STATUS = {
  active: ['Live', 'ok'],
  expired: ['Expired', 'off'],
  exhausted: ['Limit reached', 'off'],
}

const RESULT = {
  redeemed: 'Redeemed',
  already: 'Had it already',
  not_found: 'Not found',
  expired: 'Expired',
  exhausted: 'Limit reached',
  error: 'Error',
}

/* The run's counts, in the order a person asks about them. */
const SUMMARY = [
  ['ok', 'redeemed'],
  ['already', 'already had'],
  ['exhausted', 'hit the limit'],
  ['expired', 'expired'],
  ['not_found', 'not found'],
  ['error', 'errors'],
  ['login_refused', 'login refused'],
  ['cooldown', 'rate-limited'],
]

const describeRun = (run) => {
  const parts = SUMMARY.filter(([key]) => run.summary?.[key] > 0)
    .map(([key, label]) => `${run.summary[key]} ${label}`)
  return parts.length ? parts.join(', ') : 'nothing needed redeeming'
}

const accountName = (a) => a.name ?? a.game_uid

export default function GiftCodes() {
  const [codes, setCodes] = useState(null)
  const [accounts, setAccounts] = useState(null)
  const [run, setRun] = useState(null)
  const [error, setError] = useState(null)
  const [note, setNote] = useState(null)
  const [open, setOpen] = useState(null)
  const [openAccount, setOpenAccount] = useState(null)
  const [form, setForm] = useState({ code: '', note: '' })
  const [adding, setAdding] = useState(false)
  const [saving, setSaving] = useState(null)
  const wasRunning = useRef(false)

  const loadCodes = () => api.listGiftCodes().then(setCodes).catch((e) => setError(e.message))
  const loadAccounts = () =>
    api.listGiftAccounts().then(setAccounts).catch((e) => setError(e.message))

  useEffect(() => {
    loadCodes()
    loadAccounts()
    api.giftRun().then(setRun).catch(() => setRun({ running: false, summary: {} }))
  }, [])

  // Poll while a run is going; when it ends, say how it went and refresh the list.
  const running = Boolean(run?.running)
  useEffect(() => {
    if (!running) return undefined
    const id = setInterval(() => {
      api.giftRun().then(setRun).catch((e) => setError(e.message))
    }, 3000)
    return () => clearInterval(id)
  }, [running])

  useEffect(() => {
    if (wasRunning.current && run && !run.running) {
      if (run.error) setError(run.error)
      else setNote(`Finished: ${describeRun(run)}.`)
      loadCodes()
      loadAccounts()
    }
    wasRunning.current = running
  }, [running, run])

  async function addCode(e) {
    e.preventDefault()
    setAdding(true)
    setError(null)
    try {
      await api.createGiftCode({ code: form.code, note: form.note || null })
      setNote(`Added ${form.code.trim()}.`)
      setForm({ code: '', note: '' })
      await loadCodes()
    } catch (err) {
      setError(err.message)
    } finally {
      setAdding(false)
    }
  }

  async function remove(c) {
    if (!window.confirm(`Delete ${c.code}? Its redemption history goes with it.`)) return
    try {
      await api.deleteGiftCode(c.id)
      setOpen(null)
      await loadCodes()
    } catch (err) {
      setError(err.message)
    }
  }

  async function start() {
    setError(null)
    setNote(null)
    try {
      setRun(await api.startGiftRun())
    } catch (err) {
      setError(err.message)
    }
  }

  async function setAuto(a, auto) {
    setSaving(a.id)
    setError(null)
    try {
      const updated = await api.updateGiftAccount(a.id, { auto_redeem: auto })
      setAccounts((all) => all.map((x) => (x.id === a.id ? updated : x)))
      setNote(`${auto ? 'Resumed' : 'Paused'} ${accountName(a)}.`)
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(null)
    }
  }

  async function dropAccount(a) {
    if (!window.confirm(`Remove ${accountName(a)}? Its login and redemption history go with it.`)) return
    setSaving(a.id)
    try {
      await api.deleteGiftAccount(a.id)
      setOpenAccount(null)
      await Promise.all([loadAccounts(), loadCodes()])
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(null)
    }
  }

  const ready = accounts?.filter((a) => a.auto_redeem).length ?? 0
  const live = codes?.filter((c) => c.status === 'active').length ?? 0

  return (
    <div className="page">
      <div className="page-head">
        <h2>Gift codes</h2>
        <div className="row">
          {running && <span className="muted">Redeeming… started {fmtWhen(run.started_at)}</span>}
          <button className="btn primary" onClick={start} disabled={running || !live || !ready}>
            {running ? 'Running…' : 'Redeem now'}
          </button>
        </div>
      </div>

      <Banner tone="error" onDismiss={() => setError(null)}>{error}</Banner>
      <Banner tone="ok" onDismiss={() => setNote(null)}>{note}</Banner>

      <form className="panel" onSubmit={addCode}>
        <h3>Add a code</h3>
        <div className="row wrap">
          <label>
            Code
            <input
              value={form.code}
              onChange={(e) => setForm({ ...form, code: e.target.value })}
              placeholder="ZOM8IE"
              maxLength={40}
              autoCapitalize="off"
              autoCorrect="off"
              spellCheck={false}
              required
            />
          </label>
          <label>
            Note (optional)
            <input
              value={form.note}
              onChange={(e) => setForm({ ...form, note: e.target.value })}
              placeholder="where it came from"
              maxLength={500}
            />
          </label>
          <button className="btn primary" type="submit" disabled={adding || !form.code.trim()}>
            {adding ? 'Adding…' : 'Add'}
          </button>
        </div>
        <small className="muted">
          It is redeemed for every game account straight away. Codes posted in the watched
          Discord channels arrive by themselves. A code the game calls expired or used up is
          closed for good.
        </small>
      </form>

      <h3>Codes</h3>
      {codes === null && !error && <p className="muted">Loading…</p>}
      {codes?.length === 0 && <p className="muted">No codes yet.</p>}
      <div className="cards rows">
        {codes?.map((c) => {
          const [label, tone] = CODE_STATUS[c.status] ?? [c.status, 'off']
          const people = `${c.redeemed} done` + (c.waiting ? ` · ${c.waiting} waiting` : '')
          return (
            <ListRow
              key={c.id}
              id={`code-${c.id}`}
              enabled={c.status === 'active'}
              title={c.code}
              where={label}
              when={people}
              open={open === c.id}
              onToggle={() => setOpen(open === c.id ? null : c.id)}
            >
              <dl className="when">
                <dt>Status</dt>
                <dd>
                  <span className={`dot ${tone}`} /> {label}
                  {c.closed_at && <span className="muted"> · {fmtWhen(c.closed_at)}</span>}
                </dd>
                {c.closed_response && (<><dt>The game said</dt><dd>{c.closed_response}</dd></>)}
                <dt>Added</dt>
                <dd>
                  {fmtWhen(c.created_at)}
                  {c.created_by_name && <span className="muted"> · {c.created_by_name}</span>}
                </dd>
                <dt>Accounts</dt>
                <dd>
                  {c.results.length === 0 ? (
                    <span className="muted">Not tried on any account yet.</span>
                  ) : (
                    <ul className="names">
                      {c.results.map((r) => (
                        <li key={r.account_id}>
                          <span>
                            {r.name ?? `Account ${r.account_id}`}
                            {r.owner && <span className="muted"> · {r.owner}</span>}
                          </span>
                          <span className="muted">
                            {RESULT[r.state] ?? r.state}
                            {r.attempts > 1 && ` · ${r.attempts} tries`}
                            {r.last_attempt_at && ` · ${fmtWhen(r.last_attempt_at)}`}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </dd>
              </dl>
              {c.note && <p className="card-body">{c.note}</p>}
              <div className="card-actions">
                <button className="btn danger" onClick={() => remove(c)}>Delete</button>
              </div>
            </ListRow>
          )
        })}
      </div>

      <h3>Game accounts</h3>
      <p className="muted">
        Added by their owners with <code>/giftcode login</code> in Discord, one scan per game
        account. A paused account keeps its login but gets no codes.
      </p>
      {accounts === null && !error && <p className="muted">Loading…</p>}
      {accounts?.length === 0 && <p className="muted">Nobody has logged in yet.</p>}
      <div className="cards rows">
        {accounts?.map((a) => (
          <ListRow
            key={a.id}
            id={`account-${a.id}`}
            enabled={a.auto_redeem}
            title={accountName(a)}
            where={a.username ?? 'unknown owner'}
            warn={a.login_failed_at ? 'login ran out' : null}
            when={!a.has_login ? 'no login' : a.auto_redeem ? 'redeeming' : 'paused'}
            open={openAccount === a.id}
            onToggle={() => setOpenAccount(openAccount === a.id ? null : a.id)}
          >
            <dl className="when">
              <dt>Game id</dt>
              <dd>{a.game_uid}</dd>
              <dt>Owner</dt>
              <dd>{a.username ?? 'unknown'}</dd>
              <dt>Login</dt>
              <dd>
                {!a.has_login
                  ? 'None'
                  : a.login_failed_at
                    ? `Ran out on ${fmtWhen(a.login_failed_at)}: the owner has been told to scan again`
                    : 'Working'}
              </dd>
            </dl>
            <div className="card-actions">
              {a.auto_redeem ? (
                <button className="btn" disabled={saving === a.id} onClick={() => setAuto(a, false)}>
                  Pause
                </button>
              ) : (
                <button
                  className="btn primary"
                  disabled={saving === a.id || !a.has_login}
                  onClick={() => setAuto(a, true)}
                >
                  Resume
                </button>
              )}
              <button className="btn danger" disabled={saving === a.id} onClick={() => dropAccount(a)}>
                Remove
              </button>
            </div>
          </ListRow>
        ))}
      </div>
    </div>
  )
}

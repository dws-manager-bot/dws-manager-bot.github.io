const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

const TOKEN_KEY = 'dws.token'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token)
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY)
}

export function loginUrl() {
  // Say which site this is, so the API sends the browser back here and not to
  // some other domain that serves the same bundle.
  return `${API_URL}/auth/login?return_to=${encodeURIComponent(window.location.origin)}`
}

/** A WebSocket address on the API's host: https becomes wss, http ws. */
export function liveUrl(path) {
  return `${API_URL.replace(/^http/, 'ws')}${path}`
}

/**
 * Reads the token the API left in the URL fragment after OAuth, then strips it
 * from the address bar so it does not sit in history or get pasted around.
 */
export function consumeTokenFromUrl() {
  const hash = window.location.hash.slice(1)
  if (!hash) return null
  const params = new URLSearchParams(hash)

  const error = params.get('error')
  if (error) {
    window.history.replaceState({}, '', window.location.pathname)
    return { error }
  }

  const token = params.get('token')
  if (!token) return null
  setToken(token)
  window.history.replaceState({}, '', window.location.pathname)
  return { token }
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

async function request(path, options = {}) {
  const token = getToken()
  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: Object.fromEntries(
      Object.entries({
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...options.headers,
        // An upload sets this to undefined so the browser can supply the
        // multipart boundary, which it cannot do if we name the type ourselves.
      }).filter(([, value]) => value !== undefined),
    ),
  })

  if (res.status === 401) {
    clearToken()
    throw new ApiError(401, 'Session expired — sign in again')
  }
  if (res.status === 204) return null

  const body = await res.json().catch(() => null)
  if (!res.ok) {
    // FastAPI puts a string in `detail` for HTTPException and a list of field
    // errors there for validation failures; flatten both to one line.
    const detail = body?.detail
    const message = Array.isArray(detail)
      ? detail
          .map((d) => {
            // Pydantic prefixes model-level errors with "Value error, ", and
            // their loc is empty, which used to render as a leading colon.
            const text = String(d.msg).replace(/^Value error,\s*/, '')
            const field = d.loc?.slice(1).filter((p) => p !== 'body').join('.')
            return field ? `${field}: ${text}` : text
          })
          .join('; ')
      : detail || `Request failed (${res.status})`
    throw new ApiError(res.status, message)
  }
  return body
}

/**
 * A file rather than JSON: a spreadsheet, a card, a zip.
 *
 * `request` parses every response as JSON, so these go around it — but they
 * still need the bearer token, which is why they are fetched at all rather than
 * linked to. The server names the file in Content-Disposition; `fallback` is
 * only used if that header is missing.
 */
async function file(path, fallback) {
  const token = getToken()
  const res = await fetch(`${API_URL}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  })
  if (res.status === 401) {
    clearToken()
    throw new ApiError(401, 'Session expired — sign in again')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new ApiError(res.status, body?.detail || `Could not fetch that file (${res.status})`)
  }
  const named = /filename="([^"]+)"/.exec(res.headers.get('content-disposition') || '')
  return { blob: await res.blob(), name: named ? named[1] : fallback }
}

/** A multipart upload: the file, plus whatever fields go with it. */
function upload(path, data, fields) {
  const form = new FormData()
  form.append('file', data)
  for (const [key, value] of Object.entries(fields)) form.append(key, value)
  // No Content-Type: the browser adds the multipart boundary itself, which it
  // cannot do if we name the type ourselves.
  return request(path, { method: 'POST', body: form, headers: { 'Content-Type': undefined } })
}

export const api = {
  /* The Pass War app talks to /lineups directly. Exposing the same helper
     the typed calls use means one implementation of token handling, which
     is what its own auth.js used to duplicate. */
  raw: (path, opts) => request(path, opts),

  me: () => request('/auth/me'),
  health: () => request('/health'),
  channels: () => request('/channels'),
  roles: () => request('/roles'),

  listAnnouncements: () => request('/announcements'),
  createAnnouncement: (data) =>
    request('/announcements', { method: 'POST', body: JSON.stringify(data) }),
  updateAnnouncement: (id, data) =>
    request(`/announcements/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteAnnouncement: (id) => request(`/announcements/${id}`, { method: 'DELETE' }),
  testAnnouncement: (id) => request(`/announcements/${id}/test`, { method: 'POST' }),

  listEvents: () => request('/events'),
  // Any member: the calendar the admins keep, moves and skips applied.
  /* `start` opens the window there, past or not (a month grid's first day);
     without it the window opens now. An API older than `start` answers 422
     to more than 31 days, which is how the Events page tells. */
  upcomingEvents: (days = 14, start = null) =>
    request(`/events/upcoming?days=${days}${start ? `&start=${encodeURIComponent(start)}` : ''}`),
  createEvent: (data) => request('/events', { method: 'POST', body: JSON.stringify(data) }),
  updateEvent: (id, data) =>
    request(`/events/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteEvent: (id) => request(`/events/${id}`, { method: 'DELETE' }),
  previewEvent: (data) => request('/events/preview', { method: 'POST', body: JSON.stringify(data) }),

  listOccurrences: (eventId, count = 8) =>
    request(`/events/${eventId}/occurrences?count=${count}`),
  overrideOccurrence: (eventId, data) =>
    request(`/events/${eventId}/occurrences`, { method: 'PUT', body: JSON.stringify(data) }),
  clearOccurrence: (eventId, originalStartsAt) =>
    request(
      `/events/${eventId}/occurrences?original_starts_at=${encodeURIComponent(originalStartsAt)}`,
      { method: 'DELETE' },
    ),

  guidedSetup: (data) =>
    request('/setup/event-announcement', { method: 'POST', body: JSON.stringify(data) }),

  previewSchedule: (data) =>
    request('/announcements/preview-schedule', { method: 'POST', body: JSON.stringify(data) }),

  listHistory: (entity) =>
    request(`/history${entity ? `?entity=${entity}` : ''}`),

  listPlayers: () => request('/players'),

  /* The hive map members see: a picture an admin applied. Members read it and
     its caption; applying it is an upload, so it goes around the JSON helper. */
  hiveApplied: () => request('/hive/applied'),
  hiveAppliedImage: () => file('/hive/applied/image', 'hive_map.png'),
  applyHive: (blob, shelters, options) => {
    const form = new FormData()
    form.append('image', blob, 'hive_map.png')
    form.append('shelters', String(shelters))
    form.append('options', JSON.stringify(options))
    return request('/hive/applied', { method: 'POST', body: form, headers: { 'Content-Type': undefined } })
  },

  /* The season standing, ranked and ready to tier. */
  season: (season) => request(`/season${season ? `?season=${season}` : ''}`),
  seasonAwards: (season) => request(`/season/awards${season ? `?season=${season}` : ''}`),
  setSeasonAwards: (data) =>
    request('/season/awards', { method: 'PUT', body: JSON.stringify(data) }),

  /* The roster spreadsheet. The template is a file rather than JSON, and the
     upload is a form, so both go around `request`, which speaks JSON only. */
  rosterTemplate: () => file('/players/template.xlsx', 'pou-roster.xlsx'),
  previewRosterImport: (data, asOf) => upload('/players/import/preview', data, { as_of: asOf }),
  applyRosterImport: (data) =>
    request('/players/import/apply', { method: 'POST', body: JSON.stringify(data) }),

  /* Black Gold Battlefield: the registration, and the cards drawn from it. */
  bgbLanguages: () => request('/bgb/languages'),
  bgbEvents: () => request('/bgb/events'),
  bgbRoster: (id) => request(`/bgb/events/${id}`),
  bgbTemplate: () => file('/bgb/template.xlsx', 'pou-bgb-roster.xlsx'),
  previewBgbRoster: (data, battleDate) =>
    upload('/bgb/roster/preview', data, { battle_date: battleDate }),
  applyBgbRoster: (data) =>
    request('/bgb/roster/apply', { method: 'POST', body: JSON.stringify(data) }),
  bgbCard: (id, team, lang) =>
    file(`/bgb/events/${id}/card.png?team=${team}&lang=${lang}`, `lineup_team${team}.png`),
  bgbCards: (id) => file(`/bgb/events/${id}/cards.zip`, 'bgb-cards.zip'),

  /* Thirty cards drawn and uploaded, so this one is slow by nature. */
  publishBgbCards: (id, data) =>
    request(`/bgb/events/${id}/publish`, { method: 'POST', body: JSON.stringify(data) }),

  /* The result, recorded against that battle's roster. */
  bgbResultTemplate: (id) =>
    file(`/bgb/events/${id}/results/template.xlsx`, 'pou-bgb-result.xlsx'),
  previewBgbResult: (id, data) => upload(`/bgb/events/${id}/results/preview`, data, {}),
  applyBgbResult: (id, data) =>
    request(`/bgb/events/${id}/results/apply`, { method: 'POST', body: JSON.stringify(data) }),

  createPlayer: (data) => request('/players', { method: 'POST', body: JSON.stringify(data) }),
  // PATCH, not PUT: only the fields sent change, and a name change says what it is.
  updatePlayer: (id, data) =>
    request(`/players/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deletePlayer: (id) => request(`/players/${id}`, { method: 'DELETE' }),

  /* Gift codes for the game's redeem page, and the game accounts they are redeemed for. */
  listGiftCodes: () => request('/giftcodes'),
  createGiftCode: (data) => request('/giftcodes', { method: 'POST', body: JSON.stringify(data) }),
  deleteGiftCode: (id) => request(`/giftcodes/${id}`, { method: 'DELETE' }),
  listGiftAccounts: () => request('/giftcodes/accounts'),
  // PATCH { auto_redeem }: pause or resume. Logins come only from /giftcode login.
  updateGiftAccount: (id, data) =>
    request(`/giftcodes/accounts/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteGiftAccount: (id) => request(`/giftcodes/accounts/${id}`, { method: 'DELETE' }),
  giftRun: () => request('/giftcodes/run'),
  startGiftRun: () => request('/giftcodes/run', { method: 'POST' }),
}

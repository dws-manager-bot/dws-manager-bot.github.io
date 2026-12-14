import season from '../src/warplan/season6.json'
// `?role=member|anon` signs the app shell in as a plain member, or not at all.
const role = new URLSearchParams(location.search).get('role')
const now = Date.now()
const iso = (min) => new Date(now + min * 60000).toISOString()
const rows = [
  { id: 1, name: 'Daily reset reminder', enabled: true, channel_id: '111', kind: 'cron',
    cron_expr: '0 9 * * *', timezone: 'Asia/Seoul', body: 'Reset is up — claim your rewards.',
    use_embed: true, embed_color: '#5865F2', mention: '', lead_minutes: 0, event_id: null,
    next_run_at: iso(240), last_fired_at: iso(-1200), fire_count: 14, created_by_name: 'Goba' },
  { id: 2, name: 'Pass War muster call', enabled: true, channel_id: '222', kind: 'rotation',
    interval_minutes: 20160, run_at: iso(60 * 30), timezone: 'Etc/GMT+2',
    body: 'Pass War starts {time} ({st}) — {relative}.\nMap and orders in <#222>.', use_embed: true,
    mention: '@everyone', lead_minutes: 0, event_id: null, next_run_at: iso(60 * 30),
    created_by_name: 'Goba', updated_by_name: 'Nyx' },
  { id: 3, name: 'SvS kickoff notice', enabled: true, channel_id: '111', kind: 'once',
    run_at: iso(-600), timezone: 'Asia/Seoul', body: 'SvS starts now.', use_embed: false,
    mention: '', lead_minutes: 0, event_id: null, next_run_at: null,
    last_error: 'Forbidden: missing permissions', fire_count: 0, created_by_name: 'Goba' },
  { id: 4, name: 'Old summer ping', enabled: false, channel_id: '111', kind: 'once',
    run_at: iso(-9000), timezone: 'Asia/Seoul', body: 'Summer event!', use_embed: true,
    mention: '', lead_minutes: 0, event_id: null, next_run_at: null,
    last_fired_at: iso(-9000), fire_count: 1, created_by_name: 'Goba' },
]
const events = [
  { id: 1, key: 'pass-war', name: 'Pass Occupation War', enabled: true, schedule_type: 'rotation',
    rotation_days: 14, reference_date: iso(60 * 40), weekdays: [], fixed_dates: [],
    start_time: '00:00', duration_minutes: 60, timezone: 'Etc/GMT+2', signup_enabled: true,
    upcoming: [iso(60 * 40), iso(60 * 40 + 20160)], created_by_name: 'Goba' },
  { id: 2, key: 'alliance-duel', name: 'Alliance Duel', enabled: true, schedule_type: 'weekly',
    weekdays: [0, 3], rotation_days: null, fixed_dates: [], start_time: '20:00',
    duration_minutes: 60, timezone: 'Asia/Seoul', signup_enabled: false,
    upcoming: [], created_by_name: 'Goba' },
  { id: 3, key: 'old-event', name: 'Retired event', enabled: false, schedule_type: 'fixed',
    weekdays: [], fixed_dates: ['2026-01-01'], start_time: '12:00', duration_minutes: 30,
    timezone: 'Asia/Seoul', signup_enabled: false, upcoming: [], created_by_name: 'Goba' },
  { id: 4, key: 'core-embers', name: 'Core Embers', enabled: true, schedule_type: 'fixed',
    name_i18n: { ko: '지하의 잔재', ar: 'جمرة قلب الأرض', 'zh-Hant': '地心餘燼' },
    weekdays: [], fixed_dates: ['2026-12-16'], start_time: '12:00', duration_minutes: 60,
    timezone: 'Etc/GMT+2', signup_enabled: false, upcoming: [], created_by_name: 'Goba' },
]
const channels = [
  { id: '111', name: 'general', category: 'Text' },
  { id: '222', name: 'war-room', category: 'Text' },
  { id: '333', name: 'bgb', category: 'Text' },
]
// Invented names: this file is public. The shapes match GET /players.
const seen = (name, first_seen, last_seen = first_seen) => ({ name, first_seen, last_seen })
// ?extra=95 makes a full-size roster, for the hive map.
const extra = Array.from({ length: Number(new URLSearchParams(location.search).get('extra')) || 10 }, (_, i) => ({
  id: `x${i}`, name: `Member ${i + 1}`, rank: 1 + (i % 4), industry_level: 3 + (i % 6),
  bgb_cp: 20000000 + i * 9000000, total_cp: 500000000 + i * 61000000, troop_cp: 300000000 + i * 17000000,
  hive_outermost: i === 3, hive_group: i % 4 === 0 ? 'Duo' : null,
  active: true, notes: null, updated_at: '2026-10-18T00:00:00Z', names: [],
}))
const players = [
  { id: 'a1', name: 'Nyx', rank: 4, industry_level: 8, bgb_cp: 278997886, total_cp: 1618239833,
    game_uid: '1522692461000413', structure_cp: 129107401, tech_cp: 104473929, troop_cp: 1287912720,
    hero_cp: 183177050, mod_vehicle_cp: 124694000, pet_agent_cp: 23678650, armor_cp: 864000, peak_cp: 1894649520, arena_cp: 6812375198, faction: 'Shooter',
    read_on: { bgb_cp: '2026-12-03', total_cp: '2026-12-03', arena_cp: '2026-12-03', faction: '2026-12-03', rank: '2026-11-28', industry_level: '2026-11-28' },
    cp_read_on: '2026-10-18', hive_outermost: true, hive_group: 'Kagura',
    active: true, notes: null, updated_at: iso(-60), names: [seen('Nyx', '2026-08-21', '2026-09-09')] },
  { id: 'a2', name: 'ǝVelaɐ', rank: null, industry_level: 7, bgb_cp: 54499085, total_cp: 748346000, faction: 'Rider',
    active: true, notes: 'Moved her main to this account around 3 Sep; her old one is velasam.',
    updated_at: iso(-60),
    names: [seen('Korrin', '2026-08-21'), seen('ǝVelaɐ', '2026-09-03', '2026-09-09')] },
  { id: 'a3', name: 'Unbroken Storm', rank: 3, industry_level: 6, bgb_cp: 40828414, total_cp: 764037512, faction: 'Fighter',
    active: true, notes: null, updated_at: iso(-60),
    names: [seen('Calm Storm', '2026-08-21'), seen('Rising Storm', '2026-09-03'), seen('Unbroken Storm', '2026-09-09')] },
  { id: 'a4', name: 'Hoshi', rank: null, industry_level: 4, bgb_cp: null, total_cp: 713555232,
    active: true, notes: null, updated_at: iso(-60), names: [seen('Hoshi', '2026-09-09')] },
  { id: 'a5', name: 'Stinky', rank: 2, industry_level: 4, bgb_cp: 18948867, total_cp: 463088597,
    active: false, notes: null, updated_at: iso(-60), names: [seen('Stinky', '2026-08-21', '2026-09-03')] },
]
players.push(...extra)
const ok = (v) => Promise.resolve(JSON.parse(JSON.stringify(v)))
/* A Blob does not survive the JSON round-trip above, so the endpoints that
   return a file hand theirs straight back. */
const asFile = (v) => Promise.resolve(v)
/* A BGB registration and the cards drawn from it. The card is a real PNG at
   the shape a briefing card has, so the panel lays out the way it will. */
const PNG = Uint8Array.from(atob(
  'iVBORw0KGgoAAAANSUhEUgAAAL4AAACfCAIAAADI5vRZAAABbUlEQVR42u3XzQmDMBiA' +
  '4aaG0iG8eMkEDuYoGcwxOkQQBK8llWChFGyf5xZy+3jJT0hDf4H3XY0A6SAdziA+L+bs' +
  '3UPLOD3206n2oHGyuLDw1kE6SIe/+WG9ut86M/qUsqxOHZAO0kE6SAfpgHSQDtJBOkgH' +
  'pIN0kA7SQTogHaSDdJAOSAfpIB2kg3RAOkgH6SAdpAPSQTpIB+mAdJAO0kE6SAekg3SQ' +
  'DtJBOiAdpIN0kA5IB+kgHaSDdEA6SAfpIB2kA9JBOkgH6YB0kA7SQTpIB6SDdJAOZxXb' +
  '22VZzQinDtJBOkgH6YB0kA7SQTogHaSDdJAO0gHpIB2kg3SQDkgH6SAdpIN0QDpIB+kg' +
  'HZAO0kE6SAfpgHSQDtJBOkgHpIN0kA7SAekgHaSDdJAOSAfpIB2kg3RAOkgH6SAdkA7S' +
  'QTpIB+mAdJAO0kE6SAekg3SQDtIB6SAdvixW6zn3hsIRIQ1awYWFdJAOP2sDlSsPdAX+' +
  'QYYAAAAASUVORK5CYII='), (c) => c.charCodeAt(0))
const seat = (name, cp) => ({ player_id: name, name, team: 'A', role: 'starter', bgb_cp: cp })
const merc = (name, cp) => ({ player_id: null, name, team: 'A', role: 'starter', bgb_cp: cp, mercenary: true })
const teamA = {
  team: 'A', warnings: [],
  starters: [seat('Kagura Forger', 176699474), seat('Emeraldream', 173470331),
             seat('・Celine・', 172309865), seat('Anya Forger', 111212361),
             seat('\\Aaryan', 104369720), merc('人間です', 64884228),
             merc('ウルフなう', 45472553), seat('ひなた¥', 34591756)],
  substitutes: [seat('ProTein', 29633012), seat('meimei', 18267041)],
}
const teamB = { ...teamA, team: 'B', starters: teamA.starters.slice(0, 4), substitutes: [] }

/* A result read off the mail, in the shape the API returns: four fought, one was
   listed with a zero, one is not in the ranking at all, and the substitutes
   never came on. The two starters who did not fight are the no-shows. */
const outcome = (s, i, score, listed) => ({
  registration_id: 100 + i, name: s.name, team: 'A', role: s.role, bgb_cp: s.bgb_cp,
  score, listed, participated: Boolean(score),
  no_show: s.role === 'starter' && !score,
})
const outcomes = [
  outcome(teamA.starters[0], 0, 2_000_000, true),
  outcome(teamA.starters[1], 1, 1_412_000, true),
  outcome(teamA.starters[2], 2, 993_700, true),
  outcome(teamA.starters[3], 3, 651_600, true),
  outcome(teamA.starters[4], 4, 0, true),            // listed, never fought
  outcome(teamA.starters[5], 5, null, false),        // not in the ranking at all
  ...teamA.substitutes.map((s, i) =>
    outcome({ ...s, role: 'substitute' }, 10 + i, null, false)),
]
const resultTeamA = {
  team: 'A', outcomes,
  fought: outcomes.filter((o) => o.participated).length,
  listed_zero: outcomes.filter((o) => o.listed && !o.participated).length,
  absent: outcomes.filter((o) => !o.listed).length,
  total_score: outcomes.reduce((n, o) => n + (o.score || 0), 0),
}
const noShows = outcomes.filter((o) => o.no_show)

/* A season standing shaped like the real one: nearly everybody turns out, so
   the merit tiebreak is what actually orders them, and there are enough members
   to fill the bands the game allows. */
const SEASON_DAYS = ['2026-09-05', '2026-09-13', '2026-09-19', '2026-09-26']
const NAMES = ['Dubai88', 'GreenCosmos', 'Kagura Forger', 'Emeraldream', '\u30fbCeline\u30fb',
  'XoD', 'Ck360', 'Anya Forger', '\\Aaryan', 'JoN Snow', 'M\u00fcikito', 'DittoTokk\u00ef',
  'KubiKiri', 'Sorxas', 'Jaina', 'Starlight Ros\u00e9', 'ProTein', 'K\u00efeva', 'meimei',
  'Mics Mad Eye', 'JADE', 'Ashli', 'Deadcoffin', 'night catt', 'kanlaon',
  'Swindlerella', 'AccountForSale\u00b0', 'Unranked One', 'Liraa', 'Sandy',
  'Hacienda Hattori', 'Balbazar09', '\u00b0Boogeyman', 'Arianne', 'CaMilla',
  'Mirkoo', 'Ahnmi', 'BlessTheBess', 'kanlaon2', 'Amiiiiit']
const seasonMembers = NAMES.map((name, i) => {
  const attended = i < 30 ? 4 : i < 35 ? 3 : i < 38 ? 2 : i === 38 ? 1 : 0
  const merit = i === 27 ? null : Math.max(0.02, 1 - i * 0.025)
  return {
    player_id: `p${i}`, name,
    rank: i === 0 ? 5 : i < 6 ? 4 : i < 16 ? 3 : i < 28 ? 2 : 1,
    bgb_cp: 292_000_000 - i * 6_500_000,
    total_cp: 1_694_000_000 - i * 31_000_000,
    attended, of: 4,
    days: SEASON_DAYS.map((d, j) => ({
      event_id: j + 1, held_on: d, present: j < attended, recorded: true,
      merits: j === 3 || merit == null ? null : Math.round(merit * 1_500_000),
      online_minutes: i === 27 ? null : j < attended ? 120 - ((i * 7 + j * 13) % 5) * 23 : 0,
    })),
    merit_standing: merit, merit_days: merit == null ? 0 : 3,
  }
})
for (const m of seasonMembers) {
  m.online_minutes = m.days.reduce((n, d) => n + (d.online_minutes ?? 0), 0)
  m.online_of = 120 * SEASON_DAYS.length
}
/* Season 6 so far: one war, timed off the member list, no merit ranking. */
const s6Members = NAMES.map((name, i) => {
  const mins = i === 12 || i === 24 ? 0 : 120 - ((i * 17) % 7) * 15
  return {
    player_id: `p${i}`, name,
    rank: i === 0 ? 5 : i < 6 ? 4 : i < 16 ? 3 : i < 28 ? 2 : 1,
    bgb_cp: 292_000_000 - i * 6_500_000,
    total_cp: 1_694_000_000 - i * 31_000_000,
    attended: mins > 0 ? 1 : 0, of: 1,
    days: [{ event_id: 7, held_on: '2026-11-28', present: mins > 0, recorded: true, merits: null, online_minutes: mins }],
    merit_standing: null, merit_days: 0, online_minutes: mins, online_of: 120,
  }
}).sort((a, b) => b.attended - a.attended || a.name.localeCompare(b.name))
const probeAwardsBy = { 5: { p0: 'leader', p1: 'backbone', p2: 'backbone', p3: 'key' }, 6: {} }

/* The War planner, season 6. Invented line-up, real map ids: our camp is
   Camp 3 (the base at the right edge, x 876-976), with Camp 4 and Camp 2 on
   the map too. Day 2 of the season, a Tuesday. */
const warAlliances = [
  { id: 1, season: 6, name: 'Path of Unity', tag: 'PoU', camp: 3, color: '#199e70', server: '413' },
  { id: 2, season: 6, name: 'Rising Phoenix', tag: 'RPx', camp: 3, color: '#127152', server: '413' },
  { id: 3, season: 6, name: 'Korea United', tag: 'KOR', camp: 3, color: '#75c5a9', server: '421' },
  { id: 4, season: 6, name: 'Big Dogs', tag: 'BigD', camp: 3, color: '#0d5239', server: '421' },
  { id: 5, season: 6, name: 'Red Tide', tag: 'RT', camp: 4, color: '#c98500', server: '415' },
  { id: 6, season: 6, name: 'Ember Court', tag: 'EMB', camp: 4, color: '#916000', server: '415' },
  { id: 7, season: 6, name: 'Iron Wolves', tag: 'IW', camp: 2, color: '#d95926', server: '402' },
]
const hold = (city_id, alliance_id, destroyed = false) => ({ city_id, alliance_id, destroyed, updated_by_name: 'Goba', updated_at: iso(-300) })
const warBoard = [
  hold(1011, 1), hold(1010, 1), hold(989, 1), hold(991, 1), hold(1009, 1),
  hold(1044, 2), hold(1043, 2), hold(1024, 2),
  hold(990, 3), hold(988, 3),
  hold(965, 4), hold(964, 4),
  // A Camp 4 Fortress inside our reach, to see a destroy planned, and one
  // already destroyed by KOR.
  hold(945, 5), hold(922, 3, true),
  hold(718, 5), hold(741, 5), hold(692, 6), hold(1055, 7), hold(1056, 7),
]
// `&board=full`: much of the map held, to judge eight camp colors at a glance.
if (new URLSearchParams(location.search).get('board') === 'full') {
  const taken = new Set(warBoard.map((h) => h.city_id))
  for (const c of season.cities) {
    if (taken.has(c.id) || c.id % 3 === 0 || !['outpost', 'fortress', 'altar'].includes(c.kind)) continue
    warBoard.push(hold(c.id, 1 + (Math.floor(c.x / 125) + Math.floor(c.y / 250)) % 7))
  }
}
// The board's edits, oldest first, adding up to warBoard above.
const warHistory = [
  { at: iso(-60 * 20), by: 'Goba', changes: [{ city: 1011, from: null, to: 1 }, { city: 1044, from: null, to: 2 }, { city: 990, from: null, to: 3 }, { city: 965, from: null, to: 4 }, { city: 718, from: null, to: 5 }, { city: 1055, from: null, to: 7 }] },
  { at: iso(-60 * 14), by: 'Nyx', changes: [{ city: 1010, from: null, to: 1 }, { city: 989, from: null, to: 1 }, { city: 1043, from: null, to: 2 }, { city: 988, from: null, to: 3 }, { city: 964, from: null, to: 4 }, { city: 741, from: null, to: 5 }, { city: 692, from: null, to: 6 }, { city: 1056, from: null, to: 7 }] },
  { at: iso(-60 * 6), by: 'Goba', changes: [{ city: 991, from: null, to: 1 }, { city: 1009, from: null, to: 1 }, { city: 1024, from: null, to: 2 }, { city: 945, from: null, to: 5 }, { city: 922, from: null, to: 5 }] },
  { at: iso(-60 * 2), by: 'Goba', changes: [{ city: 922, from: 5, to: 3, destroyed: true }] },
]
const warTemples = [
  { id: 1, day: '2026-11-23', city_id: 1033, camp: 3, rank: 1, mithril: 180, notes: null, created_by_name: 'Goba' },
  { id: 2, day: '2026-11-23', city_id: 1033, camp: 4, rank: 2, mithril: 120, notes: null, created_by_name: 'Goba' },
]
const warDoc = (withDrawings) => ({ scenarios: [
  // 1042 and 1062: Outposts in reach. 970: a Lv.4 Fortress, not open until
  // Day 3. 945: Camp 4's Fortress — taking it destroys it, and only on an
  // invasion day. 900: a second War for RPx is fine (one each).
  { id: 'a', name: 'Plan A', changes: { 1042: 1, 1062: 1, 970: 1, 945: 1, 900: 2 }, items: withDrawings ? [
    { id: 'i1', type: 'arrow', a: [940, 880], b: [880, 925], color: '#199e70', alliance: 1, width: 1.6 },
    { id: 'i3', type: 'pin', x: 902, y: 802, label: 'Day 3', color: '#fbbf24', alliance: null },
  ] : [] },
  { id: 'b', name: 'Plan B', changes: { 1062: 1 }, items: [] },
] })
const warPlans = {
  10: { id: 10, day_id: 1, owner_id: null, owner_name: null, official: true, scenarios: 2, version: 3,
    source_name: 'Goba', updated_by_name: 'Nyx', updated_at: iso(-90), doc: warDoc(true) },
  11: { id: 11, day_id: 1, owner_id: '1', owner_name: 'Goba', official: false, scenarios: 2, version: 5,
    source_name: null, updated_by_name: 'Goba', updated_at: iso(-120), doc: warDoc(true) },
}
const warRaw = (path, opts = {}) => {
  const body = typeof opts.body === 'string' ? JSON.parse(opts.body) : null
  if (path === '/war/alliances') return body ? { ...body, id: 9, season: 6 } : warAlliances
  if (path === '/war/board') return warBoard
  if (path === '/war/board/history') return warHistory
  if (path === '/war/temples') return body ? { ...body, id: 3, created_by_name: 'Goba' } : warTemples
  if (path === '/war/days') return body ? { id: 2, season: 6, ...body, plans: 0, official: false }
    : [{ id: 1, season: 6, day: new URLSearchParams(location.search).get('day') || '2026-11-24', title: 'Camp Base push', plans: 2, official: true }]
  if (path === '/war/days/1/plans') return Object.values(warPlans).map(({ doc, ...rest }) => rest)
  const plan = path.match(/^\/war\/plans\/(\d+)$/)
  if (plan) return warPlans[plan[1]]
  if (path === '/war/days/1/mine') return { ...warPlans[11], doc: body.doc, version: 6 }
  if (path === '/war/plans/10/post') {
    return { url: 'https://discord.com/channels/1/222/333', images: opts.body.getAll('images').length, posted_at: iso(0) }
  }
  return {}
}

// `&data=live`: the War planner reads a snapshot of the real board, plans and
// alliances from probe-dist/live.json instead of the invented ones, to see
// real plans drawn by local code. The snapshot is written by hand, never
// committed (probe-dist is ignored), and nothing is ever sent back.
const liveData = new URLSearchParams(location.search).get('data') === 'live'
  ? fetch('/live.json').then((r) => r.json()) : null
const liveRaw = (live, path) => {
  if (path === '/war/alliances') return live.alliances
  if (path === '/war/board') return live.board
  if (path === '/war/board/history') return live.history || []
  if (path === '/war/temples') return live.temples || []
  if (path === '/war/days') return live.days
  const plans = path.match(/^\/war\/days\/(\d+)\/plans$/)
  if (plans) return live.plans[plans[1]] || []
  const plan = path.match(/^\/war\/plans\/(\d+)$/)
  if (plan) return live.docs[plan[1]]
  return {}
}


// Invented ids and names: this file is public. The shapes match GET /giftcodes.
const gtime = (min) => iso(min)
const giftCodes = [
  { id: 4, code: 'FRESH2026', status: 'active', source: 'manual', note: 'posted in #all-gift-code',
    closed_response: null, closed_at: null, created_by_name: 'Goba', created_at: gtime(-30),
    redeemed: 1, waiting: 1, results: [
      { account_id: 1, name: 'Goba', owner: 'goba_', state: 'redeemed', attempts: 1, response: 'ok', last_attempt_at: gtime(-20) }] },
  { id: 3, code: 'MOONCAKE8', status: 'exhausted', source: 'manual', note: null,
    closed_response: 'count limit', closed_at: gtime(-3000), created_by_name: 'Goba', created_at: gtime(-3100),
    redeemed: 0, waiting: 0, results: [
      { account_id: 1, name: 'Goba', owner: 'goba_', state: 'exhausted', attempts: 1, response: 'count limit', last_attempt_at: gtime(-3000) }] },
  { id: 2, code: 'DWDC6R4M', status: 'expired', source: 'manual', note: null,
    closed_response: 'code expired', closed_at: gtime(-6000), created_by_name: 'Nyx', created_at: gtime(-6100),
    redeemed: 0, waiting: 0, results: [] },
  { id: 1, code: 'DWDC12LS', status: 'active', source: 'manual', note: 'typo? tried twice',
    closed_response: null, closed_at: null, created_by_name: 'Goba', created_at: gtime(-9000),
    redeemed: 1, waiting: 0, results: [
      { account_id: 1, name: 'Goba', owner: 'goba_', state: 'already', attempts: 1, response: 'code already exchanged', last_attempt_at: gtime(-8990) },
      { account_id: 3, name: 'Sol alt', owner: 'sol_', state: 'not_found', attempts: 3, response: 'gift code not exist', last_attempt_at: gtime(-8000) }] },
]
const giftAccounts = [
  { id: 1, discord_id: '111', username: 'goba_', game_uid: '1000000000000001', name: 'Goba', auto_redeem: true, has_login: true, login_failed_at: null },
  { id: 2, discord_id: '111', username: 'goba_', game_uid: '1000000000000004', name: 'Goba alt', auto_redeem: false, has_login: true, login_failed_at: null },
  { id: 3, discord_id: '333', username: 'sol_', game_uid: '1000000000000003', name: 'Sol alt', auto_redeem: true, has_login: true, login_failed_at: gtime(-90) },
]
const giftRunning = new URLSearchParams(location.search).get('giftrun') === '1'

/* The members' Events page: the alliance's real calendar as of December 2026,
   built from the rules the way the API resolves them. Frankenstein Round 1
   every 3 days at 22:00 KST; Round 2 every 3 days at 23:00 / 19:00 ST by turns;
   Core Embers and Temple Strife on fixed dates at 12:00 ST; BGB and Alliance
   Duel on two Saturdays, so one day holds six. Temple Strife on the 19th was
   moved a day, and whichever Core Embers run is nearest is on right now.
   `&legacy=1` answers as an API from before the calendar: 422 past 31 days.
   `&next=<key>` makes that event the next one instead (40 minutes off), to see
   the Next Event card with each event's art, or with none. */
const DAY = 86_400_000
const H = 3_600_000
const utc = (y, m, d, h = 0, min = 0) => Date.UTC(y, m - 1, d, h, min)
/* Real names from the admins' list (a few languages each; the rest fall back
   to English). Alliance Duel, Kill Day, World Boss and Rally practice have none,
   so the English fallback is on screen too. */
const EVENT_NAMES = {
  'frankenstein-round1': { ko: '프랑켄슈타인 제1라운드', ja: 'フランケンシュタイン 第1ラウンド', 'zh-Hant': '弗蘭肯斯坦 第一輪', de: 'Frankenstein Runde 1', ar: 'فرانكنشتاين الجولة الأولى', th: 'แฟรงเกนสไตน์ รอบที่ 1' },
  'frankenstein-round2': { ko: '프랑켄슈타인 제2라운드', ja: 'フランケンシュタイン 第2ラウンド', 'zh-Hant': '弗蘭肯斯坦 第二輪', de: 'Frankenstein Runde 2', ar: 'فرانكنشتاين الجولة الثانية', th: 'แฟรงเกนสไตน์ รอบที่ 2' },
  'core-embers': { ko: '지하의 잔재', ja: '地心の灰燼', 'zh-Hant': '地心餘燼', de: 'Erdkern-Glut', ar: 'جمرة قلب الأرض', th: 'แกนโลกลุกไหม้' },
  'capital-clash': { ko: '수도 쟁탈전', ja: '大統領府争奪戦', 'zh-Hant': '總統府爭霸戰', de: 'Hauptstadt-Kampf', ar: 'منافسة العاصمة', th: 'ศึกช่วงชิงเมืองหลวง' },
  'temple-strife': { ko: '신전 분쟁', ja: '神殿紛争', 'zh-Hant': '神殿紛爭', de: 'Tempelkonflikt', ar: 'صراع المعبد', th: 'แย่งชิงวิหาร' },
  'blackgold-battlefield-team-a': { ko: '블랙머니 전장 A팀', ja: '黒金戦場 Aチーム', 'zh-Hant': '黑金戰場 A隊', de: 'Schwarzgold Schlachtfeld – Team A', ar: 'ساحة الذهب الأسود – الفريق A', th: 'สนามรบแบล็คโกลด์ ทีม A' },
  'blackgold-battlefield-team-b': { ko: '블랙머니 전장 B팀', ja: '黒金戦場 Bチーム', 'zh-Hant': '黑金戰場 B隊', de: 'Schwarzgold Schlachtfeld – Team B', ar: 'ساحة الذهب الأسود – الفريق B', th: 'สนามรบแบล็คโกลด์ ทีม B' },
}
function calendarFixture() {
  const out = []
  const add = (event_id, key, name, at, duration_minutes, extra = {}) =>
    out.push({ event_id, key, name, name_i18n: EVENT_NAMES[key] ?? null, starts_at: new Date(at).toISOString(), duration_minutes, moved: false, note: null, ...extra })
  const from = utc(2026, 10, 1)
  const to = utc(2027, 3, 1)
  // Round 1: 22:00 KST = 13:00 UTC, from 5 Sep.
  for (let t = utc(2026, 9, 5, 13); t < to; t += 3 * DAY) if (t >= from) add(1, 'frankenstein-round1', 'Frankenstein Round 1', t, 42)
  // Round 2: 23:00 ST (01:00 UTC next day) and 19:00 ST (21:00 UTC) by turns, from 13 Nov.
  for (let i = 0, d = utc(2026, 11, 13); d < to; i += 1, d += 3 * DAY) {
    add(2, 'frankenstein-round2', 'Frankenstein Round 2', i % 2 ? d + 21 * H : d + DAY + H, 42)
  }
  // Core Embers, 12:00 ST = 14:00 UTC; the one nearest now is moved onto now.
  const embers = ['2026-11-25', '2026-12-02', '2026-12-09', '2026-12-16', '2026-12-23', '2026-12-30', '2027-01-06']
    .map((d) => Date.parse(`${d}T14:00:00Z`))
  const nearest = embers.reduce((a, b) => (Math.abs(b - now) < Math.abs(a - now) ? b : a))
  const nextKey = new URLSearchParams(location.search).get('next')
  for (const t of embers) add(3, 'core-embers', 'Core Embers', t === nearest && !nextKey ? now - 15 * 60_000 : t, 60)
  // Capital Clash on two Sundays, 12:00 ST.
  for (const d of ['2026-12-13', '2026-12-27']) add(11, 'capital-clash', 'Capital Clash', Date.parse(`${d}T14:00:00Z`), 180)
  // Temple Strife, 12:00 ST, two hours; the 19th moved to the 20th.
  for (const d of ['2026-11-28', '2026-12-05', '2026-12-19', '2027-01-02']) {
    const t = Date.parse(`${d}T14:00:00Z`)
    if (d === '2026-12-19') add(4, 'temple-strife', 'Temple Strife', t + DAY, 120, { moved: true, note: 'Server maintenance on the 19th' })
    else add(4, 'temple-strife', 'Temple Strife', t, 120)
  }
  // A crowded Saturday: BGB both teams and the Duel on top of the rest.
  for (const d of ['2026-12-12', '2026-12-26']) {
    const t = Date.parse(`${d}T00:00:00Z`)
    add(5, 'blackgold-battlefield-team-a', 'BlackGold Battlefield Team A', t + 12 * H, 60)
    add(6, 'blackgold-battlefield-team-b', 'BlackGold Battlefield Team B', t + 12 * H + 30 * 60_000, 60)
    add(7, 'alliance-duel', 'Alliance Duel', t + 11 * H, 90)
    add(8, 'kill-day', 'Kill Day', t + 22 * H + 30 * 60_000, 120)
  }
  // And the 26th busier still: eight in one day.
  add(9, 'world-boss', 'World Boss', Date.parse('2026-12-26T12:15:00Z'), 30)
  add(10, 'rally-practice', 'Rally practice', Date.parse('2026-12-26T03:00:00Z'), 45)
  if (nextKey) {
    const like = out.find((o) => o.key === nextKey)
    if (like) out.push({ ...like, starts_at: new Date(now + 40 * 60_000).toISOString(), moved: false, note: null })
  }
  return out.sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at))
}
function upcomingFixture(days, start) {
  if (new URLSearchParams(location.search).get('legacy') === '1' && days > 31) {
    return Promise.reject(Object.assign(new Error('days: Input should be less than or equal to 31'), { status: 422 }))
  }
  const opens = start ? Date.parse(start) : now
  const closes = opens + days * DAY
  return ok(calendarFixture().filter((o) => {
    const at = Date.parse(o.starts_at)
    return at + o.duration_minutes * 60_000 > opens && at <= closes
  }))
}

export const api = {
  listAnnouncements: () => ok(rows),
  listEvents: () => ok(events),
  upcomingEvents: (days = 14, start = null) => upcomingFixture(days, start),
  channels: () => ok(channels),
  createAnnouncement: (p) => ok({ ...p, id: 99 }),
  updateAnnouncement: (id, p) => ok({ ...p, id }),
  deleteAnnouncement: () => ok({}),
  testAnnouncement: () => ok({ sent: true }),
  createEvent: (p) => ok({ ...p, id: 99, upcoming: [] }),
  updateEvent: (id, p) => ok({ ...p, id, upcoming: [] }),
  deleteEvent: () => ok({}),
  previewSchedule: () => ok({ description: 'Every day at 09:00', next_runs: [iso(240), iso(1680)] }),
  previewEvent: () => ok([iso(60 * 40)]),
  listOccurrences: () => ok([]),
  overrideOccurrence: () => ok({}),
  clearOccurrence: () => ok([]),
  guidedSetup: () => ok({}),
  roles: () => ok([]),
  listPlayers: () => ok(players),
  hiveApplied: () => ok({
    id: 1, applied_at: '2026-10-19T01:30:00Z', applied_by_name: 'Goba', shelters: 14,
    options: { version: 1, showGroups: true, spreadTop: true, spreadIndustry: true, farthest: 7.4, width: 600 },
  }),
  hiveAppliedImage: () => Promise.resolve({
    blob: new Blob(
      ['<svg xmlns="http://www.w3.org/2000/svg" width="600" height="500"><rect width="600" height="500" fill="#e8dfc9"/><text x="40" y="80" font-size="32">picture</text></svg>'],
      { type: 'image/svg+xml' },
    ),
    name: 'hive_map.png',
  }),
  applyHive: () => ok({ id: 2 }),
  seasonAwards: (s = '5') => ok({
    season: s, awards: probeAwardsBy[s] || {},
    caps: { leader: 1, backbone: 6, key: 30, contributor: 63 },
  }),
  setSeasonAwards: (data) => {
    probeAwardsBy[data.season] = Object.fromEntries(data.awards.map((a) => [a.player_id, a.tier]))
    return ok({ season: data.season, awards: probeAwardsBy[data.season],
      caps: { leader: 1, backbone: 6, key: 30, contributor: 63 } })
  },
  season: (s = '5') => (String(s) === '6' ? ok({
    season: 6, kind: null,
    events: new URLSearchParams(location.search).get('empty') ? [] : [{
      id: 7, held_on: '2026-11-28', title: 'Ancient Temple (428,926)',
      present: 38, recorded: 40, has_merits: false, has_minutes: true,
    }],
    members: new URLSearchParams(location.search).get('empty')
      ? s6Members.map((m) => ({ ...m, attended: 0, of: 0, days: [], online_minutes: null, online_of: 0 }))
      : s6Members,
  }) : ok({
    season: 5, kind: 'strife_pass',
    events: SEASON_DAYS.map((d, i) => ({
      id: i + 1, held_on: d, title: `Declare war on Lv.${i === 3 ? 6 : 4} Strife Pass (East)`,
      present: [86, 88, 86, 83][i], recorded: [101, 91, 89, 95][i], has_merits: i < 3, has_minutes: true,
    })),
    members: seasonMembers,
  })),
  rosterTemplate: () => asFile({ blob: new Blob(['template']), name: 'pou-roster.xlsx' }),
  previewRosterImport: () => ok({
    as_of: '2026-09-25', fingerprint: 'abc123', unchanged: 88, problems: [],
    rows: [{ line: 2, id: 'a1', name: 'Nyx' }],
    updated: [{ player_id: 'a1', name: 'Nyx', fields: { bgb_cp: [278997886, 291000000] } },
              { player_id: 'a3', name: 'Unbroken Storm', fields: { total_cp: [764037512, 781204551], industry_level: [6, 7] } }],
    renamed: [{ player_id: 'a2', was: 'Korrin', name: 'ǝVelaɐ', fields: { bgb_cp: [54499085, 56120400] } }],
    added: [{ player_id: null, name: 'Newcomer', line: 44, fields: { bgb_cp: [null, 17250000] } }],
    left: [{ player_id: 'a5', name: 'Stinky' }, { player_id: 'a6', name: 'Wanderer' }],
    returning: [],
  }),
  applyRosterImport: (p) => ok({ ...p, as_of: '2026-09-25', unchanged: 88, problems: [],
    updated: [1, 2], renamed: [1], added: [1], left: [1], returning: [] }),
  bgbLanguages: () => ok([
    { code: 'en', native: 'English', english: 'English' },
    { code: 'ko', native: '한국어', english: 'Korean' },
    { code: 'ja', native: '日本語', english: 'Japanese' },
    { code: 'zh', native: '繁體中文', english: 'Chinese, Traditional' },
    { code: 'zh_cn', native: '中文', english: 'Chinese, Simplified' },
    { code: 'th', native: 'ไทย', english: 'Thai' },
    { code: 'vi', native: 'Tiếng Việt', english: 'Vietnamese' },
    { code: 'id', native: 'Bahasa Indonesia', english: 'Indonesian' },
    { code: 'tr', native: 'Türkçe', english: 'Turkish' },
    { code: 'de', native: 'Deutsch', english: 'German' },
    { code: 'it', native: 'Italiano', english: 'Italian' },
    { code: 'fr', native: 'Français', english: 'French' },
    { code: 'es', native: 'Español', english: 'Spanish' },
    { code: 'pt', native: 'Português', english: 'Portuguese' },
    { code: 'ar', native: 'اللغة العربية', english: 'Arabic' },
  ]),
  bgbEvents: () => ok([
    { id: 4, battle_date: '2026-09-27', starters: { A: 20, B: 20 }, substitutes: { A: 6, B: 10 } },
    { id: 3, battle_date: '2026-09-13', starters: { A: 20, B: 18 }, substitutes: { A: 10, B: 4 },
      results_at: '2026-09-13T14:00:00Z' },
  ]),
  bgbRoster: () => ok([teamA, teamB]),
  bgbResultTemplate: () => asFile({ blob: new Blob(['sheet']), name: 'pou-bgb-result.xlsx' }),
  previewBgbResult: () => ok({
    event_id: 4, battle_date: '2026-09-27', fingerprint: 'r1', recorded: false,
    rows: [{ line: 2, id: 100, score: 2000000 }],
    teams: [resultTeamA], no_shows: noShows, problems: [],
  }),
  applyBgbResult: () => ok({
    event_id: 4, battle_date: '2026-09-27', fingerprint: 'r1', recorded: true,
    rows: [], teams: [resultTeamA], no_shows: noShows, problems: [],
  }),
  bgbTemplate: () => asFile({ blob: new Blob(['sheet']), name: 'pou-bgb-roster.xlsx' }),
  previewBgbRoster: () => ok({
    battle_date: '2026-09-26', fingerprint: 'abc123', problems: [], replaces: 30, event_id: null,
    rows: [{ team: 'A', line: 2, id: 'a1', name: 'Kagura Forger', role: 'starter' }],
    teams: [teamA, teamB],
    cp_changes: [{ player_id: 'a1', name: 'Kagura Forger', before: 174888788, after: 176699474 }],
  }),
  applyBgbRoster: () => ok({
    battle_date: '2026-09-26', fingerprint: 'abc123', problems: [], replaces: 0, event_id: 4,
    rows: [], teams: [teamA, teamB], cp_changes: [],
  }),
  bgbCard: () => asFile({ blob: new Blob([PNG], { type: 'image/png' }), name: 'lineup_teamA.png' }),
  bgbCards: () => asFile({ blob: new Blob(['zip']), name: 'bgb-20260926-cards.zip' }),
  createPlayer: (p) => ok({ ...p, id: 'new', active: true, updated_at: iso(0), names: [seen(p.name, '2026-09-23')] }),
  updatePlayer: (id, p) => ok({ ...players.find((x) => x.id === id), ...p }),
  deletePlayer: () => ok(null),
  listGiftCodes: () => ok(new URLSearchParams(location.search).get('empty') ? [] : giftCodes),
  createGiftCode: (p) => ok({ ...giftCodes[0], id: 99, code: p.code, results: [], redeemed: 0, waiting: 2 }),
  deleteGiftCode: () => ok(null),
  listGiftAccounts: () => ok(giftAccounts),
  updateGiftAccount: (id, p) => ok({ ...giftAccounts.find((x) => x.id === id), auto_redeem: Boolean(p.auto_redeem) }),
  deleteGiftAccount: () => ok(null),
  giftRun: () => ok({ running: giftRunning, started_at: iso(-1), finished_at: null, summary: {}, error: null }),
  startGiftRun: () => ok({ running: true, started_at: iso(0), finished_at: null, summary: {}, error: null }),
  listHistory: () => ok([]),
  me: () => ok({ username: 'Goba', is_admin: role !== 'member' }),
  health: () => ok({ status: 'ok' }),
  // /lineups returns a list; /lineups/<slug> a single plan.
  raw: (path, opts) => (String(path).startsWith('/temple-plans') ? templeRaw(String(path), opts)
    : liveData && String(path).startsWith('/war/')
    ? liveData.then((live) => JSON.parse(JSON.stringify(liveRaw(live, String(path)))))
    : ok(String(path).startsWith('/war/')
      ? warRaw(String(path), opts)
      : String(path).split('/').length > 2 ? {} : [])),
}
/* Temple Strife plans, kept in memory for the page's life: drafts per admin
   and one official plan, as /temple-plans keeps them. */
const templePlans = new Map()
function templeRaw(path, opts = {}) {
  const parts = path.split('/').filter(Boolean)          // ['temple-plans', slug?, 'publish'?]
  const method = opts.method || 'GET'
  const now = new Date().toISOString()
  const row = (slug, r) => ({ slug, plan: {}, owner_name: null, updated_by_name: null, updated_at: null, ...r })
  if (parts.length === 1) {
    return ok([...templePlans.values()]
      .map((r) => ({ ...r, shelters: (r.plan.placed || []).length }))
      .sort((a, b) => (a.slug !== 'official') - (b.slug !== 'official')))
  }
  const slug = decodeURIComponent(parts[1])
  if (parts[2] === 'publish') {
    const src = templePlans.get(slug)
    if (!src) return Promise.reject(new Error('That plan is empty or does not exist'))
    templePlans.set('official', row('official', { plan: src.plan, updated_by_name: 'Goba', updated_at: now }))
    return ok(templePlans.get('official'))
  }
  if (method === 'PUT') {
    templePlans.set(slug, row(slug, { plan: JSON.parse(opts.body).plan, owner_name: 'Goba', updated_by_name: 'Goba', updated_at: now }))
    return ok(templePlans.get(slug))
  }
  if (method === 'DELETE') { templePlans.delete(slug); return ok(null) }
  return ok(templePlans.get(slug) || row(slug))
}

export const getToken = () => (role === 'anon' ? null : 'x')
export const clearToken = () => {}
export const consumeTokenFromUrl = () => null
export const loginUrl = () => '#'
// No live server behind the probe: the planner runs in its offline mode.
export const liveUrl = () => null

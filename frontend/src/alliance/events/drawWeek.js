/*
 * Draws the week's picture (weekImage.js says what and where) on a canvas:
 * a poster in the site's gold on zinc, the game's own art behind the header
 * and beside the events that have it.
 *
 * The fonts are the page's, so every language the page can show, the picture
 * can too; the browser fills in CJK, Thai and Arabic from the device as it
 * does on the page. Arabic is drawn right to left with the layout mirrored.
 * Nothing is drawn until the fonts and the art have loaded, so the first
 * picture is not missing letters or images.
 */
import { SIZE, W, layoutWeek, weekArt } from './weekImage.js'

const GOLD = '#fbbf24'
const GOLD_LIGHT = '#fde68a'
const GOLD_DEEP = '#d97706'
const TEXT = '#fafafa'
const MUTED = '#a1a1aa'
const BG = '#18181b'
const CARD = '#232326'
const LINE = '#3f3f46'
const NOTE = '#fdba74'
const PAGE_TOP = '#141416'
const PAGE_FOOT = '#0d0d0f'

const FALLBACK_FONT = 'Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'

/** The page's own font stack, so the picture writes every script the page does. */
export function pageFont() {
  try {
    return getComputedStyle(document.body).fontFamily || FALLBACK_FONT
  } catch {
    return FALLBACK_FONT
  }
}

const FONTS = {
  brand: [700, 26],
  title: [700, 92],
  range: [600, 42],
  zone: [600, 27],
  weekday: [700, 25],
  date: [700, 62],
  month: [500, 24],
  ewk: [700, 23],
  edate: [700, 32],
  none: [500, 26],
  name: [600, SIZE.normal.name],
  when: [600, SIZE.normal.when],
  note: [500, SIZE.normal.note],
  cname: [600, SIZE.compact.name],
  cwhen: [600, SIZE.compact.when],
  cnote: [500, SIZE.compact.note],
  site: [700, 32],
  foot: [500, 24],
}

async function loadFonts(family, sample) {
  if (typeof document === 'undefined' || !document.fonts) return
  const specs = [...new Set(Object.values(FONTS).map(([w, s]) => `${w} ${s}px ${family}`))]
  try {
    await Promise.all(specs.map((spec) => document.fonts.load(spec, sample)))
    await document.fonts.ready
  } catch {
    // A font that will not load is drawn in the device's own.
  }
}

async function loadImage(src) {
  const img = new Image()
  img.decoding = 'async'
  img.src = src
  try {
    await img.decode()
    return img
  } catch {
    return null // the event keeps its colored medallion
  }
}

async function loadArt(model) {
  const urls = new Set()
  for (const day of model.days) {
    for (const item of day.items) {
      if (item.art) {
        urls.add(item.art.icon)
        urls.add(item.art.banner)
      }
    }
  }
  const pairs = await Promise.all([...urls].map(async (url) => [url, await loadImage(url)]))
  return new Map(pairs.filter(([, img]) => img))
}

/* --------------------------------------------------------- primitives */

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath()
  if (ctx.roundRect) ctx.roundRect(x, y, w, h, r)
  else ctx.rect(x, y, w, h)
}

/** `img` covering the box, its `focus` ("35% 30%") kept in view, as object-fit: cover does. */
function cover(ctx, img, x, y, w, h, focus = '50% 50%') {
  const [fx, fy] = String(focus).split(/\s+/).map((v) => (parseFloat(v) || 50) / 100)
  const scale = Math.max(w / img.naturalWidth, h / img.naturalHeight)
  const sw = w / scale
  const sh = h / scale
  const sx = (img.naturalWidth - sw) * fx
  const sy = (img.naturalHeight - sh) * fy
  ctx.drawImage(img, sx, sy, sw, sh, x, y, w, h)
}

function diamond(ctx, cx, cy, r, fill) {
  ctx.beginPath()
  ctx.moveTo(cx, cy - r)
  ctx.lineTo(cx + r, cy)
  ctx.lineTo(cx, cy + r)
  ctx.lineTo(cx - r, cy)
  ctx.closePath()
  ctx.fillStyle = fill
  ctx.fill()
}

/** ——◆—— : a gold rule that fades out at both ends, a diamond in the middle. */
function divider(ctx, cy, half = 300) {
  const cx = W / 2
  for (const side of [-1, 1]) {
    const g = ctx.createLinearGradient(cx + side * 22, 0, cx + side * half, 0)
    g.addColorStop(0, GOLD)
    g.addColorStop(1, 'rgba(251,191,36,0)')
    ctx.fillStyle = g
    ctx.fillRect(Math.min(cx + side * 22, cx + side * half), cy - 1, half - 22, 2)
    diamond(ctx, cx + side * 34, cy, 4, GOLD)
  }
  diamond(ctx, cx, cy, 11, GOLD)
  diamond(ctx, cx, cy, 5, BG)
}

/** The double gold frame and its corner pieces. */
function frame(ctx, height) {
  const f = SIZE.frame
  ctx.strokeStyle = GOLD
  ctx.lineWidth = 3
  ctx.strokeRect(f, f, W - 2 * f, height - 2 * f)
  ctx.strokeStyle = 'rgba(251,191,36,0.35)'
  ctx.lineWidth = 1
  ctx.strokeRect(f + 9, f + 9, W - 2 * f - 18, height - 2 * f - 18)
  const arm = 46
  for (const [x, y, dx, dy] of [[f, f, 1, 1], [W - f, f, -1, 1], [f, height - f, 1, -1], [W - f, height - f, -1, -1]]) {
    ctx.strokeStyle = GOLD
    ctx.lineWidth = 5
    ctx.beginPath()
    ctx.moveTo(x + dx * 2, y + dy * arm)
    ctx.lineTo(x + dx * 2, y + dy * 2)
    ctx.lineTo(x + dx * arm, y + dy * 2)
    ctx.stroke()
    diamond(ctx, x + dx * 16, y + dy * 16, 7, GOLD)
    diamond(ctx, x, y, 6, GOLD_LIGHT)
  }
}

function clockGlyph(ctx, cx, cy, r, color) {
  ctx.strokeStyle = color
  ctx.lineWidth = 2.5
  ctx.beginPath()
  ctx.arc(cx, cy, r, 0, Math.PI * 2)
  ctx.moveTo(cx, cy - r * 0.55)
  ctx.lineTo(cx, cy)
  ctx.lineTo(cx + r * 0.45, cy + r * 0.2)
  ctx.stroke()
}

/* -------------------------------------------------------------- parts */

/** The header: the week's art in slanted panels, darkened, the words over it. */
function header(ctx, model, images, font) {
  const f = SIZE.frame + 9
  const top = f
  const bottom = SIZE.headTop + SIZE.headH - 46
  const h = bottom - top
  const arts = weekArt(model).filter((a) => images.get(a.banner))
  ctx.save()
  ctx.beginPath()
  ctx.rect(f, top, W - 2 * f, h)
  ctx.clip()
  if (arts.length) {
    const slant = arts.length > 1 ? 36 : 0
    const width = (W - 2 * f) / arts.length
    arts.forEach((art, i) => {
      const x0 = f + i * width
      ctx.save()
      ctx.beginPath()
      ctx.moveTo(x0 + (i ? slant : -slant), top)
      const last = i === arts.length - 1
      ctx.lineTo(x0 + width + slant, top)
      ctx.lineTo(x0 + width + (last ? slant : -slant), bottom)
      ctx.lineTo(x0 - slant, bottom)
      ctx.closePath()
      ctx.clip()
      cover(ctx, images.get(art.banner), x0 - slant, top, width + 2 * slant, h, art.focus)
      ctx.restore()
    })
    // Gold seams between the panels.
    ctx.strokeStyle = 'rgba(251,191,36,0.7)'
    ctx.lineWidth = 3
    for (let i = 1; i < arts.length; i += 1) {
      const x0 = f + i * width
      ctx.beginPath()
      ctx.moveTo(x0 + slant, top)
      ctx.lineTo(x0 - slant, bottom)
      ctx.stroke()
    }
  } else {
    // No art this week: a gold glow and faint diagonal rules instead.
    ctx.strokeStyle = 'rgba(251,191,36,0.06)'
    ctx.lineWidth = 2
    for (let x = -h; x < W; x += 28) {
      ctx.beginPath()
      ctx.moveTo(x, bottom)
      ctx.lineTo(x + h, top)
      ctx.stroke()
    }
  }
  // Dark wash so the words read over any art.
  const wash = ctx.createLinearGradient(0, top, 0, bottom)
  wash.addColorStop(0, 'rgba(15,15,18,0.55)')
  wash.addColorStop(0.45, 'rgba(15,15,18,0.72)')
  wash.addColorStop(1, PAGE_TOP)
  ctx.fillStyle = wash
  ctx.fillRect(f, top, W - 2 * f, h)
  const glow = ctx.createRadialGradient(W / 2, top + h * 0.45, 10, W / 2, top + h * 0.45, W * 0.55)
  glow.addColorStop(0, 'rgba(251,191,36,0.20)')
  glow.addColorStop(1, 'rgba(251,191,36,0)')
  ctx.fillStyle = glow
  ctx.fillRect(f, top, W - 2 * f, h)
  ctx.restore()

  ctx.textAlign = 'center'
  ctx.textBaseline = 'alphabetic'
  ctx.shadowColor = 'rgba(0,0,0,0.75)'
  ctx.shadowBlur = 14

  // [PoU] PATH OF UNITY, spaced out, a diamond either side.
  ctx.font = font('brand')
  ctx.fillStyle = GOLD
  const brand = model.brand.toUpperCase()
  if ('letterSpacing' in ctx) ctx.letterSpacing = '6px'
  ctx.direction = 'ltr'
  ctx.fillText(brand, W / 2, 112)
  const bw = ctx.measureText(brand).width
  ctx.letterSpacing = '0px'
  ctx.direction = model.dir
  diamond(ctx, W / 2 - bw / 2 - 22, 103, 6, GOLD)
  diamond(ctx, W / 2 + bw / 2 + 18, 103, 6, GOLD)

  // The title in gold, light at the top, deep at the foot.
  ctx.font = font('title')
  const g = ctx.createLinearGradient(0, 130, 0, 220)
  g.addColorStop(0, '#fef3c7')
  g.addColorStop(0.5, GOLD)
  g.addColorStop(1, GOLD_DEEP)
  ctx.fillStyle = g
  fitText(ctx, model.title, W / 2, 214, W - 160)

  ctx.font = font('range')
  ctx.fillStyle = TEXT
  fitText(ctx, model.range, W / 2, 280, W - 160)
  ctx.shadowBlur = 0
  ctx.shadowColor = 'transparent'

  // The zone, in a pill with a clock.
  ctx.font = font('zone')
  const tw = Math.min(ctx.measureText(model.zone).width, W - 260)
  const pw = tw + 86
  const px = (W - pw) / 2
  const py = 312
  roundRect(ctx, px, py, pw, 52, 26)
  ctx.fillStyle = 'rgba(9,9,11,0.7)'
  ctx.fill()
  ctx.strokeStyle = 'rgba(251,191,36,0.8)'
  ctx.lineWidth = 2
  ctx.stroke()
  const rtl = model.dir === 'rtl'
  clockGlyph(ctx, rtl ? px + pw - 36 : px + 36, py + 26, 12, GOLD)
  ctx.fillStyle = GOLD_LIGHT
  ctx.textAlign = 'center'
  fitText(ctx, model.zone, rtl ? px + pw / 2 - 18 : px + pw / 2 + 18, py + 36, tw)

  divider(ctx, SIZE.headTop + SIZE.headH - 24, 320)
}

/** Text no wider than `max`: squeezed a little first, then cut. */
function fitText(ctx, text, x, y, max) {
  const w = ctx.measureText(text).width
  if (w <= max) {
    ctx.fillText(text, x, y)
  } else if (w <= max * 1.25) {
    ctx.fillText(text, x, y, max)
  } else {
    let s = Array.from(text)
    while (s.length && ctx.measureText(`${s.join('')}…`).width > max * 1.2) s = s.slice(0, -1)
    ctx.fillText(`${s.join('')}…`, x, y, max)
  }
}

/** An event's mark: its icon from the game in a ring of its color, or a medallion in that color. */
function mark(ctx, item, images, x, y, size) {
  const img = item.art && images.get(item.art.icon)
  const r = size / 2
  const cx = x + r
  const cy = y + r
  ctx.save()
  if (img) {
    ctx.beginPath()
    if (item.art.round) ctx.arc(cx, cy, r, 0, Math.PI * 2)
    else if (ctx.roundRect) ctx.roundRect(x, y, size, size, size * 0.22)
    else ctx.rect(x, y, size, size)
    ctx.fillStyle = '#0c0c0e'
    ctx.fill()
    ctx.save()
    ctx.clip()
    ctx.drawImage(img, x, y, size, size)
    ctx.restore()
    ctx.strokeStyle = item.color
    ctx.lineWidth = 3
    ctx.stroke()
  } else {
    ctx.beginPath()
    ctx.arc(cx, cy, r, 0, Math.PI * 2)
    ctx.fillStyle = `${item.color}2e`
    ctx.fill()
    ctx.strokeStyle = item.color
    ctx.lineWidth = 3
    ctx.stroke()
    diamond(ctx, cx, cy, r * 0.36, item.color)
  }
  ctx.restore()
}

function dayCard(ctx, model, box, lay, images, font, X) {
  const { s, rowsX, textX, nameX, timeW } = lay.columns
  const { cardX, cardW } = SIZE
  const { day } = box
  const rtl = model.dir === 'rtl'
  if (box.whole) {
    weekNone(ctx, model, box, font)
    return
  }

  // The card: zinc, a hairline, and a darker gold-tinted date column.
  roundRect(ctx, X(cardX, cardW), box.y, cardW, box.h, 18)
  const fill = ctx.createLinearGradient(0, box.y, 0, box.y + box.h)
  fill.addColorStop(0, '#26262a')
  fill.addColorStop(1, CARD)
  ctx.fillStyle = fill
  ctx.fill()
  ctx.save()
  ctx.clip()

  ctx.fillStyle = day.weekend ? 'rgba(251,191,36,0.13)' : 'rgba(251,191,36,0.07)'
  ctx.fillRect(X(cardX, s.dateW), box.y, s.dateW, box.h)
  ctx.fillStyle = 'rgba(251,191,36,0.55)'
  ctx.fillRect(X(cardX + s.dateW - 2, 2), box.y, 2, box.h)

  // The game's banner on the far side of each row that has art, faded into the card.
  if (!lay.compact) {
    for (const row of box.rows) {
      const img = row.item.art && images.get(row.item.art.banner)
      if (!img) continue
      const bw = 330
      const bx = cardX + cardW - bw
      const by = box.y + row.y
      cover(ctx, img, X(bx, bw), by, bw, row.h, row.item.art.focus)
      const [from, to] = [X(bx), X(bx + bw)]
      const fade = ctx.createLinearGradient(from, 0, to, 0)
      fade.addColorStop(0, CARD)
      fade.addColorStop(0.55, 'rgba(35,35,38,0.72)')
      fade.addColorStop(1, 'rgba(35,35,38,0.35)')
      ctx.fillStyle = fade
      ctx.fillRect(X(bx, bw), by, bw, row.h)
    }
  }

  // Rows: a hairline between them, a bar of the event's color at the start.
  box.rows.forEach((row, i) => {
    const y = box.y + row.y
    if (i) {
      ctx.fillStyle = 'rgba(255,255,255,0.07)'
      ctx.fillRect(X(rowsX + 12, cardW - s.dateW - 24), y, cardW - s.dateW - 24, 1)
    }
    ctx.fillStyle = row.item.color
    roundRect(ctx, X(rowsX + 6, 6), y + 12, 6, row.h - 24, 3)
    ctx.fill()
  })
  ctx.restore()

  ctx.strokeStyle = LINE
  ctx.lineWidth = 1.5
  roundRect(ctx, X(cardX, cardW), box.y + 0.75, cardW, box.h - 1.5, 18)
  ctx.stroke()

  ctx.textAlign = 'center'
  const dc = X(cardX + s.dateW / 2)
  if (box.empty || lay.compact) {
    // One line: weekday and date side by side.
    const mid = box.y + Math.min(box.h, box.empty ? box.h : s.minRow) / 2
    ctx.font = font('ewk')
    ctx.fillStyle = GOLD
    const wk = day.weekday
    ctx.font = font('edate')
    const dw = ctx.measureText(day.date).width
    ctx.font = font('ewk')
    const ww = Math.min(ctx.measureText(wk).width, s.dateW - dw - 30)
    const total = ww + 10 + dw
    const startX = dc - total / 2
    ctx.textAlign = 'left'
    ctx.direction = 'ltr'
    // Weekday first in reading order: on the right in Arabic.
    const [wx, nx] = rtl ? [startX + dw + 10, startX] : [startX, startX + ww + 10]
    ctx.fillText(wk, wx, mid + 9, ww)
    ctx.font = font('edate')
    ctx.fillStyle = TEXT
    ctx.fillText(day.date, nx, mid + 12)
    ctx.direction = model.dir
  } else {
    // Weekday, the date large, the month, together in the column's middle.
    const mid = box.y + box.h / 2
    ctx.font = font('weekday')
    ctx.fillStyle = GOLD
    ctx.fillText(day.weekday, dc, mid - 40, s.dateW - 24)
    ctx.font = font('date')
    ctx.fillStyle = TEXT
    ctx.fillText(day.date, dc, mid + 22)
    ctx.font = font('month')
    ctx.fillStyle = MUTED
    ctx.fillText(day.month, dc, mid + 58, s.dateW - 24)
  }

  ctx.textAlign = 'start'
  if (box.empty) {
    ctx.font = font('none')
    ctx.fillStyle = MUTED
    ctx.fillText(model.none, X(rowsX + s.padX + 8), box.y + box.h / 2 + 9)
    return
  }

  for (const row of box.rows) {
    const y = box.y + row.y
    if (lay.compact) {
      const line = y + row.h / 2
      const lift = row.note ? s.noteLine / 2 : 0
      ctx.font = font('cwhen')
      ctx.fillStyle = GOLD_LIGHT
      ctx.fillText(row.when, X(rowsX + s.padX), line - lift + 10)
      mark(ctx, row.item, images, X(rowsX + s.padX + timeW + s.timeGap, s.icon), line - s.icon / 2, s.icon)
      ctx.font = font('cname')
      ctx.fillStyle = TEXT
      ctx.fillText(row.lines[0], X(nameX), line - lift + 10)
      if (row.note) {
        ctx.font = font('cnote')
        ctx.fillStyle = NOTE
        ctx.fillText(row.note, X(nameX), line - lift + 10 + s.noteLine)
      }
      continue
    }
    const content = row.lines.length * s.nameLine + s.whenLine + (row.note ? s.noteLine : 0)
    let ty = y + (row.h - content) / 2
    mark(ctx, row.item, images, X(rowsX + s.padX + 6, s.icon), y + row.h / 2 - s.icon / 2, s.icon)
    ctx.shadowColor = 'rgba(0,0,0,0.85)'
    ctx.shadowBlur = 6
    ctx.font = font('name')
    ctx.fillStyle = TEXT
    for (const text of row.lines) {
      ctx.fillText(text, X(textX + 6), ty + s.nameLine - 10)
      ty += s.nameLine
    }
    ctx.font = font('when')
    ctx.fillStyle = GOLD_LIGHT
    ctx.fillText(row.when, X(textX + 6), ty + s.whenLine - 10)
    ty += s.whenLine
    if (row.note) {
      ctx.font = font('note')
      ctx.fillStyle = NOTE
      ctx.fillText(row.note, X(textX + 6), ty + s.noteLine - 9)
    }
    ctx.shadowBlur = 0
    ctx.shadowColor = 'transparent'
  }
}

/** The one card of a week with nothing on, when empty days are left out. */
function weekNone(ctx, model, box, font) {
  const { cardX, cardW } = SIZE
  roundRect(ctx, cardX, box.y, cardW, box.h, 18)
  ctx.fillStyle = CARD
  ctx.fill()
  ctx.strokeStyle = 'rgba(251,191,36,0.45)'
  ctx.lineWidth = 1.5
  ctx.stroke()
  const mid = box.y + box.h / 2
  diamond(ctx, W / 2, mid - 30, 8, GOLD)
  ctx.textAlign = 'center'
  ctx.font = font('range')
  ctx.fillStyle = MUTED
  fitText(ctx, model.weekNone, W / 2, mid + 28, cardW - 80)
}

function footer(ctx, model, height, font) {
  const top = height - SIZE.footH
  divider(ctx, top + 46, 260)
  ctx.textAlign = 'center'
  ctx.font = font('site')
  ctx.fillStyle = GOLD
  ctx.direction = 'ltr'
  ctx.fillText(model.site, W / 2, top + 108)
  ctx.direction = model.dir
  ctx.font = font('foot')
  ctx.fillStyle = MUTED
  fitText(ctx, model.zoneLine, W / 2, top + 150, W - 160)
}

/**
 * The picture, as a canvas `W` wide and as tall as the week needs. `family`
 * defaults to the page's font stack.
 */
export async function drawWeek(model, { family = pageFont(), locale } = {}) {
  const sample = [model.title, model.range, model.zone, model.none, ...model.days.flatMap((d) => [d.weekday, d.month, ...d.items.map((i) => i.name)])].join(' ')
  const [, images] = await Promise.all([loadFonts(family, sample), loadArt(model)])

  const canvas = document.createElement('canvas')
  const ctx = canvas.getContext('2d')
  const font = (kind) => `${FONTS[kind][0]} ${FONTS[kind][1]}px ${family}`
  const measure = (text, kind) => {
    ctx.font = font(kind)
    return ctx.measureText(text).width
  }
  const lay = layoutWeek(model, measure, { locale })

  canvas.width = W
  canvas.height = lay.height
  // Setting the size resets the context, so its state is set after.
  const rtl = model.dir === 'rtl'
  ctx.direction = rtl ? 'rtl' : 'ltr'
  /* Logical x (from the start side) to the canvas: a box `w` wide, or a
     point when `w` is left out. */
  const X = (x, w = 0) => (rtl ? W - x - w : x)

  const bg = ctx.createLinearGradient(0, 0, 0, lay.height)
  bg.addColorStop(0, PAGE_TOP)
  bg.addColorStop(1, PAGE_FOOT)
  ctx.fillStyle = bg
  ctx.fillRect(0, 0, W, lay.height)

  header(ctx, model, images, font)
  for (const box of lay.days) dayCard(ctx, model, box, lay, images, font, X)
  footer(ctx, model, lay.height, font)
  frame(ctx, lay.height)
  return canvas
}

/** The canvas as a PNG blob. */
export const toPng = (canvas) =>
  new Promise((resolve, reject) => canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('toBlob'))), 'image/png'))

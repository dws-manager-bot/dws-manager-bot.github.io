/*
 * Where every member's shelter goes around Frankenstein.
 *
 * A port of pou-rocks.github.io's hive engine, which grew out of a Python
 * script (draw_hive_map.py); its results are kept exactly, ties included, so a
 * map drawn here is the map the alliance already knows. Coordinates are canvas
 * pixels at 30 px a tile, centered on Frankenstein, with y growing downward.
 *
 * The idea: lay out more candidate cells than needed in the chosen shape, keep
 * the innermost N, rank each kept cell by how exposed it is, and rank members
 * by how much they belong on the outside (asked for it, then growth, BGB CP,
 * Industry level, total CP). Stick groups are placed as touching clusters; spreading
 * pushes the strongest groups and members out toward separate corners.
 */

export const TILE = 30
export const SHELTER = 3 * TILE
export const FRANKENSTEIN = 4 * TILE
const LANE = 2 * TILE
const HALF_GRID = 9

export const MARGIN = 40
export const TITLE_HEIGHT = 72
export const LEGEND_HEIGHT = 64

/* ---------- v1-s6: the square, with the Jörmungandr Altar ----------
   Season 6 adds a second alliance object, the Jörmungandr Altar (the "snake
   pit"), which the game sizes from the snake's monster row: 3×3, like a
   shelter. v1's opening round Frankenstein is 8×8, and a 3-tile Altar next to
   a 4-tile Frankenstein always leaves a free 3×3 beside it, room for an enemy
   to teleport in. So v1-s6 is v1, the same cells and the same members in them,
   with the south-east quarter slid one tile north (that half of the east-west
   lane narrows to one tile), Frankenstein two tiles west of the formation's
   middle, and the Altar east of it, a tile apart. Every gap left is at most two
   tiles across. Coordinates stay centered on Frankenstein, as everywhere here. */
export const V1_S6 = '1-s6'
export const ALTAR = 3 * TILE
/** v1-s6's Altar middle, unturned: 4.5 tiles east of Frankenstein's, half a tile north. */
export const S6_ALTAR = [4.5 * TILE, -0.5 * TILE]

/* ---------- v2-s6: the square with one-tile lanes, and the Altar ----------
   The same square, but every lane between the quarters is one tile wide, so
   it is tighter all round. Frankenstein's 4×4 takes the north-west inner
   shelter's place and the tile where the lanes cross; the Altar takes the
   north-east inner shelter's place, right beside it. Two shelters' places go,
   and the only empty ground inside is the lanes. A one-tile lane cannot run
   through Frankenstein's middle, so the lattice is laid out on the
   formation's own middle and moved onto Frankenstein's at the end. */
export const V2_S6 = '2-s6'

/* ---------- v3-s6: v2-s6 without the Altar ----------
   The Jörmungandr Altar is gone, and its place would be a free 3×3 right
   inside the hive. Every shelter stays where v2-s6 has it; Frankenstein's 4×4
   moves one tile east, onto the north lane, so it covers the lane crossing and
   part of both north inner places. What is left of them is one tile wide on
   the west and two on the east, joined to the lanes: no room for a shelter. */
export const V3_S6 = '3-s6'

/* Per Season 6 layout: the lane, where the lattice puts Frankenstein and the
   Altar on its own middle (v2-s6, v3-s6; v1-s6 keeps v1's opening), and `place`, from
   the lattice's middle to Frankenstein's. */
const S6 = {
  [V1_S6]: {
    lane: 2 * TILE,
    altar: S6_ALTAR,
    place: ([x, y]) => [x + 2 * TILE, x > 0 && y > 0 ? y - TILE : y],
  },
  [V2_S6]: {
    lane: TILE,
    frankensteinOnLattice: [-1.5 * TILE, -1.5 * TILE],
    altarOnLattice: [2 * TILE, -2 * TILE],
    altar: [3.5 * TILE, -0.5 * TILE],
    place: ([x, y]) => [x + 1.5 * TILE, y + 1.5 * TILE],
  },
  [V3_S6]: {
    lane: TILE,
    frankensteinOnLattice: [-0.5 * TILE, -1.5 * TILE],
    place: ([x, y]) => [x + 0.5 * TILE, y + 1.5 * TILE],
  },
}

/** The Altar's middle for `version`, unturned, or null for a layout without one. */
export const altarOf = (version) => S6[version]?.altar ?? null

/** A Season 6 layout's cells, moved from its lattice onto Frankenstein; other layouts' as they are. */
const latticeFor = (version, cells) => (S6[version] ? cells.map(S6[version].place) : cells)

export const VERSIONS = [1, V1_S6, V2_S6, V3_S6, 2, 3, 4, 5, 6, 7, 8, 9]
export const SHAPE_KEYS = {
  1: 'square', [V1_S6]: 'square', [V2_S6]: 'square', [V3_S6]: 'square', 2: 'gap_square', 3: 'diamond', 4: 'circle', 5: 'heart',
  6: 'cat_face', 7: 'middle_finger', 8: 'skull', 9: 'snowflake',
}

/** True when 3×3 things centered at `a` and `b` overlap. */
const overlaps3 = (a, b) => Math.max(Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])) < SHELTER - 0.01

/** The canvas for `cells`, with the Altar inside it too. */
export const frameWith = (cells, altar) => (altar ? { ...frame([...cells, altar]), farthest: frame(cells).farthest } : frame(cells))

const GAP_SQUARE = 2
const DIAMOND = 3
const CIRCLE = 4

// Two cells count as touching within these distances, center to center.
const TOUCHING = (1.5 * SHELTER) ** 2
const EDGE_TO_EDGE = (1.2 * SHELTER) ** 2

/* pou-rocks keeps every shelter within 24 tiles of Frankenstein's center: a
   corner of a plain lattice that reaches past it moves into the spare slots
   of the rows above the formation instead. */
const REACH = 24
const LOWEST_ROW = -1800

const round1 = (v) => Math.round(v * 10) / 10
const keyOf = (c) => `${round1(c[0])},${round1(c[1])}`
const distance2 = (a, b) => (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
const radius2 = (c) => c[0] ** 2 + c[1] ** 2
const chebyshev = (c) => Math.max(Math.abs(c[0]), Math.abs(c[1]))
const manhattan = (c) => Math.abs(c[0]) + Math.abs(c[1])
const tilesOut = (c) => Math.hypot(c[0], c[1]) / TILE + 1.5

/** Arrays compared element by element, ascending. */
export function compareTuples(a, b) {
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] < b[i]) return -1
    if (a[i] > b[i]) return 1
  }
  return 0
}

/* ---------- the drawn shapes ----------
   Each takes a point scaled so the shape spans roughly -1..1, y pointing up,
   and says whether it is inside. */

const HEART = (() => {
  const points = Array.from({ length: 144 }, (_, i) => (2 * i * Math.PI) / 144).map((t) => [
    10 * Math.sin(t) ** 3,
    13 * Math.cos(t) - 5 * Math.cos(2 * t) - 2 * Math.cos(3 * t) - Math.cos(4 * t),
  ])
  const middle = points.reduce((sum, p) => sum + p[1], 0) / points.length
  return points.map(([x, y]) => [x, y - middle])
})()

function inPolygon(x, y, polygon) {
  let inside = false
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i, i += 1) {
    const [xi, yi] = polygon[i]
    const [xj, yj] = polygon[j]
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}

function inTriangle(x, y, a, b, c) {
  const d1 = (x - b[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (y - b[1])
  const d2 = (x - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (y - c[1])
  const d3 = (x - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (y - a[1])
  const negative = d1 < 0 || d2 < 0 || d3 < 0
  const positive = d1 > 0 || d2 > 0 || d3 > 0
  return !(negative && positive)
}

const inCircle = (x, y, cx, cy, r) => (x - cx) ** 2 + (y - cy) ** 2 <= r * r

const SHAPES = {
  5: (x, y) => inPolygon(x, y, HEART),
  6: (x, y) =>
    x * x + y * y <= 1 ||
    inTriangle(x, y, [-0.8, 0.25], [-1, 1.3], [-0.15, 0.8]) ||
    inTriangle(x, y, [0.8, 0.25], [1, 1.3], [0.15, 0.8]),
  7: (x, y) =>
    (x >= -0.25 && x <= 0.25 && y >= 0.05 && y <= 1) || // the finger
    inCircle(x, y, 0, 1, 0.25) || // its tip
    (x >= -0.72 && x <= 0.72 && y >= -0.95 && y <= 0.12) || // the fist
    inCircle(x, y, -0.44, 0.2, 0.3) ||
    inCircle(x, y, 0.44, 0.2, 0.3) ||
    inCircle(x, y, 0.74, 0, 0.24) ||
    inCircle(x, y, -0.74, -0.14, 0.3), // the thumb
  8: (x, y) => {
    const eye = inCircle(x, y, 0.34, 0.28, 0.24) || inCircle(x, y, -0.34, 0.28, 0.24)
    const nose = inTriangle(x, y, [0, -0.06], [-0.11, 0.16], [0.11, 0.16])
    if (eye || nose) return false
    if (y >= -0.25) return (x * x) / 0.8464 + (y - 0.1) ** 2 / 1.1025 <= 1 // the cranium
    const jaw = y >= -1 && y <= -0.25 && Math.abs(x) <= 0.62
    const toothGap = y <= -0.62 && Math.abs(Math.abs(x) - 0.21) <= 0.05
    return jaw && !toothGap
  },
  9: (x, y) => {
    const r = Math.hypot(x, y)
    if (r <= 0.26) return true
    if (r > 0.92) return false
    // Six arms: how far, in degrees, this point is from the nearest one.
    const angle = ((((180 * Math.atan2(y, x)) / Math.PI) % 60) + 60) % 60
    const off = Math.min(angle, 60 - angle)
    return off <= 13 * (1 - 0.35 * r) ||
      (r >= 0.34 && r <= 0.58 && off <= 27) ||
      (r >= 0.64 && r <= 0.84 && off <= 18)
  },
}

/** How far out a cell sits relative to the shape's edge along its own ray: 1 is on it. */
function gauge(cell, inside) {
  const x = cell[0]
  const y = -cell[1]
  const r = Math.hypot(x, y)
  if (r < 1e-9) return 0
  const ux = x / r
  const uy = y / r
  let lo = 0
  let hi = 64
  for (let i = 0; i < 30; i += 1) {
    const mid = (lo + hi) / 2
    if (inside(mid * ux, mid * uy)) lo = mid
    else hi = mid
  }
  return r / Math.max(lo, 1e-6)
}

/* ---------- candidate cells ---------- */

/** Every place a shelter could stand, in the order ties are later broken. */
function candidateCells(version) {
  const cells = []
  if (version === GAP_SQUARE) {
    // A one-tile gap after every second shelter, mirrored about the center.
    const steps = [SHELTER + TILE, SHELTER]
    const along = []
    for (let at = 1.5 * TILE, k = 0; at < HALF_GRID * (SHELTER + TILE); k += 1) {
      along.push(at)
      at += steps[k % 2]
    }
    const axis = along.map((p) => -p).concat(along).sort((a, b) => a - b)
    for (const x of axis) for (const y of axis) cells.push([x, y])
  } else {
    // Four quadrants of shelters packed edge to edge, with a two-tile lane
    // along each axis (one tile in v2-s6).
    const lane = S6[version]?.lane ?? LANE
    for (const sx of [-1, 1]) {
      for (const sy of [-1, 1]) {
        for (let kx = 0; kx < HALF_GRID; kx += 1) {
          for (let ky = 0; ky < HALF_GRID; ky += 1) {
            cells.push([sx * (lane / 2 + (kx + 0.5) * SHELTER), sy * (lane / 2 + (ky + 0.5) * SHELTER)])
          }
        }
      }
    }
  }
  const { frankensteinOnLattice: f, altarOnLattice: a } = S6[version] || {}
  if (f) {
    // Off the lattice's middle: leave out exactly what Frankenstein and the Altar cover.
    const reach = (FRANKENSTEIN + SHELTER) / 2 - 0.01
    return cells.filter((c) => !(Math.abs(c[0] - f[0]) < reach && Math.abs(c[1] - f[1]) < reach) && !(a && overlaps3(c, a)))
  }
  const clear = FRANKENSTEIN / 2 + SHELTER / 2 + 4
  return cells.filter((c) => !(Math.abs(c[0]) < clear && Math.abs(c[1]) < clear))
}

/**
 * The `count` cells the formation is made of, innermost first, and how far
 * out each sits on the shape's own scale (empty unless the shape is drawn).
 */
function chooseCells(version, count) {
  let cells = candidateCells(version)
  const shapeGauge = new Map()
  const inside = SHAPES[version]
  if (version === DIAMOND) {
    cells.sort((a, b) => compareTuples([manhattan(a), -radius2(a)], [manhattan(b), -radius2(b)]))
  } else if (version === CIRCLE) {
    cells.sort((a, b) => radius2(a) - radius2(b))
  } else if (inside) {
    // Grow the shape until it holds everyone, then fill from its middle out.
    const holds = (scale) => cells.reduce((n, c) => n + (inside(c[0] / scale, -c[1] / scale) ? 1 : 0), 0)
    let lo = 1
    let hi = 2 * Math.max(...cells.map(chebyshev)) + 1
    for (let i = 0; i < 40; i += 1) {
      const mid = (lo + hi) / 2
      if (holds(mid) >= count) hi = mid
      else lo = mid
    }
    const within = cells.filter((c) => inside(c[0] / hi, -c[1] / hi))
    const without = cells.filter((c) => !inside(c[0] / hi, -c[1] / hi))
    const byGauge = (a, b) => gauge(a, inside) - gauge(b, inside)
    within.sort(byGauge)
    without.sort(byGauge)
    cells = within.concat(without).slice(0, count)
    for (const c of cells) shapeGauge.set(keyOf(c), gauge(c, inside))
  } else {
    cells.sort((a, b) => compareTuples([chebyshev(a), -radius2(a)], [chebyshev(b), -radius2(b)]))
  }
  // A drawn shape has no spare cells: its outline is the point of it.
  const spare = inside ? [] : cells.slice(count)
  return { chosen: cells.slice(0, count), spare, shapeGauge }
}

/** Moves cells past REACH into spare slots above the formation, in place. */
function pullInFarCells(chosen, spare) {
  const far = chosen.filter((c) => tilesOut(c) > REACH)
  if (!far.length) return
  const topRows = chosen.filter((c) => c[1] < 0 && tilesOut(c) <= REACH).map((c) => c[1])
  let rowY = (topRows.length ? Math.min(...topRows) : 0) - SHELTER
  // Spare slots above the center, by row, nearest the middle first.
  const rows = new Map()
  for (const c of spare) {
    if (c[1] < 0 && tilesOut(c) <= REACH) {
      const y = round1(c[1])
      if (!rows.has(y)) rows.set(y, [])
      rows.get(y).push(c)
    }
  }
  for (const row of rows.values()) row.sort((a, b) => Math.abs(a[0]) - Math.abs(b[0]))
  for (const cell of far) {
    for (;;) {
      const row = rows.get(round1(rowY))
      if (row && row.length) {
        chosen.splice(chosen.indexOf(cell), 1)
        chosen.push(row.shift())
        break
      }
      if (rowY < LOWEST_ROW) break
      rowY -= SHELTER
    }
  }
}

/* ---------- members ---------- */

// Ascending: the member with the weakest claim to the outside comes first.
// Asked for it; then how far they have grown (total CP less troop CP, which a
// battle can spend and a week can refill); then BGB CP, industry level and,
// last, total CP. A member without `growth` counts as none.
const outerClaim = (m) => [m.outermost ? 1 : 0, m.growth || 0, m.bgbCp, m.level || 0, m.cp]
const byOuterClaim = (a, b) => compareTuples(outerClaim(a), outerClaim(b))
export const compareClaims = byOuterClaim

/**
 * Every member's cell, with what drawing it needs: the canvas size in CSS
 * pixels (W × H), the formation's bounds, `toPx` from formation to canvas,
 * and the farthest shelter in tiles.
 */
export function layoutHive(members, options) {
  const { version } = options
  const spreadTop = !!options.spreadTop
  const spreadIndustry = !!options.spreadIndustry
  const topCount = options.spreadTopN || 10
  const spreadLevel = options.spreadIndustryLvl || 8
  const count = members.length

  const { chosen: cells, spare, shapeGauge } = chooseCells(version, count)
  pullInFarCells(cells, spare)

  // How exposed a cell is: on the rim (no neighbor farther out along its own
  // axis), then how far out its ring is, then plain distance.
  const occupied = new Set(cells.map(keyOf))
  const lattice = [...new Set(cells.flatMap((c) => [round1(c[0]), round1(c[1])]))].sort((a, b) => a - b)
  function stepOut(v) {
    const beyond = lattice.filter((u) => Math.abs(u) > Math.abs(v) + 0.01 && u >= 0 === v >= 0)
    return beyond.length ? beyond.reduce((m, u) => (Math.abs(u) < Math.abs(m) ? u : m)) : null
  }
  function onRim(c) {
    const x = round1(c[0])
    const y = round1(c[1])
    const nx = stepOut(x)
    const ny = stepOut(y)
    const coveredX = Math.abs(x) >= Math.abs(y) && nx !== null && occupied.has(`${nx},${y}`)
    const coveredY = Math.abs(y) >= Math.abs(x) && ny !== null && occupied.has(`${x},${ny}`)
    return !(coveredX || coveredY)
  }
  function ring(c) {
    if (version === DIAMOND) return manhattan(c)
    if (version === CIRCLE) return radius2(c)
    if (SHAPES[version]) return shapeGauge.get(keyOf(c)) || 0
    return chebyshev(c)
  }
  const exposure = new Map()
  cells.forEach((c) => exposure.set(keyOf(c), [onRim(c) ? 1 : 0, ring(c), radius2(c)]))
  const exposureOf = (c) => exposure.get(keyOf(c))
  const byExposure = (a, b) => compareTuples(exposureOf(a), exposureOf(b))

  const innermostFirst = [...cells].sort(byExposure)
  const cellRanks = new Map()
  innermostFirst.forEach((c, i) => cellRanks.set(keyOf(c), i))
  const cellRank = (c) => cellRanks.get(keyOf(c))
  const memberRank = new Map()
  ;[...members].sort(byOuterClaim).forEach((m, i) => memberRank.set(m.id, i))

  const groups = new Map()
  const singles = []
  for (const m of members) {
    if (m.group) {
      if (!groups.has(m.group)) groups.set(m.group, [])
      groups.get(m.group).push(m)
    } else {
      singles.push(m)
    }
  }

  const free = cells.slice()
  const memberCell = new Map()
  const take = (c) => {
    const i = free.indexOf(c)
    if (i >= 0) free.splice(i, 1)
  }

  /* Cells that touch edge to edge, grown from a seed, each picked to sit as
     near as it can to the exposure rank its member would have had alone. */
  function findCluster(ranks, near) {
    const size = ranks.length
    const seeds = free.slice()
    const fromRank = (c) => Math.abs(cellRank(c) - ranks[0])
    if (near) seeds.sort((a, b) => distance2(a, near) - distance2(b, near) || fromRank(a) - fromRank(b))
    else seeds.sort((a, b) => fromRank(a) - fromRank(b))
    for (const seed of seeds) {
      const cluster = [seed]
      while (cluster.length < size) {
        const want = ranks[cluster.length]
        const next = free.filter((c) => !cluster.includes(c) && cluster.some((x) => distance2(c, x) <= EDGE_TO_EDGE))
        if (!next.length) break
        next.sort((a, b) => Math.abs(cellRank(a) - want) - Math.abs(cellRank(b) - want))
        cluster.push(next[0])
      }
      if (cluster.length === size) return cluster
    }
    return null
  }

  function placeGroup(group, near) {
    const strongestFirst = [...group].sort((a, b) => byOuterClaim(b, a))
    const ranks = strongestFirst.map((m) => memberRank.get(m.id))
    let cluster = findCluster(ranks, near || null)
    if (!cluster) {
      // No edge-to-edge cluster left: the nearest cells that still touch at a
      // corner, or failing that simply the nearest.
      const target = near || innermostFirst[ranks[0]]
      const nearest = free.slice().sort((a, b) => distance2(a, target) - distance2(b, target))
      cluster = []
      for (const c of nearest) {
        if (!cluster.length || Math.min(...cluster.map((x) => distance2(c, x))) <= TOUCHING) cluster.push(c)
        if (cluster.length === group.length) break
      }
      if (cluster.length < group.length) cluster = nearest.slice(0, group.length)
    }
    const outermostFirst = cluster.slice().sort((a, b) => cellRank(b) - cellRank(a))
    strongestFirst.forEach((m, i) => {
      memberCell.set(m.id, outermostFirst[i])
      take(outermostFirst[i])
    })
  }

  const strongestOf = (group) => group.reduce((best, m) => (byOuterClaim(m, best) > 0 ? m : best))
  const spreadGroups = new Set()
  const spreadSingles = new Set()
  const placedGroups = new Set()

  /* Whoever asked for the outside is placed before anything else, spread
     included: otherwise the spread units, placed first, take the rim and the
     members who asked get what is left. */
  const asked = (group) => group.some((m) => m.outermost)
  const askedGroups = [...groups.entries()]
    .filter(([, group]) => asked(group))
    .sort((a, b) => byOuterClaim(strongestOf(b[1]), strongestOf(a[1])))
  const askedSingles = singles.filter((m) => m.outermost).sort((a, b) => byOuterClaim(b, a))

  // A spread unit that asked keeps its bearing; the rest follow it, below.
  let spreadPlan = []
  if (spreadTop || spreadIndustry) {
    // A unit is a stick group or a member on their own: [best BGB CP, holds
    // someone at the spread level, members, group name or null].
    const units = []
    for (const [name, group] of groups) {
      units.push([Math.max(...group.map((m) => m.bgbCp)), group.some((m) => m.level === spreadLevel), group, name])
    }
    for (const m of singles) units.push([m.bgbCp, m.level === spreadLevel, [m], null])
    const seen = new Set()
    const spread = []
    const add = (unit) => {
      if (seen.has(unit[2])) return
      seen.add(unit[2])
      spread.push(unit)
    }
    if (spreadTop) [...units].sort((a, b) => b[0] - a[0]).slice(0, topCount).forEach(add)
    if (spreadIndustry) units.filter((u) => u[1]).forEach(add)
    spread.sort((a, b) => b[0] - a[0])

    if (spread.length) {
      // The first four go to the corners (the points, for a diamond), the
      // rest evenly round the circle between them.
      const corners = version === DIAMOND ? [0, 90, 180, 270] : version === CIRCLE ? [] : [45, 135, 225, 315]
      let bearings
      if (corners.length) {
        const cornered = Math.min(spread.length, corners.length)
        bearings = corners.slice(0, cornered)
        const rest = spread.length - cornered
        for (let i = 0; i < rest; i += 1) bearings.push((corners[0] + 45 + (360 * i) / rest) % 360)
      } else {
        bearings = Array.from({ length: spread.length }, (_, i) => (90 + (360 * i) / spread.length) % 360)
      }
      const far = 3 * Math.max(...cells.map(chebyshev))
      spreadPlan = spread.map(([, , group, name], i) => {
        const rad = (bearings[i] * Math.PI) / 180
        return { group, name, toward: [far * Math.cos(rad), -far * Math.sin(rad)] }
      })
    }
  }

  const placeSpread = ({ group, name, toward }) => {
    if (name !== null) {
      placeGroup(group, toward)
      spreadGroups.add(name)
      placedGroups.add(name)
    } else {
      let rim = free.filter((c) => exposure.get(keyOf(c))[0] === 1)
      if (!rim.length) rim = free
      const cell = rim.reduce((best, c) => (distance2(c, toward) < distance2(best, toward) ? c : best))
      memberCell.set(group[0].id, cell)
      take(cell)
      spreadSingles.add(group[0].id)
    }
  }

  spreadPlan.filter((u) => asked(u.group)).forEach(placeSpread)
  for (const [name, group] of askedGroups) {
    if (placedGroups.has(name)) continue
    placeGroup(group, null)
    placedGroups.add(name)
  }
  const outermostFree = free.slice().sort((a, b) => byExposure(b, a))
  askedSingles.filter((m) => !spreadSingles.has(m.id)).forEach((m, i) => {
    memberCell.set(m.id, outermostFree[i])
    take(outermostFree[i])
  })
  spreadPlan.filter((u) => !asked(u.group)).forEach(placeSpread)

  // The rest of the groups, the one with the strongest member first; then
  // everyone else, the weakest claim on the innermost cell.
  ;[...groups.entries()]
    .sort((a, b) => memberRank.get(strongestOf(b[1]).id) - memberRank.get(strongestOf(a[1]).id))
    .forEach(([name, group]) => {
      if (!placedGroups.has(name)) placeGroup(group, null)
    })
  const remaining = singles.filter((m) => !memberCell.has(m.id)).sort(byOuterClaim)
  const freeInnermostFirst = free.slice().sort(byExposure)
  remaining.forEach((m, i) => memberCell.set(m.id, freeInnermostFirst[i]))

  // Everything above ran on the lattice's own middle; a Season 6 layout moves it onto Frankenstein last.
  if (S6[version]) for (const [id, c] of memberCell) memberCell.set(id, S6[version].place(c))
  const altar = altarOf(version)
  const placed = members.map((m) => memberCell.get(m.id))

  return {
    memberCell,
    groups,
    ...frameWith(placed, altar),
    farthest: Math.max(...placed.map((c) => Math.hypot(c[0], c[1]))) / TILE + 1.5,
    altar,
    rotation: 0,
    version,
    N: count,
    total: members.reduce((sum, m) => sum + m.cp, 0),
  }
}

/**
 * The canvas a set of placed cells needs: the formation's bounds (Frankenstein
 * always inside them), the size in CSS pixels, `toPx` from formation to canvas,
 * and the farthest shelter in tiles.
 */
export function frame(cells) {
  const xs = cells.map((c) => c[0])
  const ys = cells.map((c) => c[1])
  const minx = Math.min(Math.min(...xs) - SHELTER / 2, -FRANKENSTEIN / 2)
  const maxx = Math.max(Math.max(...xs) + SHELTER / 2, FRANKENSTEIN / 2)
  const miny = Math.min(Math.min(...ys) - SHELTER / 2, -FRANKENSTEIN / 2)
  const maxy = Math.max(Math.max(...ys) + SHELTER / 2, FRANKENSTEIN / 2)
  return {
    W: Math.round(maxx - minx) + 2 * MARGIN,
    H: Math.round(maxy - miny) + 2 * MARGIN + TITLE_HEIGHT + LEGEND_HEIGHT,
    minx,
    maxx,
    miny,
    maxy,
    toPx: (x, y) => [x - minx + MARGIN, y - miny + MARGIN + TITLE_HEIGHT],
    fromPx: (x, y) => [x + minx - MARGIN, y + miny - MARGIN - TITLE_HEIGHT],
    farthest: cells.length ? Math.max(...cells.map((c) => Math.hypot(c[0], c[1]))) / TILE + 1.5 : 0,
  }
}

/* ---------- changing it by hand ----------
   After the layout has placed everyone, an admin can trade two members'
   shelters, or move one to empty ground. A swap moves nobody to a new cell,
   only exchanges two. A move puts one shelter on any whole-tile place that
   overlaps neither another shelter nor Frankenstein: the lanes are the admin's
   to keep or give up. The caller refits the canvas after a move. */

/** A shelter's middle, as the nearest place where it covers whole tiles. */
export function snapToTile(x, y) {
  // Frankenstein's 4×4 is centered on a tile corner, so a 3×3 shelter's middle
  // sits on a tile's middle: half a tile off the grid lines through it.
  const snap = (v) => (Math.round(v / TILE - 0.5) + 0.5) * TILE
  return [snap(x), snap(y)]
}

/**
 * True when member `id`'s shelter could stand at `cell` without overlapping
 * anything: another shelter, Frankenstein, or the Altar at `altar` if there is one.
 */
export function fitsAt(memberCell, id, cell, altar = null) {
  const clearOfFrankenstein = Math.max(Math.abs(cell[0]), Math.abs(cell[1])) >= (FRANKENSTEIN + SHELTER) / 2 - 0.01
  if (!clearOfFrankenstein) return false
  if (altar && overlaps3(cell, altar)) return false
  for (const [other, c] of memberCell) {
    if (other !== id && overlaps3(c, cell)) return false
  }
  return true
}

/**
 * Applies `edits`, in order, to `memberCell` in place. An edit is a swap, a
 * pair of member ids, or a move, { move: id, to: [x, y] }. A swap naming a
 * member who is not on the map is skipped, and so is a move that no longer
 * fits, the Altar at `altar` included.
 */
export function applySwaps(memberCell, edits, altar = null) {
  for (const edit of edits || []) {
    if (Array.isArray(edit)) {
      const [a, b] = edit
      if (a === b || !memberCell.has(a) || !memberCell.has(b)) continue
      const cell = memberCell.get(a)
      memberCell.set(a, memberCell.get(b))
      memberCell.set(b, cell)
    } else if (edit && memberCell.has(edit.move) && fitsAt(memberCell, edit.move, edit.to, altar)) {
      memberCell.set(edit.move, edit.to)
    }
  }
  return memberCell
}

export const isMove = (edit) => !Array.isArray(edit)

/** The id of the member whose shelter covers canvas point (x, y), in CSS pixels, or null. */
export function memberAt(layout, x, y) {
  const half = SHELTER / 2
  for (const [id, cell] of layout.memberCell) {
    const [px, py] = layout.toPx(...cell)
    if (Math.abs(x - px) <= half && Math.abs(y - py) <= half) return id
  }
  return null
}

/* ---------- turning the formation ----------
   The whole formation turns about Frankenstein's center, which stays put. The
   lattice is the same on all four sides of it, so a quarter turn lands every
   shelter on a cell of the same spacing, and no shelter's distance to
   Frankenstein changes: only the side the formation's extra rows face does. */

/** Clockwise, as the map is drawn (y grows downward). */
export const ROTATIONS = [0, 90, 180, 270]

export function turn([x, y], degrees) {
  if (degrees === 90) return [-y, x]
  if (degrees === 180) return [-x, -y]
  if (degrees === 270) return [y, -x]
  return [x, y]
}

/** Turns every shelter of `layout`, and the Altar, by `degrees` clockwise, in place, and refits the canvas. */
export function rotateLayout(layout, degrees) {
  if (!degrees) return layout
  for (const [id, cell] of layout.memberCell) layout.memberCell.set(id, turn(cell, degrees))
  if (layout.altar) layout.altar = turn(layout.altar, degrees)
  layout.rotation = ((layout.rotation || 0) + degrees) % 360
  return Object.assign(layout, frameWith([...layout.memberCell.values()], layout.altar))
}

/* ---------- a saved map ----------
   Apply saves where each member ended up, by player id, so the generator can
   pick an applied map up again exactly as it was, whatever the member table
   has done since. A member who has left leaves their cell empty; one who has
   joined since takes a free cell, the weakest claim the innermost, the way
   layoutHive places the members it has left over. */

/**
 * Moves every member with a `key` in `placement` ([[key, x, y], …], unturned)
 * back to that cell of `layout`, in place, and refits the canvas. Returns who
 * was put back, who is new, and how many saved shelters nobody now fills.
 */
export function restorePlacement(layout, members, placement) {
  const saved = new Map(placement.map(([key, x, y]) => [key, [x, y]]))
  const memberCell = new Map()
  const added = []
  for (const m of members) {
    const cell = m.key != null ? saved.get(m.key) : null
    if (cell) memberCell.set(m.id, cell)
    else added.push(m)
  }
  const keys = new Set(members.map((m) => m.key))
  const empty = placement.filter(([key]) => !keys.has(key)).map(([, x, y]) => [x, y])

  if (added.length) {
    const taken = [...memberCell.values()]
    const clearOf = (c) => Math.max(Math.abs(c[0]), Math.abs(c[1])) >= FRANKENSTEIN / 2 + SHELTER / 2
      && !(layout.altar && overlaps3(c, layout.altar))
      && taken.every((t) => !overlaps3(t, c))
    // The empty saved cells first, then the rest of the layout's lattice.
    const byRadius = (a, b) => radius2(a) - radius2(b) || a[1] - b[1] || a[0] - b[0]
    const lattice = latticeFor(layout.version, chooseCells(layout.version, members.length + placement.length).chosen)
    const candidates = [...empty.sort(byRadius), ...lattice.sort(byRadius)]
    for (const m of [...added].sort(byOuterClaim)) {
      const cell = candidates.find(clearOf)
      if (!cell) throw new Error(`No free shelter left for ${m.name}; redraw the layout instead.`)
      memberCell.set(m.id, cell)
      taken.push(cell)
    }
  }

  layout.memberCell = memberCell
  Object.assign(layout, frameWith(members.map((m) => memberCell.get(m.id)), layout.altar))
  const filled = new Set([...memberCell.values()].map(keyOf))
  return { kept: members.length - added.length, added, empty: empty.filter((c) => !filled.has(keyOf(c))).length }
}

/** What Apply saves: each member's cell, unturned, by player id. */
export function placementOf(memberCell, members) {
  return members
    .filter((m) => m.key != null && memberCell.has(m.id))
    .map((m) => {
      const [x, y] = memberCell.get(m.id)
      return [m.key, round1(x), round1(y)]
    })
}

/* ---------- Frankenstein's rally range ----------
   From the game's own data (build 1.250.672): a rally its leader launches from
   a shelter within 25 tiles of Frankenstein marches in a fixed 3 seconds. The
   client measures a straight line between two tiles' centers, 25 included.
   The shelter's tile is its middle one; which of Frankenstein's tiles is used
   is not certain. The game's code points at a corner tile of the 4×4, about
   2.1 tiles off its middle, but not which corner. So a shelter is "sure" when
   it is in range whichever corner that is, and "likely" when it is in range
   only counted from the middle. Only the rally leader's shelter matters:
   members joining a rally march to the leader, not to Frankenstein. */

export const RALLY_TILES = 25
export const RALLY_SURE = RALLY_TILES - Math.hypot(1.5, 1.5)

/** Tiles from a cell's middle to Frankenstein's. */
export const tilesFromFrankenstein = (c) => Math.hypot(c[0], c[1]) / TILE

/** 'sure', 'likely' or 'out', for a shelter at `c`. */
export function rallyReach(c) {
  const t = tilesFromFrankenstein(c)
  return t <= RALLY_SURE + 1e-9 ? 'sure' : t <= RALLY_TILES + 1e-9 ? 'likely' : 'out'
}

/**
 * The empty places on the layout's own lattice where one more shelter would
 * still be in rally range: clear of every shelter, of Frankenstein and of the
 * Altar, nearest first. Turned like the formation: a symmetric lattice is the
 * same either way, v1-s6's is not.
 */
export function spareInRange(layout) {
  const taken = [...layout.memberCell.values()]
  const clear = FRANKENSTEIN / 2 + SHELTER / 2
  let lattice = candidateCells(layout.version)
  if (S6[layout.version]) lattice = latticeFor(layout.version, lattice).map((c) => turn(c, layout.rotation || 0))
  return lattice
    .filter((c) => tilesFromFrankenstein(c) <= RALLY_TILES + 1e-9)
    .filter((c) => Math.max(Math.abs(c[0]), Math.abs(c[1])) >= clear)
    .filter((c) => !(layout.altar && overlaps3(c, layout.altar)))
    .filter((c) => taken.every((t) => !overlaps3(t, c)))
    .map((c) => ({ cell: c, tiles: tilesFromFrankenstein(c), reach: rallyReach(c) }))
    .sort((a, b) => a.tiles - b.tiles)
}

export { keyOf, round1 }

import { describe, it, expect } from 'vitest'
import roster from './fixtures/roster.csv?raw'
// Made by pou-rocks.github.io's own engine (chunk 57, module 59506) from
// roster.csv, so these tests hold the port to that site's results.
import expected from './fixtures/expected-layouts.json'
import {
  FRANKENSTEIN, RALLY_SURE, RALLY_TILES, ROTATIONS, S6_ALTAR, SHELTER, TILE, V1_S6, V2_S6, V3_S6, VERSIONS, altarOf, applySwaps,
  compareClaims, fitsAt, layoutHive, placementOf, rallyReach, restorePlacement, rotateLayout, spareInRange, turn,
} from './layout.js'
import { readMembers } from './sheet.js'

const members = readMembers(roster)

const OPTIONS = {
  spread: { spreadTop: true, spreadIndustry: true },
  plain: { spreadTop: false, spreadIndustry: false },
  top10: { spreadTop: true, spreadIndustry: false },
}

/** A roster of `count` members on their own, strongest first. */
const singles = (count) =>
  Array.from({ length: count }, (_, i) => ({
    id: i, name: `M${i}`, level: 8 - (i % 8), bgbCp: 1000 * (count - i), cp: 5000 * (count - i), outermost: false, group: null,
  }))

const cellsOf = (layout, list) => list.map((m) => layout.memberCell.get(m.id))

describe.each(VERSIONS)('version %s', (version) => {
  describe.each(Object.keys(OPTIONS))('%s', (name) => {
    const layout = layoutHive(members, { version, ...OPTIONS[name] })
    const cells = cellsOf(layout, members)

    it('places every member once', () => {
      expect(layout.N).toBe(members.length)
      expect(cells.every(Boolean)).toBe(true)
      expect(new Set(cells.map((c) => c.join())).size).toBe(members.length)
      expect(layout.total).toBe(members.reduce((sum, m) => sum + m.cp, 0))
    })

    it('never overlaps two shelters, or a shelter and Frankenstein', () => {
      for (let i = 0; i < cells.length; i += 1) {
        for (let j = i + 1; j < cells.length; j += 1) {
          const apart = Math.max(Math.abs(cells[i][0] - cells[j][0]), Math.abs(cells[i][1] - cells[j][1]))
          expect(apart).toBeGreaterThanOrEqual(SHELTER)
        }
        expect(Math.max(Math.abs(cells[i][0]), Math.abs(cells[i][1]))).toBeGreaterThanOrEqual((SHELTER + FRANKENSTEIN) / 2)
      }
    })

    // The gap square's blocks hold four, so a bigger group reaches across a
    // gap, diagonally at worst.
    const together = version === 2 ? 2 * (SHELTER + 30) ** 2 : (1.5 * SHELTER) ** 2

    it('keeps each stick group together', () => {
      for (const group of layout.groups.values()) {
        const own = cellsOf(layout, group)
        const reached = new Set([0])
        for (let grew = true; grew;) {
          grew = false
          own.forEach((c, i) => {
            if (reached.has(i)) return
            const near = [...reached].some((r) => (own[r][0] - c[0]) ** 2 + (own[r][1] - c[1]) ** 2 <= together)
            if (near) {
              reached.add(i)
              grew = true
            }
          })
        }
        expect(reached.size).toBe(group.length)
      }
    })

    // Where the member table says someone asked for the outside, they are placed before
    // the spread units, which pou-rocks' engine is not: the diamond, the circle and
    // v7 are the layouts where that moves someone, so those six are no longer its own.
    const movedForThoseWhoAsked = ['v3 spread', 'v3 top10', 'v4 spread', 'v4 top10', 'v7 spread', 'v7 top10'].includes(`v${version} ${name}`)
    // The Season 6 squares are ours, not pou-rocks'.
    it.skipIf(movedForThoseWhoAsked || version === V1_S6 || version === V2_S6 || version === V3_S6)("matches pou-rocks' own layout", () => {
      const want = expected[`v${version} ${name}`]
      expect(cells.map((c) => c.join()).join(' ')).toBe(want.cells)
      expect([layout.W, layout.H]).toEqual(want.size)
      expect(layout.farthest).toBe(want.farthest)
    })
  })

  it('places a large roster once each, with no overlaps', () => {
    const big = singles(140)
    const cells = cellsOf(layoutHive(big, { version, spreadTop: true, spreadIndustry: true }), big)
    expect(new Set(cells.map((c) => c.join())).size).toBe(big.length)
    const seen = new Set()
    for (const [x, y] of cells) {
      // Every shelter covers its own 3×3 tiles; none may be covered twice.
      for (let dx = -1; dx <= 1; dx += 1) {
        for (let dy = -1; dy <= 1; dy += 1) {
          const tile = `${Math.floor((x + dx * 30) / 30)},${Math.floor((y + dy * 30) / 30)}`
          expect(seen.has(tile)).toBe(false)
          seen.add(tile)
        }
      }
    }
  })
})

describe('the lattices', () => {
  const axis = (layout, list) => new Set(cellsOf(layout, list).flatMap((c) => c.map(Math.abs)))

  it('packs shelters edge to edge either side of a two-tile lane', () => {
    const lane = [...axis(layoutHive(members, { version: 1 }), members)].sort((a, b) => a - b)
    expect(lane.every((v) => (v - 30 - 45) % 90 === 0)).toBe(true)
  })

  it('leaves a one-tile gap after every second shelter in the gap square', () => {
    // From the center out: 45, then +120 (a shelter and the gap), +90, +120, …
    const lattice = [45, 165, 255, 375, 465, 585, 675, 795, 885, 1005]
    const gap = axis(layoutHive(members, { version: 2 }), members)
    expect([...gap].every((v) => lattice.includes(v))).toBe(true)
  })
})

describe('reach', () => {
  it('pulls a square corner past 24 tiles in to the rows above', () => {
    // 97 shelters leave one corner of the square past 24 tiles; 95 do not.
    const corner = layoutHive(singles(97), { version: 1 })
    expect(corner.farthest).toBeLessThanOrEqual(24)
    const cells = cellsOf(corner, singles(97))
    expect(Math.min(...cells.map((c) => c[1]))).toBeLessThan(-Math.max(...cells.map((c) => c[1])))
  })

  it('leaves a drawn shape its outline', () => {
    expect(layoutHive(singles(140), { version: 6 }).farthest).toBeGreaterThan(24)
  })
})

describe('who has the strongest claim to the outside', () => {
  const m = (name, fields) => ({ name, level: 1, bgbCp: 0, cp: 0, growth: 0, outermost: false, ...fields })
  const strongestFirst = (list) => [...list].sort((a, b) => compareClaims(b, a)).map((x) => x.name)

  it('asked for it, then growth, then BGB CP, then industry level, then total CP', () => {
    const list = [
      m('cp', { cp: 9e9 }),
      m('level', { level: 8, cp: 1 }),
      m('bgb', { bgbCp: 5e8, level: 1 }),
      m('growth', { growth: 1e9 }),
      m('asked', { outermost: true }),
    ]
    expect(strongestFirst(list)).toEqual(['asked', 'growth', 'bgb', 'level', 'cp'])
  })

  it('puts growth before BGB CP even when BGB CP is far higher', () => {
    expect(strongestFirst([m('rich', { bgbCp: 9e9 }), m('grown', { growth: 1 })])).toEqual(['grown', 'rich'])
  })

  it('counts a member with no growth figure as none', () => {
    const bare = { name: 'bare', level: 1, bgbCp: 5, cp: 5, outermost: false }
    expect(strongestFirst([bare, m('zero', { bgbCp: 4 })])).toEqual(['bare', 'zero'])
  })
})

describe('members who asked for the outside', () => {
  const ring = (c) => Math.max(Math.abs(c[0]), Math.abs(c[1]))

  /* Ten strong groups of three that the spread would send to the rim, and a few
     weaker members who asked for it, alone and in a pair. */
  const roster = () => {
    const list = []
    const add = (fields) => list.push({ id: list.length, level: 5, bgbCp: 1, cp: 1, growth: 0, outermost: false, group: null, ...fields })
    for (let g = 0; g < 10; g += 1) {
      for (let k = 0; k < 3; k += 1) add({ name: `S${g}${k}`, bgbCp: 9e8 - g * 1e6 - k, cp: 2e9, growth: 1e9, group: `strong${g}` })
    }
    for (let i = 0; i < 4; i += 1) add({ name: `Alone${i}`, bgbCp: 100 + i, outermost: true })
    add({ name: 'PairA', bgbCp: 50, outermost: true, group: 'pair' })
    add({ name: 'PairB', bgbCp: 49, group: 'pair' })
    for (let i = 0; i < 30; i += 1) add({ name: `Rest${i}`, bgbCp: 10 + i })
    return list
  }

  it.each([[1, true, true], [1, true, false], [1, false, true], [2, true, true], [3, true, true], [4, true, true]])(
    'sit on the outermost ring in v%i (spread top %s, spread Lv8 %s)', (version, spreadTop, spreadIndustry) => {
      const list = roster()
      const layout = layoutHive(list, { version, spreadTop, spreadIndustry })
      const all = list.map((m) => ring(layout.memberCell.get(m.id)))
      const farthest = Math.max(...all)
      for (const m of list.filter((x) => x.outermost)) {
        expect(ring(layout.memberCell.get(m.id)), m.name).toBe(farthest)
      }
    },
  )
})

describe('turning the formation', () => {
  const dist = (c) => Math.hypot(c[0], c[1])
  it.each(ROTATIONS)('keeps Frankenstein, every distance and every gap at %i°', (degrees) => {
    for (const version of VERSIONS) {
      const layout = layoutHive(members, { version, spreadTop: true, spreadIndustry: true })
      const before = new Map(layout.memberCell)
      rotateLayout(layout, degrees)
      for (const m of members) {
        expect(dist(layout.memberCell.get(m.id))).toBeCloseTo(dist(before.get(m.id)), 6)
      }
      const cells = [...layout.memberCell.values()]
      for (let i = 0; i < cells.length; i += 1) {
        expect(Math.max(Math.abs(cells[i][0]), Math.abs(cells[i][1]))).toBeGreaterThanOrEqual((FRANKENSTEIN + SHELTER) / 2)
        for (let j = i + 1; j < cells.length; j += 1) {
          expect(Math.max(Math.abs(cells[i][0] - cells[j][0]), Math.abs(cells[i][1] - cells[j][1]))).toBeGreaterThanOrEqual(SHELTER)
        }
      }
      // Frankenstein is still inside the canvas, and so is every shelter.
      const [fx, fy] = layout.toPx(0, 0)
      expect(fx).toBeGreaterThan(0)
      expect(fy).toBeGreaterThan(0)
    }
  })

  it('turns clockwise as drawn: right goes to the bottom', () => {
    expect(turn([10, 0], 90)).toEqual([-0, 10])
    expect(turn([10, 0], 180)).toEqual([-10, -0])
    expect(turn([10, 0], 270)).toEqual([0, -10])
  })

  it('puts the extra rows of the square on the side it is turned to', () => {
    const big = singles(99)
    const layout = layoutHive(big, { version: 1 })
    const above = [...layout.memberCell.values()].filter((c) => c[1] < 0).length
    rotateLayout(layout, 90)
    const right = [...layout.memberCell.values()].filter((c) => c[0] > 0).length
    expect(right).toBe(above)
    expect(above).toBeGreaterThan(49)
  })
})

describe('an applied map loaded back', () => {
  const keyed = singles(30).map((m) => ({ ...m, key: `p${m.id}` }))
  const saved = () => {
    const layout = layoutHive(keyed, { version: 1 })
    applySwaps(layout.memberCell, [[0, 29], [3, 17]])
    return { layout, placement: placementOf(layout.memberCell, keyed) }
  }

  it('puts everyone back exactly where they were, whatever the table says now', () => {
    const { layout, placement } = saved()
    // Their numbers have changed since: a fresh layout would move them.
    const now = keyed.map((m) => ({ ...m, cp: m.cp * (m.id % 3 === 0 ? 3 : 1) }))
    const again = layoutHive(now, { version: 1 })
    const r = restorePlacement(again, now, placement)
    expect(r).toMatchObject({ kept: 30, added: [], empty: 0 })
    for (const m of now) expect(again.memberCell.get(m.id)).toEqual(layout.memberCell.get(m.id))
  })

  it('finds members by player id, not by their place in the table', () => {
    const { layout, placement } = saved()
    const reordered = [...keyed].reverse().map((m, i) => ({ ...m, id: i, name: `${m.name}!` }))
    const again = layoutHive(reordered, { version: 1 })
    restorePlacement(again, reordered, placement)
    for (const m of reordered) expect(again.memberCell.get(m.id)).toEqual(layout.memberCell.get(Number(m.key.slice(1))))
  })

  it('leaves a leaver’s shelter empty, and gives a newcomer a free one', () => {
    const { placement } = saved()
    const now = keyed.filter((m) => m.key !== 'p5' && m.key !== 'p6')
      .concat([{ ...singles(1)[0], id: 100, key: 'new', name: 'New' }])
    const again = layoutHive(now, { version: 1 })
    const r = restorePlacement(again, now, placement)
    expect(r.kept).toBe(28)
    expect(r.added.map((m) => m.name)).toEqual(['New'])
    expect(r.empty).toBe(1)
    const cells = now.map((m) => again.memberCell.get(m.id))
    for (let i = 0; i < cells.length; i += 1) {
      for (let j = i + 1; j < cells.length; j += 1) {
        expect(Math.max(Math.abs(cells[i][0] - cells[j][0]), Math.abs(cells[i][1] - cells[j][1]))).toBeGreaterThanOrEqual(SHELTER)
      }
    }
  })
})

describe('Frankenstein’s rally range', () => {
  it('is 25 tiles, sure inside 25 less the corner tile’s offset', () => {
    expect(RALLY_TILES).toBe(25)
    expect(RALLY_SURE).toBeCloseTo(22.879, 3)
    expect(rallyReach([22.8 * TILE, 0])).toBe('sure')
    expect(rallyReach([24 * TILE, 0])).toBe('likely')
    expect(rallyReach([25 * TILE, 0])).toBe('likely')
    expect(rallyReach([25.1 * TILE, 0])).toBe('out')
  })

  it('finds the square in range at 99, and the shapes that reach past it', () => {
    const reach = (version) => {
      const counts = { sure: 0, likely: 0, out: 0 }
      for (const c of layoutHive(singles(99), { version }).memberCell.values()) counts[rallyReach(c)] += 1
      return counts
    }
    expect(reach(1)).toEqual({ sure: 99, likely: 0, out: 0 })
    // A drawn shape keeps its outline, and the gap square its gaps: no pulling in.
    expect(reach(2).out).toBeGreaterThan(0)
    expect(reach(6).out).toBeGreaterThan(0)
  })

  it.each(ROTATIONS)('offers only empty lattice places in range, at %i°', (degrees) => {
    const layout = layoutHive(singles(99), { version: 1 })
    rotateLayout(layout, degrees)
    const spots = spareInRange(layout)
    expect(spots.length).toBeGreaterThan(0)
    const taken = [...layout.memberCell.values()]
    for (const { cell, tiles, reach } of spots) {
      expect(tiles).toBeLessThanOrEqual(RALLY_TILES)
      expect(reach).not.toBe('out')
      expect(Math.max(Math.abs(cell[0]), Math.abs(cell[1]))).toBeGreaterThanOrEqual((FRANKENSTEIN + SHELTER) / 2)
      for (const t of taken) expect(Math.max(Math.abs(t[0] - cell[0]), Math.abs(t[1] - cell[1]))).toBeGreaterThanOrEqual(SHELTER)
    }
    // The same number of places whichever way the formation faces.
    const plain = spareInRange(layoutHive(singles(99), { version: 1 }))
    expect(spots.length).toBe(plain.length)
  })
})

describe('the Season 6 squares, with the Jörmungandr Altar', () => {
  const T = TILE
  /** Every tile the shelters, Frankenstein (4×4) and the Altar (3×3) cover, as "x,y". */
  function covered(layout) {
    const tiles = new Map()
    const cover = ([cx, cy], side, what) => {
      for (let x = Math.round(cx / T - side / 2); x < Math.round(cx / T + side / 2); x += 1) {
        for (let y = Math.round(cy / T - side / 2); y < Math.round(cy / T + side / 2); y += 1) {
          expect(tiles.has(`${x},${y}`), `${what} overlaps at ${x},${y}`).toBe(false)
          tiles.set(`${x},${y}`, what)
        }
      }
    }
    for (const [id, c] of layout.memberCell) cover(c, 3, `shelter ${id}`)
    cover([0, 0], 4, 'Frankenstein')
    if (layout.altar) cover(layout.altar, 3, 'Altar')
    return tiles
  }
  /** Free 3×3 squares with something covered on all four sides of each tile: room for an enemy inside. */
  function holes(tiles) {
    const xy = [...tiles.keys()].map((k) => k.split(',').map(Number))
    const xs = xy.map((p) => p[0])
    const ys = xy.map((p) => p[1])
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
    const has = (x, y) => tiles.has(`${x},${y}`)
    const inside = (x, y) => {
      if (has(x, y)) return false
      let l = false; let r = false; let u = false; let d = false
      for (let k = x0; k < x; k += 1) l ||= has(k, y)
      for (let k = x + 1; k <= x1; k += 1) r ||= has(k, y)
      for (let k = y0; k < y; k += 1) u ||= has(x, k)
      for (let k = y + 1; k <= y1; k += 1) d ||= has(x, k)
      return l && r && u && d
    }
    const out = []
    for (let x = x0; x <= x1 - 2; x += 1) {
      for (let y = y0; y <= y1 - 2; y += 1) {
        let free = true
        for (let dx = 0; dx < 3 && free; dx += 1) for (let dy = 0; dy < 3 && free; dy += 1) free = inside(x + dx, y + dy)
        if (free) out.push(`${x},${y}`)
      }
    }
    return out
  }

  it('needs it: v1 has no free 3×3 round Frankenstein to set the Altar on', () => {
    const tiles = covered({ ...layoutHive(singles(99), { version: 1 }), altar: null })
    for (let x = -8; x <= 6; x += 1) {
      for (let y = -8; y <= 6; y += 1) {
        const free = [0, 1, 2].every((i) => [0, 1, 2].every((j) => !tiles.has(`${x + i},${y + j}`)))
        expect(free, `free 3×3 at ${x},${y}`).toBe(false)
      }
    }
  })

  // The alliance holds at most 100. (Past 108 or so v1 itself leaves gaps in the rows it pulls in.)
  it('keeps v1’s members in v1’s cells: one quarter slid a tile north, all two tiles east of Frankenstein', () => {
    const list = singles(99)
    const v1 = layoutHive(list, { version: 1, spreadTop: true, spreadIndustry: true })
    const s6 = layoutHive(list, { version: V1_S6, spreadTop: true, spreadIndustry: true })
    for (const m of list) {
      const [x, y] = v1.memberCell.get(m.id)
      expect(s6.memberCell.get(m.id)).toEqual([x + 2 * T, x > 0 && y > 0 ? y - T : y])
    }
    expect(s6.altar).toEqual(S6_ALTAR)
  })

  it('v2-s6: no empty tile shut in at all; the only gaps are the one-tile lanes, open to the edge', () => {
    const layout = layoutHive(singles(99), { version: V2_S6 })
    expect(layout.altar).toEqual([3.5 * T, -0.5 * T])
    const tiles = covered(layout)
    const has = (x, y) => tiles.has(`${x},${y}`)
    const keys = [...tiles.keys()].map((k) => k.split(',').map(Number))
    const [x0, x1] = [Math.min(...keys.map((k) => k[0])), Math.max(...keys.map((k) => k[0]))]
    const [y0, y1] = [Math.min(...keys.map((k) => k[1])), Math.max(...keys.map((k) => k[1]))]
    const any = (from, to, at) => { for (let k = from; k < to; k += 1) if (at(k)) return true; return false }
    const shutIn = []
    for (let x = x0; x <= x1; x += 1) {
      for (let y = y0; y <= y1; y += 1) {
        if (!has(x, y) && any(x0, x, (k) => has(k, y)) && any(x + 1, x1 + 1, (k) => has(k, y))
          && any(y0, y, (k) => has(x, k)) && any(y + 1, y1 + 1, (k) => has(x, k))) shutIn.push(`${x},${y}`)
      }
    }
    expect(shutIn).toEqual([])
    // The lanes: one tile wide, through Frankenstein's south-east tile (1, 1).
    for (const y of [-12, -6, 6, 12]) expect([has(0, y), has(1, y), has(2, y)]).toEqual([true, false, true])
    for (const x of [-12, -6, 6, 12]) expect([has(x, 0), has(x, 1), has(x, 2)]).toEqual([true, false, true])
  })

  describe.each([V1_S6, V2_S6])('%s', (version) => {
    it.each([60, 80, 90, 95, 97, 98, 99, 100])('never overlaps and leaves no free 3×3 inside, with %i members', (n) => {
      const layout = layoutHive(singles(n), { version })
      expect(holes(covered(layout))).toEqual([])
    })

    it('keeps all 99 surely in Frankenstein’s rally range', () => {
      const counts = { sure: 0, likely: 0, out: 0 }
      for (const c of layoutHive(singles(99), { version }).memberCell.values()) counts[rallyReach(c)] += 1
      expect(counts).toEqual({ sure: 99, likely: 0, out: 0 })
    })

    it('refuses a move onto the Altar, and drops such a move from a saved list', () => {
      const layout = layoutHive(singles(99), { version })
      expect(fitsAt(layout.memberCell, 0, altarOf(version), layout.altar)).toBe(false)
      expect(fitsAt(layout.memberCell, 0, [altarOf(version)[0], altarOf(version)[1] + T], layout.altar)).toBe(false)
      const before = layout.memberCell.get(0)
      applySwaps(layout.memberCell, [{ move: 0, to: altarOf(version) }], layout.altar)
      expect(layout.memberCell.get(0)).toBe(before)
    })

    it.each(ROTATIONS)('turns the Altar with the formation, and offers no spare place on it, at %i°', (degrees) => {
      const layout = layoutHive(singles(99), { version })
      rotateLayout(layout, degrees)
      expect(layout.altar).toEqual(turn(altarOf(version), degrees))
      expect(holes(covered(layout))).toEqual([])
      const spots = spareInRange(layout)
      expect(spots.length).toBeGreaterThan(0)
      for (const { cell } of spots) {
        expect(Math.max(Math.abs(cell[0] - layout.altar[0]), Math.abs(cell[1] - layout.altar[1]))).toBeGreaterThanOrEqual(SHELTER)
        expect(fitsAt(layout.memberCell, -1, cell, layout.altar)).toBe(true)
      }
      // The canvas holds the Altar.
      const [ax, ay] = layout.toPx(...layout.altar)
      expect(ax - SHELTER / 2).toBeGreaterThan(0)
      expect(ay - SHELTER / 2).toBeGreaterThan(0)
    })

    it('gives a newcomer to a loaded map a free place clear of the Altar', () => {
      const keyed = singles(99).map((m) => ({ ...m, key: `p${m.id}` }))
      const placement = placementOf(layoutHive(keyed, { version }).memberCell, keyed)
      const now = keyed.concat([{ ...singles(1)[0], id: 200, key: 'new', name: 'New' }])
      const again = layoutHive(now, { version })
      const r = restorePlacement(again, now, placement)
      expect(r.added.map((m) => m.name)).toEqual(['New'])
      expect(fitsAt(new Map([...again.memberCell].filter(([id]) => id !== 200)), 200, again.memberCell.get(200), again.altar)).toBe(true)
    })
  })

  describe('v3-s6, after the Altar left', () => {
    it('keeps every member in v2-s6’s place, with Frankenstein a tile east, over the Altar’s', () => {
      const list = singles(99)
      const v2 = layoutHive(list, { version: V2_S6, spreadTop: true, spreadIndustry: true })
      const v3 = layoutHive(list, { version: V3_S6, spreadTop: true, spreadIndustry: true })
      expect(v3.altar).toBeNull()
      for (const m of list) {
        const [x, y] = v2.memberCell.get(m.id)
        expect(v3.memberCell.get(m.id)).toEqual([x - T, y])
      }
    })

    it.each([60, 80, 90, 95, 97, 98, 99, 100])('never overlaps and leaves no free 3×3 inside, with %i members', (n) => {
      expect(holes(covered(layoutHive(singles(n), { version: V3_S6 })))).toEqual([])
    })

    it('leaves one tile west of Frankenstein and two east, where the inner places were', () => {
      const tiles = covered(layoutHive(singles(99), { version: V3_S6 }))
      for (const y of [-2, -1, 0]) {
        expect([-4, -3, -2, 1, 2, 3, 4].map((x) => tiles.get(`${x},${y}`)?.split(' ')[0] ?? null))
          .toEqual(['shelter', null, 'Frankenstein', 'Frankenstein', null, null, 'shelter'])
      }
    })

    it('keeps all 99 surely in Frankenstein’s rally range', () => {
      const counts = { sure: 0, likely: 0, out: 0 }
      for (const c of layoutHive(singles(99), { version: V3_S6 }).memberCell.values()) counts[rallyReach(c)] += 1
      expect(counts).toEqual({ sure: 99, likely: 0, out: 0 })
    })

    it.each(ROTATIONS)('turns with no hole, and its spare places fit, at %i°', (degrees) => {
      const layout = layoutHive(singles(99), { version: V3_S6 })
      rotateLayout(layout, degrees)
      expect(holes(covered(layout))).toEqual([])
      const spots = spareInRange(layout)
      expect(spots.length).toBeGreaterThan(0)
      for (const { cell } of spots) expect(fitsAt(layout.memberCell, -1, cell)).toBe(true)
    })

    it('takes back a v2-s6 placement moved a tile west, and the hole the Altar left is not offered', () => {
      const keyed = singles(99).map((m) => ({ ...m, key: `p${m.id}` }))
      const placement = placementOf(layoutHive(keyed, { version: V2_S6 }).memberCell, keyed)
        .map(([key, x, y]) => [key, x - T, y])
      const again = layoutHive(keyed, { version: V3_S6 })
      const r = restorePlacement(again, keyed, placement)
      expect(r.added).toEqual([])
      expect(holes(covered(again))).toEqual([])
      for (const { cell } of spareInRange(again)) expect(Math.hypot(...cell) / T).toBeGreaterThan(5)
    })
  })
})

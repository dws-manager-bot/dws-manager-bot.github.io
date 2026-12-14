import { createRoot } from 'react-dom/client'
import App from '../src/App.jsx'
import { I18nProvider } from '../src/i18n/I18n.jsx'
import { languageOf } from '../src/i18n/languages.js'
import Planner from '../src/alliance/planner/Planner.jsx'
import AllianceEvents from '../src/alliance/events/Events.jsx'
import Calculators from '../src/alliance/calculators/Calculators.jsx'
import HiveMap from '../src/alliance/hive/HiveMap.jsx'
import HiveGenerator from '../src/alliance/hive/HiveGenerator.jsx'
import Announcements from '../src/pages/Announcements.jsx'
import Bgb from '../src/pages/Bgb.jsx'
import Events from '../src/pages/Events.jsx'
import GiftCodes from '../src/pages/GiftCodes.jsx'
import Members from '../src/pages/Members.jsx'
import Setup from '../src/pages/Setup.jsx'
import PassWar from '../src/pages/PassWar.jsx'
import Season from '../src/pages/Season.jsx'
import WarPlanner from '../src/pages/WarPlanner.jsx'
import TempleStrife from '../src/pages/TempleStrife.jsx'
import '../src/styles.css'
import { applyClock } from '../src/lib/clock.js'

const which = new URLSearchParams(location.search).get('p') || 'announcements'
const Page = { app: App, planner: Planner, aevents: AllianceEvents, calculators: Calculators, hive: HiveMap, hivegen: HiveGenerator, announcements: Announcements, events: Events, members: Members, setup: Setup, passwar: PassWar, bgb: Bgb, season: Season, warplan: WarPlanner, giftcodes: GiftCodes, temple: TempleStrife }[which]
const user = { discord_id: '1', username: 'Goba', is_admin: true }

window.onerror = (m) => { document.title = 'ERROR: ' + m }
window.addEventListener('unhandledrejection', (e) => { document.title = 'REJECT: ' + e.reason })

// `&clock=12` opens on a 12-hour clock, as if picked in the header.
applyClock(new URLSearchParams(location.search).get('clock'))
// `&lang=ko` reads a page in another language, as a member would. The app
// shell turns the document right-to-left for Arabic; a lone page needs it here.
{
  const code = new URLSearchParams(location.search).get('lang')
  if (code) {
    document.documentElement.lang = code
    document.documentElement.dir = languageOf(code).dir ?? 'ltr'
  }
}
createRoot(document.getElementById('root')).render(<I18nProvider><Page user={user} /></I18nProvider>)

/* Drive the interactions the DOM dump cannot: open a row, then press one of
   its buttons, so the editor's position and a copy's prefill are observable. */
const act = new URLSearchParams(location.search).get('act')
const rowIndex = Number(new URLSearchParams(location.search).get('row') || 0)
if (act) {
  setTimeout(() => {
    const rows = [...document.querySelectorAll('.lrow-head')]
    rows[rowIndex]?.click()
    setTimeout(() => {
      const label = { copy: 'Copy', preview: 'Preview' }[act] || 'Edit'
      const btn = [...document.querySelectorAll('.lrow .card-actions .btn')]
        .find((b) => b.textContent.trim() === label)
      btn?.click()
      setTimeout(() => { document.title = 'done:' + act }, 200)
    }, 200)
  }, 300)
}

/* `p=events&act=edit&row=N&names=1` also opens the form's Translations. */
if (which === 'events' && new URLSearchParams(location.search).get('names')) {
  setTimeout(() => document.querySelector('.names-i18n')?.setAttribute('open', ''), 900)
}

/* `p=aevents&view=week&act=share` opens the week picture; `&imglang=ar` then
   picks the picture's own language, which may differ from the page's. */
if (which === 'aevents' && act === 'share') {
  setTimeout(() => {
    document.querySelector('.ev-share')?.click()
    const imglang = new URLSearchParams(location.search).get('imglang')
    setTimeout(() => {
      const pick = document.querySelector('.evs select')
      if (pick && imglang) {
        const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set
        set.call(pick, imglang)
        pick.dispatchEvent(new Event('change', { bubbles: true }))
      }
    }, 200)
  }, 600)
}

/* The BGB panels need driving too: one opens a recorded battle's cards, the
   other needs a file on the input before "Check file" comes alive. */
if (which === 'bgb' && act) {
  setTimeout(() => {
    if (act === 'cards' || act === 'publish' || act === 'result' || act === 'resultcheck') {
      if (act === 'result' || act === 'resultcheck') {
        ;[...document.querySelectorAll('.chip')]
          .find((b) => b.textContent.trim() === 'Result recorder')?.click()
      }
      setTimeout(() => {
        document.querySelector('.bgb-event')?.click()
        if (act === 'publish') {
          setTimeout(() => {
            const btn = [...document.querySelectorAll('.btn')]
              .find((b) => b.textContent.trim() === 'Post the cards')
            btn?.click()
          }, 200)
          return
        }
        if (act !== 'resultcheck') return
        setTimeout(() => {
          const input = document.querySelector('.file-pick input')
          const dt = new DataTransfer()
          dt.items.add(new File(['x'], 'bgb-result.xlsx'))
          input.files = dt.files
          input.dispatchEvent(new Event('change', { bubbles: true }))
          setTimeout(() => {
            ;[...document.querySelectorAll('.btn')]
              .find((b) => b.textContent.trim() === 'Check file')?.click()
          }, 100)
        }, 150)
      }, 100)
    } else {
      const input = document.querySelector('.file-pick input')
      const dt = new DataTransfer()
      dt.items.add(new File(['x'], 'bgb-20260926.xlsx'))
      input.files = dt.files
      input.dispatchEvent(new Event('change', { bubbles: true }))
      setTimeout(() => {
        ;[...document.querySelectorAll('.btn')]
          .find((b) => b.textContent.trim() === 'Check file')?.click()
      }, 100)
    }
    setTimeout(() => { document.title = 'done:' + act }, 600)
  }, 300)
}


/* `act=livepng&data=live&plan=ID&scen=N[&colors=camp]`: open that plan and
   scenario of the live snapshot and press Download PNG, exactly as an admin
   would. The file lands wherever the browser saves downloads. */
if (which === 'warplan' && act === 'livepng') {
  const q = new URLSearchParams(location.search)
  const click = (sel, text) => [...document.querySelectorAll(sel)].find((b) => b.textContent.trim() === text)?.click()
  setTimeout(() => {
    // The plan picker itself: the war day picker's ids can be the same numbers.
    const pick = document.querySelector('.wp-planpick select')
    if (pick) { pick.value = q.get('plan'); pick.dispatchEvent(new Event('change', { bubbles: true })) }
    setTimeout(() => {
      ;[...document.querySelectorAll('.wp-scen .chip')][Number(q.get('scen') || 0)]?.click()
      if (q.get('colors') === 'camp') click('.wp-colorby .chip', 'Camps')
      setTimeout(() => {
        document.body.dataset.scenario = document.querySelector('.wp-scen .chip.on')?.textContent.trim() || ''
        document.body.dataset.plan = document.querySelector('.wp-planpick select')?.selectedOptions[0]?.textContent || ''
        click('.btn', 'Download PNG')
        setTimeout(() => { document.title = 'done:livepng' }, 1500)
      }, 800)
    }, 600)
  }, 1200)
}

/* The War planner opens on the official plan, read only. `act=mine` switches
   to the author's own draft; `act=city` also selects Camp 4's Lv.4 Fortress at (902, 752), which Plan A destroys. */
if (which === 'warplan' && act && act !== 'livepng') {
  setTimeout(() => {
    const pick = [...document.querySelectorAll('select')].find((el) => [...el.options].some((o) => o.value === '11'))
    if (pick) { pick.value = '11'; pick.dispatchEvent(new Event('change', { bubbles: true })) }
    setTimeout(() => {
      if (act === 'draw' || act === 'png') {
        // Draw through the same pointer events a finger sends.
        const map = document.querySelector('.wp-map')
        const r = map.getBoundingClientRect()
        const at = (fx, fy) => ({ clientX: r.left + r.width * fx, clientY: r.top + r.height * fy })
        const fire = (type, p) => map.dispatchEvent(new PointerEvent(type, {
          bubbles: true, pointerId: 7, pointerType: 'mouse', button: 0, isPrimary: true, ...p }))
        const tool = (label) => [...document.querySelectorAll('.wp-tool')]
          .find((b) => b.textContent.trim() === label)?.click()
        const tap = (fx, fy) => { fire('pointerdown', at(fx, fy)); fire('pointerup', at(fx, fy)) }
        const steps = [
          () => tool('Arrow'),
          () => { fire('pointerdown', at(0.3, 0.7)); fire('pointermove', at(0.45, 0.55)); fire('pointermove', at(0.6, 0.4)) },
          () => fire('pointerup', at(0.6, 0.4)),
          () => tool('Curve'),
          () => { fire('pointerdown', at(0.2, 0.3)); fire('pointermove', at(0.4, 0.25)) },
          () => fire('pointerup', at(0.4, 0.25)),
          () => tool('Sticker'),
          () => tap(0.7, 0.3),
          () => tool('Stamp'),
          () => tap(0.62, 0.62),
          () => tool('Pin'),
          () => tap(0.15, 0.8),
          () => { document.body.dataset.items = document.querySelectorAll('.wp-map [data-item]').length },
          () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true })),
          () => { document.body.dataset.undone = document.querySelectorAll('.wp-map [data-item]').length },
        ]
        steps.forEach((f, i) => setTimeout(f, 120 * (i + 1)))
        if (act === 'png') {
          setTimeout(() => {
            URL.revokeObjectURL = () => {}   // saveFile revokes at once; the overlay needs it
            HTMLAnchorElement.prototype.click = function show() {
              const img = Object.assign(document.createElement('img'), { src: this.href })
              img.style.cssText = 'position:fixed;inset:0;z-index:99;width:100%;background:#000'
              document.body.appendChild(img)
            }
            ;[...document.querySelectorAll('.btn')].find((b) => b.textContent.trim() === 'Download PNG')?.click()
          }, 120 * (steps.length + 2))
        }
      }
      if (act === 'ink') {
        // The color pickers: the toolbar's (a drawing tool picked) and the
        // alliance form's.
        ;[...document.querySelectorAll('.wp-tool')].find((b) => b.textContent.trim() === 'Arrow')?.click()
        ;[...document.querySelectorAll('.btn')].find((b) => b.textContent.trim() === 'Add')?.click()
      }
      if (act === 'route' || act === 'layers') {
        const map = document.querySelector('.wp-map')
        const r = map.getBoundingClientRect()
        const at = (fx, fy) => ({ clientX: r.left + r.width * fx, clientY: r.top + r.height * fy })
        const fire = (type, p) => map.dispatchEvent(new PointerEvent(type, {
          bubbles: true, pointerId: 9, pointerType: 'mouse', button: 0, isPrimary: true, ...p }))
        const tap = (fx, fy) => { fire('pointerdown', at(fx, fy)); fire('pointerup', at(fx, fy)) }
        const steps = act === 'route' ? [
          () => [...document.querySelectorAll('.wp-tool')].find((b) => b.textContent.trim() === 'Route')?.click(),
          () => tap(0.25, 0.75), () => tap(0.4, 0.55), () => tap(0.55, 0.6),
          () => { tap(0.7, 0.35); tap(0.7, 0.35); map.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, ...at(0.7, 0.35) })) },
          () => { document.body.dataset.routes = document.querySelectorAll('.wp-map [data-item]').length },
        ] : [
          () => [...document.querySelectorAll('.wp-layer')].find((b) => b.textContent.trim() === 'Outposts')?.click(),
          () => [...document.querySelectorAll('.wp-layer')].find((b) => b.textContent.trim() === 'Temples')?.click(),
          () => { document.body.dataset.cities = document.querySelectorAll('.wp-map [data-city]').length },
          () => [...document.querySelectorAll('.wp-layer')].find((b) => b.textContent.trim() === 'Passes')?.click(),
          () => { document.body.dataset.nopass = document.querySelectorAll('.wp-map [data-city]').length },
        ]
        steps.forEach((f, i) => setTimeout(f, 150 * (i + 1)))
      }
      if (act === 'post') {
        // The official plan is open by default: post both scenarios.
        const pick = [...document.querySelectorAll('select')].find((el) => [...el.options].some((o) => o.value === '10'))
        if (pick) { pick.value = '10'; pick.dispatchEvent(new Event('change', { bubbles: true })) }
        setTimeout(() => {
          ;[...document.querySelectorAll('.btn')].find((b) => /^Post to Discord/.test(b.textContent.trim()))?.click()
          setTimeout(() => {
            ;[...document.querySelectorAll('.btn')].find((b) => /^Post \d+ maps?$/.test(b.textContent.trim()))?.click()
          }, 400)
        }, 300)
      }
      if (act === 'note') {
        // A new note keeps 12px text at any zoom; the fixture's older note does not.
        const map = document.querySelector('.wp-map')
        const r = map.getBoundingClientRect()
        const p = { bubbles: true, pointerId: 11, pointerType: 'mouse', button: 0, isPrimary: true,
                    clientX: r.left + r.width * 0.3, clientY: r.top + r.height * 0.3 }
        const sizes = () => [...document.querySelectorAll('.wp-map svg [data-item] text')]
          .map((t) => t.getAttribute('font-size')).join(',')
        ;[...document.querySelectorAll('.wp-tool')].find((b) => b.textContent.trim() === 'Note')?.click()
        setTimeout(() => { map.dispatchEvent(new PointerEvent('pointerdown', p)); map.dispatchEvent(new PointerEvent('pointerup', p)) }, 150)
        setTimeout(() => { document.body.dataset.before = sizes() }, 400)
        setTimeout(() => { for (let i = 0; i < 3; i += 1) document.querySelector('.wp-zbtn[aria-label="Zoom in"]')?.click() }, 500)
        setTimeout(() => { document.body.dataset.after = sizes() }, 900)
      }
      if (act === 'draw2') {
        // A straight line, then two pencil strokes — a circle and a zigzag —
        // then undo the zigzag and select the circle.
        const map = document.querySelector('.wp-map')
        const r = map.getBoundingClientRect()
        const at = (fx, fy) => ({ clientX: r.left + r.width * fx, clientY: r.top + r.height * fy })
        const fire = (type, p) => map.dispatchEvent(new PointerEvent(type, {
          bubbles: true, pointerId: 12, pointerType: 'mouse', button: 0, isPrimary: true, ...p }))
        const tool = (label) => [...document.querySelectorAll('.wp-tool')].find((b) => b.textContent.trim() === label)?.click()
        const onTool = () => document.querySelector('.wp-tool.on')?.textContent.trim()
        const count = () => document.querySelectorAll('.wp-map [data-item]').length
        const stroke = (path) => {
          fire('pointerdown', at(...path[0]))
          path.slice(1).forEach((p) => fire('pointermove', { ...at(...p), buttons: 1 }))
          fire('pointerup', at(...path[path.length - 1]))
        }
        const circle = Array.from({ length: 49 }, (_, i) => {
          const a = (i / 48) * Math.PI * 2
          return [0.62 + 0.09 * Math.cos(a), 0.45 + 0.13 * Math.sin(a)]
        })
        const zigzag = Array.from({ length: 13 }, (_, i) => [0.2 + i * 0.02, i % 2 ? 0.25 : 0.32])
        const d = document.body.dataset
        const steps = [
          () => { d.start = count(); tool('Line') },
          () => stroke([[0.22, 0.72], [0.35, 0.715], [0.5, 0.71]]),
          () => { d.afterLine = count(); d.toolAfterLine = onTool(); tool('Pencil') },
          () => stroke(circle),
          () => { d.afterCircle = count(); d.toolAfterCircle = onTool() },
          () => stroke(zigzag),
          () => { d.afterZigzag = count() },
          () => { document.activeElement?.blur(); window.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true })) },
          () => { d.afterUndo = count(); tool('Select') },
          () => {
            // A tap has to land on what is under it, so the map sees the stroke as its target.
            const p = at(0.62 + 0.09, 0.45)
            const el = document.elementFromPoint(p.clientX, p.clientY)
            const opts = { bubbles: true, pointerId: 13, pointerType: 'mouse', button: 0, isPrimary: true, ...p }
            el.dispatchEvent(new PointerEvent('pointerdown', opts)); el.dispatchEvent(new PointerEvent('pointerup', opts))
          },
          () => { d.selected = document.querySelector('.wp-inspect .card-head strong')?.textContent || ''; d.final = '1' },
        ]
        steps.forEach((f, i) => setTimeout(f, 200 * (i + 1)))
      }
      if (act === 'camps' || act === 'campzoom') {
        // The map camp against camp; `campzoom` also steps in twice to see
        // the passes near their true size.
        ;[...document.querySelectorAll('.wp-colorby .chip')].find((b) => b.textContent.trim() === 'Camps')?.click()
        if (act === 'campzoom') {
          for (let i = 0; i < 2; i += 1) document.querySelector('.wp-zbtn[aria-label="Zoom in"]')?.click()
        }
        setTimeout(() => {
          document.body.dataset.fills = [...new Set([...document.querySelectorAll('.wp-map [data-city] rect, .wp-map [data-city] polygon, .wp-map [data-city] circle')]
            .map((n) => n.getAttribute('fill')).filter((f) => f && f !== 'transparent'))].join(',')
        }, 300)
      }
      if (act === 'stronghold') {
        const find = document.querySelector('.wp-find input')
        const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
        set.call(find, '873 606'); find.dispatchEvent(new Event('input', { bubbles: true }))
        setTimeout(() => find.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })), 150)
      }
      if (act === 'tapzone') {
        // Tap open ground inside a territory, well away from its marker.
        const map = document.querySelector('.wp-map')
        const r = map.getBoundingClientRect()
        const p = { bubbles: true, pointerId: 8, pointerType: 'mouse', button: 0, isPrimary: true,
                    clientX: r.left + r.width * 0.5, clientY: r.top + r.height * 0.1 }
        map.dispatchEvent(new PointerEvent('pointerdown', p))
        map.dispatchEvent(new PointerEvent('pointerup', p))
      }
      if (act === 'city') {
        const find = document.querySelector('.wp-find input')
        const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
        set.call(find, '902 752'); find.dispatchEvent(new Event('input', { bubbles: true }))
        setTimeout(() => { [...document.querySelectorAll('.wp-found button')].find((b) => !/^Go to/.test(b.textContent))?.click() }, 150)
      }
      setTimeout(() => { document.title = 'done:' + act }, act === 'city' ? 500 : 3000)
    }, 400)
  }, 900)
}


/* The season board's tap path — the one a phone has, since it has no drag.
   Pick the first candidate, then press the button that appears on a band. */
if (which === 'season' && act === 'place') {
  setTimeout(() => {
    const pool = document.querySelector('.season-pool .season-list li')
    pool?.click()
    setTimeout(() => {
      const btn = [...document.querySelectorAll('.band .btn')]
        .find((b) => b.textContent.startsWith('Put '))
      btn?.click()
      setTimeout(() => { document.title = 'done:place' }, 200)
    }, 200)
  }, 400)
}

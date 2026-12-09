/*
 * The game's own art for the events that have it: an icon for rows, chips and
 * blocks, and a banner for the Next Event card. Sprites from Dark War Survival
 * 1.250.672 (the activity calendar's icons, each event page's own background),
 * cut to WebP: icons 64 px, banners about 640–720 px wide.
 *
 * An event is matched by its key first, then by its name, since the admins type
 * both. One with no art keeps its plain colored dot.
 */
import blackgoldBanner from './art/blackgold-banner.webp'
import blackgoldIcon from './art/blackgold-icon.webp'
import capitalBanner from './art/capital-clash-banner.webp'
import capitalIcon from './art/capital-clash-icon.webp'
import emberBanner from './art/core-embers-banner.webp'
import emberIcon from './art/core-embers-icon.webp'
import frankBanner from './art/frankenstein-banner.webp'
import frankIcon from './art/frankenstein-icon.webp'

/* `focus` is the banner's object-position: where the creature or building is,
   so a short, wide card still shows it. `round` crops a square icon to a disc. */
export const ART = [
  { id: 'frankenstein', key: /^frankenstein/, name: /frankenstein/i,
    icon: frankIcon, banner: frankBanner, focus: '35% 30%' },
  { id: 'core-embers', key: /^core-?embers?/, name: /core\s*embers?/i,
    icon: emberIcon, banner: emberBanner, focus: '62% 35%', round: true },
  { id: 'capital-clash', key: /^capital-?clash/, name: /capital\s*clash/i,
    icon: capitalIcon, banner: capitalBanner, focus: '50% 50%' },
  { id: 'blackgold', key: /^(blackgold|black-gold|bgb\b)/, name: /black\s*gold|\bbgb\b/i,
    icon: blackgoldIcon, banner: blackgoldBanner, focus: '50% 40%' },
]

/** The art for an event ({ key, name }), or null. */
export function artFor(event) {
  if (!event) return null
  const key = String(event.key ?? '').toLowerCase()
  const name = String(event.name ?? '')
  return ART.find((a) => a.key.test(key)) ?? ART.find((a) => a.name.test(name)) ?? null
}

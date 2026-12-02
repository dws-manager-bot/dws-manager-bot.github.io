import fighter from '../assets/faction/fighter.png'
import shooter from '../assets/faction/shooter.png'
import rider from '../assets/faction/rider.png'

/* The game's own faction badges (ui_camp_1/2/3 in its UI atlas): blue axe,
   purple bow, orange wheel. A member's main faction is the one at least three of
   the five heroes in their Arena defense belong to. */
const ICONS = { Fighter: fighter, Shooter: shooter, Rider: rider }

export default function FactionIcon({ faction }) {
  const src = ICONS[faction]
  if (!src) return null
  return <img className="faction-icon" src={src} alt={faction} title={faction} width="18" height="18" />
}

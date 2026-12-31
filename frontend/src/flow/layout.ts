/**
 * The same places as in the fan, as a river: the centre at the bottom, one floor for each
 * generation. Pure geometry, in pixels. A parent takes exactly half of the width of their
 * child, whatever is known behind.
 */
import type { Fan, Place } from '../fan/layout'

/** Beyond, a ribbon is thinner than a line. */
export const MOST_FLOORS = 9

export interface River {
  width: number
  /** The height of a floor. */
  floor: number
  floors: number
}

export interface Ribbon {
  left: number
  width: number
  /** Where it leaves the ribbon of the child. */
  from: number
  bottom: number
  top: number
  /** The height that it takes to go from there to its own place. */
  bend: number
}

/** What a ribbon fills of its share of the width: the rest keeps it apart from the next. */
const FULL = 0.78
/** The part of a floor that a bend may take: the name needs the rest. */
const BENT = 0.4
const LEAST_BEND = 6

/** The generations that are shown, the centre included. */
export function floorsOf(fan: Fan, generations = Infinity): number {
  return Math.min(generations, fan.rings.length, MOST_FLOORS)
}

/** Its share of the width, which starts at `start`; the whole is 1. */
export function shareOf(place: Place): { start: number; share: number } {
  if (!place.child) return { start: 0, share: 1 }
  const below = shareOf(place.child)
  const share = below.share / 2
  return { start: below.start + (place.role === 'mother' ? share : 0), share }
}

/** Those of these floors, the parents that nobody knows too. */
export function placesOf(fan: Fan, floors: number): { known: Place[]; unknown: Place[] } {
  return {
    known: fan.rings.slice(0, floors).flat(),
    unknown: fan.unknown.filter(({ generation }) => generation <= floors),
  }
}

/** When the user hides the top floors, keep the arrows on the same path. */
export function visibleOnPath(place: Place | null, ribbons: ReadonlyMap<Place, Ribbon>): Place | null {
  while (place && !ribbons.has(place)) place = place.child
  return place
}

export function ribbonOf(place: Place, { width, floor, floors }: River): Ribbon {
  const at = (one: Place) => {
    const { start, share } = shareOf(one)
    return { left: (start + (share * (1 - FULL)) / 2) * width, wide: share * FULL * width }
  }
  const { left, wide } = at(place)
  const from = place.child ? at(place.child).left + (place.role === 'mother' ? wide : 0) : left
  return {
    left,
    width: wide,
    from,
    bottom: (floors - place.generation + 1) * floor,
    // What nobody knows goes on up to the last floor: that is where the past stops.
    top: place.person === null ? 0 : (floors - place.generation) * floor,
    bend: place.child ? Math.min(BENT * floor, Math.max(LEAST_BEND, 1.2 * Math.abs(left - from))) : 0,
  }
}

/** As wide all along: both sides bend alike. */
export function outline({ left, width, from, bottom, top, bend }: Ribbon): string {
  const straight = bottom - bend
  const middle = bottom - bend / 2
  const points = [
    `M${from} ${bottom}`,
    ...(bend ? [`C${from} ${middle} ${left} ${middle} ${left} ${straight}`] : []),
    `V${top}H${left + width}V${straight}`,
    ...(bend ? [`C${left + width} ${middle} ${from + width} ${middle} ${from + width} ${bottom}`] : []),
  ]
  return `${points.join('')}Z`
}

/** Whose ribbon is the closest to this point. Null outside. */
export function placeAt(root: Place, x: number, y: number, { width, floor, floors }: River): Place | null {
  const generation = floors - Math.floor(y / floor)
  if (x < 0 || x >= width || generation < 1 || generation > floors) return null
  let place = root
  let [start, share] = [0, 1]
  while (place.generation < generation && place.person !== null) {
    share /= 2
    const mother = x / width >= start + share
    if (mother) start += share
    place = place.parents.find(({ role }) => (role === 'mother') === mother)!
  }
  return place
}

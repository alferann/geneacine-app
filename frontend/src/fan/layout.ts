/**
 * Where everybody goes in the fan. Pure geometry, without any drawing.
 *
 * Angles are in radians, clockwise from straight up; the fan is as wide on each side.
 * Distances are in units of the chart: pixels when the zoom is 100 %.
 */
import { holds, type Person, type Proof, type Role } from '../ancestry'

export interface Place {
  /** The index of the person, null for a parent nobody knows. */
  person: number | null
  child: Place | null
  role: Role | null
  /** 1 for the centre, 2 for the parents. */
  generation: number
  /** The father then the mother, known or not. Empty past the last generation. */
  parents: Place[]
  /** Which grandparent they come through, 0 to 3, from left to right. */
  branch: number
  start: number
  end: number
  /** How many known ancestors there are from here, this one included. */
  count: number
  /** The width it asks for, next to its neighbours. */
  need: number
  proof: Proof | null
  /** Whether only links that hold lead to the centre. */
  linked: boolean
  /** Nobody knows this parent, but there is a lead. */
  lead: boolean
}

export interface Fan {
  root: Place
  span: number
  /** The known ancestors of each generation, from left to right. */
  rings: Place[][]
  /** The parents nobody knows, whose child is drawn. */
  unknown: Place[]
  /** Where each person is: several places when they are an ancestor several times. */
  places: Map<number, Place[]>
  /** Whether older generations are known and not drawn. */
  cut: boolean
}

const DEGREE = Math.PI / 180
export const SPAN = 208 * DEGREE
/** On a screen higher than it is wide, the fan opens more. */
export const TALL_SPAN = 270 * DEGREE
/** The least that a known grandparent keeps, and an unknown one. */
export const LEAST = 18 * DEGREE
export const GAP = 5 * DEGREE
/** An unknown parent beside a known one, next to the narrowest known ancestor. */
const UNKNOWN = 0.35
/** Cousins who marry double their ancestors at each generation: stop somewhere. */
export const MOST_PLACES = 20000

const CENTRE = 300
const WIDE = 288
const RING = 144

/** The distance from the centre to the inner edge of a generation. */
export function innerRadius(generation: number): number {
  if (generation === 1) return 0
  if (generation <= 4) return CENTRE + WIDE * (generation - 2)
  return CENTRE + 2 * WIDE + RING * (generation - 4)
}

export function outerRadius(generation: number): number {
  return innerRadius(generation + 1)
}

function middle(generation: number): number {
  return (innerRadius(generation) + outerRadius(generation)) / 2
}

export function layFan(
  people: Person[],
  centre = 0,
  generations = Infinity,
  span = SPAN,
  most = MOST_PLACES,
): Fan {
  const root = newPlace(centre, null, null)
  const rings = [[root]]
  const unknown: Place[] = []
  let total = 1
  let cut = false
  for (;;) {
    const ring: Place[] = []
    const missing: Place[] = []
    for (const child of rings[rings.length - 1]) {
      const { father, mother, possible } = people[child.person!]
      const parents = [
        newPlace(father?.person ?? null, child, 'father', father?.proof, possible?.father),
        newPlace(mother?.person ?? null, child, 'mother', mother?.proof, possible?.mother),
      ]
      for (const parent of parents) (parent.person === null ? missing : ring).push(parent)
    }
    // A whole generation or none: half of one would lie about the rest.
    cut = ring.length > 0 && (rings.length >= generations || total + ring.length > most)
    if (cut) {
      // The trail of those with no known parent does end there: that is still shown.
      const ends = missing.filter((parent) => {
        const { father, mother } = people[parent.child!.person!]
        return !father && !mother
      })
      attach(ends)
      unknown.push(...ends)
      break
    }
    attach(ring, missing)
    unknown.push(...missing)
    if (!ring.length) break
    total += ring.length
    rings.push(ring)
  }

  for (const place of rings.flat().reverse()) weigh(place)
  root.start = -span / 2
  root.end = span / 2
  shareBetweenGrandparents(root, span)
  for (const place of rings.slice(1).flat()) {
    if (place.generation > 2) share(place, place.parents, need)
  }

  const places = new Map<number, Place[]>()
  for (const place of rings.flat()) {
    const others = places.get(place.person!)
    if (others) others.push(place)
    else places.set(place.person!, [place])
  }
  return { root, span, rings, unknown, places, cut }
}

function newPlace(
  person: number | null,
  child: Place | null,
  role: Role | null,
  proof: Proof | null = null,
  lead = false,
): Place {
  const generation = child ? child.generation + 1 : 1
  const second = role === 'mother' ? 1 : 0
  return {
    person,
    child,
    role,
    generation,
    parents: [],
    branch: !child ? 0 : generation === 2 ? 2 * second : child.branch + (generation === 3 ? second : 0),
    start: 0,
    end: 0,
    count: person === null ? 0 : 1,
    need: 0,
    proof,
    linked: !child || (child.linked && proof !== null && holds(proof)),
    lead: person === null && lead,
  }
}

function attach(...groups: Place[][]): void {
  const parents = groups.flat()
  // The father on the left, whatever the group each parent is in.
  parents.sort((a, b) => (a.role === b.role ? 0 : a.role === 'father' ? -1 : 1))
  for (const parent of parents) parent.child!.parents.push(parent)
}

/** From the oldest generation down: the outermost cells then get the same length. */
function weigh(place: Place): void {
  const least = 1 / middle(place.generation)
  const known = place.parents.some((parent) => parent.person !== null)
  for (const parent of place.parents) {
    if (parent.person !== null) place.count += parent.count
    else parent.need = (known ? UNKNOWN : 1) / middle(parent.generation)
  }
  const above = place.parents.reduce((sum, parent) => sum + parent.need, 0)
  place.need = known ? Math.max(least, above) : least
}

function need(place: Place): number {
  return place.need
}

/** The parents fill the width of their child, whatever they ask for. */
function share(child: Place, parents: Place[], width: (parent: Place) => number): void {
  const total = parents.reduce((sum, parent) => sum + width(parent), 0)
  let start = child.start
  for (const parent of parents) {
    parent.start = start
    start += ((child.end - child.start) * width(parent)) / total
    parent.end = start
  }
  // Not the last bit of a sum of fractions.
  if (parents.length) parents[parents.length - 1].end = child.end
}

/**
 * Each known grandparent keeps a width that can be read, whatever little is known
 * behind; the rest goes to each according to the ancestors found.
 */
function shareBetweenGrandparents(root: Place, span: number): void {
  const branches = root.parents.flatMap((parent) =>
    parent.parents.some((one) => one.person !== null) ? parent.parents : [parent],
  )
  const kept = (place: Place) => (place.person === null ? GAP : LEAST)
  const count = branches.reduce((sum, place) => sum + place.count, 0)
  const rest = span - branches.reduce((sum, place) => sum + kept(place), 0)
  const width = (place: Place) => (count ? kept(place) + (rest * place.count) / count : 1)
  const both = (parent: Place) =>
    branches.includes(parent) ? width(parent) : parent.parents.reduce((sum, one) => sum + width(one), 0)
  share(root, root.parents, both)
  for (const parent of root.parents) {
    share(parent, parent.parents, branches.includes(parent) ? need : width)
  }
}

export interface Bounds {
  left: number
  top: number
  right: number
  bottom: number
}

/**
 * The rectangle around what is drawn: an uneven fan is not centred on its root.
 * The parents to look for are only drawn with the proofs.
 */
export function boundsOf(fan: Fan, proofs = false): Bounds {
  const edge = innerRadius(2)
  const found = { left: -edge, top: -edge, right: edge, bottom: edge }
  for (const place of [...fan.rings.slice(1).flat(), ...(proofs ? fan.unknown : [])]) {
    const radius = outerRadius(place.generation)
    const angles = [place.start, place.end]
    // The furthest points of an arc that goes through them.
    for (const quarter of [-Math.PI / 2, 0, Math.PI / 2]) {
      if (place.start < quarter && quarter < place.end) angles.push(quarter)
    }
    for (const angle of angles) {
      const x = radius * Math.sin(angle)
      const y = -radius * Math.cos(angle)
      found.left = Math.min(found.left, x)
      found.right = Math.max(found.right, x)
      found.top = Math.min(found.top, y)
      found.bottom = Math.max(found.bottom, y)
    }
  }
  return found
}

/** Who is at this point, from the centre of the chart. */
export function placeAt(fan: Fan, x: number, y: number): Place | null {
  const radius = Math.hypot(x, y)
  const angle = Math.atan2(x, -y)
  let place: Place | undefined = fan.root
  while (place && radius >= outerRadius(place.generation)) {
    place = place.parents.find((parent) => parent.start <= angle && angle < parent.end)
  }
  return place ?? null
}

export function centreOf(place: Place): { x: number; y: number } {
  if (!place.child) return { x: 0, y: 0 }
  const angle = (place.start + place.end) / 2
  const radius = middle(place.generation)
  return { x: radius * Math.sin(angle), y: -radius * Math.cos(angle) }
}

/** The shortest arc of a known ancestor: what the zoom must be able to open. */
export function narrowest(fan: Fan): number {
  const arcs = fan.rings.slice(1).flat().map((p) => (p.end - p.start) * middle(p.generation))
  return Math.min(...arcs, RING)
}

/** Follow the same parents in another drawing. A different path to the same person
 * can have a different share and a different proof. */
export function samePath(fan: Fan, place: Place): Place | null {
  const path: Place[] = []
  for (; place.child; place = place.child) path.push(place)
  let here = fan.root
  if (here.person !== place.person) return null
  for (const step of path.reverse()) {
    const parent = here.parents.find((one) => one.role === step.role && one.person === step.person)
    if (!parent) return null
    here = parent
  }
  return here
}

/** The first link that breaks the chain between the centre and this place. */
export function firstBreak(place: Place): Place | null {
  let found: Place | null = null
  for (let one: Place | null = place; one; one = one.child) if (!one.linked) found = one
  return found
}

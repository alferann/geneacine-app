/** Which name to write in a cell, how large and in which direction. */

export interface Cell {
  /** In pixels of the screen. */
  inner: number
  outer: number
  /** In radians. */
  angle: number
}

export interface Text {
  text: string
  /** For letters one pixel high. */
  width: number
  /** 0 for the whole name, 1 for the usual given name only, 2 for initials. */
  shortened: 0 | 1 | 2
}

export interface Label {
  text: string
  size: number
  /** Written along the radius, or across it. */
  radial: boolean
  dates: boolean
}

/** Below, nobody reads. */
export const SMALLEST = 7.5
/** The dates next to the name, and the height of a block without and with them. */
export const DATES = 0.7
export const HEIGHT = 1.1
export const HEIGHT_WITH_DATES = 1.95
/** What stays empty before and after a line, above and below it. */
const ENDS = 5
const SIDES = 1

/** Shorter names are less good, unless they can be written much larger. */
const WORTH = [1, 0.8, 0.6]
/** Initials across the cells would fill the whole fan and tell nothing. */
const INITIALS = 2
const GIVEN_WORTH = 0.45
/** Neighbours look better all in the same direction. */
const RADIAL_WORTH = 1.3
/** Under a face, a name across the cell reads as its caption. */
const RADIAL_WORTH_UNDER = 0.8

/**
 * The largest letters for a block of this shape that stays inside the cell.
 *
 * The block is a rectangle in the middle of a ring sector: it must not cross the two
 * sides, which come closer towards the centre, nor the inner and outer arcs.
 */
export function largest(cell: Cell, width: number, height: number, radial: boolean): number {
  const along = radial ? width : height
  const across = radial ? height : width
  const [padAlong, padAcross] = radial ? [ENDS, SIDES] : [SIDES, ENDS]
  const middle = (cell.inner + cell.outer) / 2
  const inside = (2 * (middle - cell.inner - padAlong)) / along
  // The corners furthest from the centre: a second degree equation in the size.
  const a = (along * along + across * across) / 4
  const b = middle * along
  const c = middle * middle - (cell.outer - padAlong) ** 2
  const discriminant = b * b - 4 * a * c
  if (inside <= 0 || c >= 0 || discriminant < 0) return 0
  const corners = (-b + Math.sqrt(discriminant)) / (2 * a)
  if (cell.angle >= Math.PI) return Math.min(inside, corners)
  // The corners closest to the centre, against the two sides.
  const slope = Math.tan(cell.angle / 2)
  const pad = padAcross / Math.cos(cell.angle / 2)
  const sides = (2 * (slope * middle - pad)) / (across + slope * along)
  return Math.max(0, Math.min(inside, corners, sides))
}

/** What a face takes of the depth of its cell, and what stays empty around it. */
const FACE = 0.56
const AROUND = 0.045
/** A smaller face, in pixels, is only a stain. */
const SMALLEST_FACE = 18

export interface FacePlace {
  /** The diameter, and how far its middle is from the centre of the chart. */
  size: number
  radius: number
  /** What is left for the name. */
  rest: Cell
}

/** A round portrait at the outer edge of a cell, where it is the widest. */
export function placeFace(cell: Cell): FacePlace | null {
  const depth = cell.outer - cell.inner
  const edge = cell.outer - AROUND * depth
  // It must not cross the two sides, which come closer towards the centre.
  const slope = Math.sin(Math.min(cell.angle / 2, Math.PI / 2))
  const between = (2 * (edge * slope - AROUND * depth)) / (1 + slope)
  const size = Math.min(FACE * depth, between)
  if (size < SMALLEST_FACE) return null
  return { size, radius: edge - size / 2, rest: { ...cell, outer: edge - size } }
}

/** Null when no name can be read there. `under` a face, it is written as its caption. */
export function chooseLabel(
  cell: Cell,
  names: Text[],
  given: Text | null,
  dates: number,
  tallest: number,
  under = false,
): Label | null {
  let best: Label | null = null
  let score = 0
  const tried = names.map((name) => ({ ...name, worth: WORTH[name.shortened] }))
  if (given) tried.push({ ...given, worth: GIVEN_WORTH })
  for (const { text, width, worth, shortened } of tried) {
    for (const radial of shortened === INITIALS ? [true] : [true, false]) {
      const size = Math.min(tallest, largest(cell, width, HEIGHT, radial))
      if (size < SMALLEST) continue
      const value = size * worth * (!radial ? 1 : under ? RADIAL_WORTH_UNDER : RADIAL_WORTH)
      if (value <= score) continue
      score = value
      best = { text, size, radial, dates: false }
      if (!dates || text === given?.text) continue
      const wide = Math.max(width, dates * DATES)
      const both = Math.min(tallest, largest(cell, wide, HEIGHT_WITH_DATES, radial))
      if (both * DATES >= 6.5 && both >= 0.7 * size) best = { ...best, size: both, dates: true }
    }
  }
  return best
}

/** What part of a document is on the screen, without the screen. */

export interface Box {
  width: number
  height: number
}

export interface View {
  /** 1 when the whole document is seen. */
  scale: number
  /** How far its middle is from the middle of the free part of the screen, in pixels. */
  x: number
  y: number
}

export const WHOLE: View = { scale: 1, x: 0, y: 0 }
export const CLOSEST = 12

/** Its size on the screen when the whole of it is seen, turned as it is. */
export function fitted(shape: Box, free: Box, turn: number): Box {
  const aside = turn % 180 !== 0
  const [width, height] = aside ? [shape.height, shape.width] : [shape.width, shape.height]
  const by = Math.max(0, Math.min(free.width / width, free.height / height))
  return { width: width * by, height: height * by }
}

/** An edge never comes further in than where it is when the whole is seen: what is under the pointer can stay there. */
export function hold({ scale, x, y }: View, whole: Box): View {
  const within = (at: number, size: number) => {
    const most = (size * (scale - 1)) / 2
    // Not -0, which is another number for whoever compares.
    return Math.min(most, Math.max(-most, at)) || 0
  }
  return { scale, x: within(x, whole.width), y: within(y, whole.height) }
}

/** Closer or further, while the point under the pointer stays there. */
export function zoomAt(view: View, scale: number, x: number, y: number): View {
  const wanted = Math.min(CLOSEST, Math.max(1, scale))
  const by = wanted / view.scale
  return { scale: wanted, x: x - (x - view.x) * by, y: y - (y - view.y) * by }
}

/** Of the upright image, in percent: left, top, right and bottom. */
export type Area = [number, number, number, number]

/** On the screen, from the middle of its free part, in pixels. */
export interface Point {
  x: number
  y: number
}

/** The size of the document on the screen, before it is turned. */
export function upright(whole: Box, scale: number, turn: number): Box {
  const [width, height] = turn % 180 ? [whole.height, whole.width] : [whole.width, whole.height]
  return { width: width * scale, height: height * scale }
}

/** Around the middle, clockwise, by quarter turns. */
function turnedBy({ x, y }: Point, turn: number): Point {
  for (let left = (((turn % 360) + 360) % 360) / 90; left > 0; left--) [x, y] = [0 - y, x]
  return { x, y }
}

/** What is there of the upright image, in percent. */
export function toImage(at: Point, view: View, whole: Box, turn: number): Point {
  const size = upright(whole, view.scale, turn)
  const { x, y } = turnedBy({ x: at.x - view.x, y: at.y - view.y }, -turn)
  return { x: 50 + (100 * x) / size.width, y: 50 + (100 * y) / size.height }
}

/** Where a point of the upright image is on the screen. */
export function toScreen(at: Point, view: View, whole: Box, turn: number): Point {
  const size = upright(whole, view.scale, turn)
  const { x, y } = turnedBy({ x: ((at.x - 50) * size.width) / 100, y: ((at.y - 50) * size.height) / 100 }, turn)
  return { x: x + view.x, y: y + view.y }
}

/** The two corners in their order, once turned. */
function between(one: Point, other: Point): Area {
  return [Math.min(one.x, other.x), Math.min(one.y, other.y), Math.max(one.x, other.x), Math.max(one.y, other.y)]
}

/** The part of the image that is in this window of the screen; null when there is none. */
export function seenIn([left, top, right, bottom]: Area, view: View, whole: Box, turn: number): Area | null {
  if (!whole.width || !whole.height) return null
  const corners = [toImage({ x: left, y: top }, view, whole, turn), toImage({ x: right, y: bottom }, view, whole, turn)] as const
  const part = between(...corners).map((at) => Math.min(100, Math.max(0, at))) as Area
  return part[0] < part[2] && part[1] < part[3] ? part : null
}

/** How high a line is at least to be read, in pixels. */
const READABLE = 32

/** Where the whole of a line is seen, large enough to be read. The same view when it is already so. */
export function closeTo([x1, y1, x2, y2]: Area, view: View, whole: Box, free: Box, turn: number): View {
  const seen = (from: View) => between(toScreen({ x: x1, y: y1 }, from, whole, turn), toScreen({ x: x2, y: y2 }, from, whole, turn))
  const [left, top, right, bottom] = seen(WHOLE)
  const [width, height] = [right - left, bottom - top]
  if (!width || !height) return view
  const most = Math.max(1, Math.min(CLOSEST, 0.98 * Math.min(free.width / width, free.height / height)))
  const least = Math.min(most, READABLE / (turn % 180 ? width : height))
  const scale = Math.min(most, Math.max(least, view.scale))
  const [l, t, r, b] = seen(view)
  const inside = Math.max(-l, r) <= free.width / 2 && Math.max(-t, b) <= free.height / 2
  if (scale === view.scale && inside) return view
  return hold({ scale, x: (-scale * (left + right)) / 2, y: (-scale * (top + bottom)) / 2 }, whole)
}

/** Which of these areas was touched, or the nearest one within `reach` pixels: a finger is larger than a line. */
export function touched(areas: Area[], at: Point, size: Box, reach: number): number {
  let [found, nearest] = [-1, Infinity]
  for (const [i, [left, top, right, bottom]] of areas.entries()) {
    const x = (Math.max(left - at.x, 0, at.x - right) * size.width) / 100
    const y = (Math.max(top - at.y, 0, at.y - bottom) * size.height) / 100
    const away = Math.hypot(x, y)
    if (away > reach) continue
    // Slanted lines are over each other: the one whose middle is closer.
    const middle = (Math.abs(at.y - (top + bottom) / 2) * size.height) / 100
    const far = away * 1000 + middle
    if (far < nearest) [found, nearest] = [i, far]
  }
  return found
}

/** What is held of a frame: its left, top, right and bottom sides. All of them move the whole of it. */
export type Sides = [boolean, boolean, boolean, boolean]

/** A frame that the server keeps, and that a finger can still hold. In percent. */
const SMALLEST = 1

/** The sides that are under the pointer; null out of the frame. A finger reaches within `reach` pixels. */
export function grab([left, top, right, bottom]: Area, at: Point, size: Box, reach: number): Sides | null {
  const near = (from: number, to: number, on: number, whole: number) => {
    const [first, last] = [((on - from) * whole) / 100, ((to - on) * whole) / 100]
    if (Math.min(first, last) < -reach) return null
    // Of a small frame, the closer side only: the other one stays.
    return Math.min(Math.abs(first), Math.abs(last)) > reach ? [false, false] : [Math.abs(first) <= Math.abs(last), Math.abs(last) < Math.abs(first)]
  }
  const [across, down] = [near(left, right, at.x, size.width), near(top, bottom, at.y, size.height)]
  if (!across || !down) return null
  const held: Sides = [across[0], down[0], across[1], down[1]]
  return held.some(Boolean) ? held : [true, true, true, true]
}

/** The frame once these sides moved by so many percents. It stays in the image. */
export function pull(frame: Area, held: Sides, x: number, y: number): Area {
  const within = (at: number, low: number, high: number) => Math.min(high, Math.max(low, at))
  const [left, top, right, bottom] = frame
  if (held.every(Boolean)) {
    const [across, down] = [within(x, -left, 100 - right), within(y, -top, 100 - bottom)]
    return [left + across, top + down, right + across, bottom + down]
  }
  return [
    held[0] ? within(left + x, 0, right - SMALLEST) : left,
    held[1] ? within(top + y, 0, bottom - SMALLEST) : top,
    held[2] ? within(right + x, left + SMALLEST, 100) : right,
    held[3] ? within(bottom + y, top + SMALLEST, 100) : bottom,
  ]
}

/** A frame to start from: around what was chosen, or in the middle of what is seen. */
export function frameIn([left, top, right, bottom]: Area, chosen: Area | null): Area {
  const [x, y] = [(right - left) / 4, (bottom - top) / 4]
  const [x1, y1, x2, y2] = chosen ? [chosen[0] - 1, chosen[1] - 1, chosen[2] + 1, chosen[3] + 1] : [left + x, top + y, right - x, bottom - y]
  return [Math.max(0, x1), Math.max(0, y1), Math.min(100, x2), Math.min(100, y2)]
}

/** A move on the screen, in percent of the upright image. */
export function moveOf(x: number, y: number, size: Box, turn: number): Point {
  const by = turnedBy({ x, y }, -turn)
  return { x: (100 * by.x) / size.width, y: (100 * by.y) / size.height }
}

/** The frame once its right and bottom sides on the screen moved by so many pixels. */
export function stretch(frame: Area, x: number, y: number, size: Box, turn: number): Area {
  const by = moveOf(x, y, size, turn)
  const far = turnedBy({ x: 1, y: 1 }, -turn)
  return pull(frame, [far.x < 0, far.y < 0, far.x > 0, far.y > 0], by.x, by.y)
}

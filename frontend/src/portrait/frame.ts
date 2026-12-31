/** The part of a picture that is under the circle, without the screen. */
import type { Corners } from '../person/known'
import type { Box } from '../viewer/view'

export interface Frame {
  /** The middle of the circle, from 0 to 1 across the picture and down it. */
  x: number
  y: number
  /** Its diameter: 1 is the shorter side of the picture. */
  size: number
}

/** Where nothing says where they are: as large as it can be, and a little high, where faces are. */
export const START: Frame = { x: 0.5, y: 0.4, size: 1 }

const shorter = (shape: Box) => Math.min(shape.width, shape.height)
const longer = (shape: Box) => Math.max(shape.width, shape.height)

/** The server refuses what is under half a percent of a side. */
export function smallest(shape: Box): number {
  return Math.min(1, Math.max(0.03, (0.006 * longer(shape)) / shorter(shape)))
}

/** Half of the circle, as a part of the width and of the height. */
function half({ size }: Frame, shape: Box): { x: number; y: number } {
  const radius = (size * shorter(shape)) / 2
  return { x: radius / shape.width, y: radius / shape.height }
}

/** The circle never goes out of the picture. */
export function hold(frame: Frame, shape: Box): Frame {
  const size = Math.min(1, Math.max(smallest(shape), frame.size))
  const { x, y } = half({ ...frame, size }, shape)
  const within = (at: number, edge: number) => Math.min(1 - edge, Math.max(edge, at))
  return { x: within(frame.x, x), y: within(frame.y, y), size }
}

/** The size of the whole picture on the screen, when the circle has this diameter. */
export function around(frame: Frame, shape: Box, circle: number): Box {
  const by = circle / (frame.size * shorter(shape))
  return { width: shape.width * by, height: shape.height * by }
}

/** The picture moves by that many pixels under the circle. */
export function move(frame: Frame, shape: Box, circle: number, x: number, y: number): Frame {
  const picture = around(frame, shape, circle)
  return hold({ ...frame, x: frame.x - x / picture.width, y: frame.y - y / picture.height }, shape)
}

/** Closer or further. The point at (x, y) from the middle of the circle stays there. */
export function zoom(frame: Frame, shape: Box, circle: number, size: number, x = 0, y = 0): Frame {
  const { size: wanted } = hold({ ...frame, size }, shape)
  const before = around(frame, shape, circle)
  const after = around({ ...frame, size: wanted }, shape, circle)
  return hold(
    {
      x: frame.x + x / before.width - x / after.width,
      y: frame.y + y / before.height - y / after.height,
      size: wanted,
    },
    shape,
  )
}

/** After a quarter turn of the picture, clockwise. */
export function turned({ x, y, size }: Frame): Frame {
  return { x: 1 - y, y: x, size }
}

/** Rotate `frame` and `shape` from one quarter-turn orientation to another. */
export function rotateTo(frame: Frame, shape: Box, from: number, to: number): { frame: Frame; shape: Box } {
  const steps = ((((to - from) % 360) + 360) % 360) / 90
  for (let i = 0; i < steps; i++) {
    shape = { width: shape.height, height: shape.width }
    frame = turned(frame)
  }
  return { frame, shape }
}

export function cornersOf(frame: Frame, shape: Box): Corners {
  const { x, y } = half(frame, shape)
  const percent = (at: number) => Math.min(100, Math.max(0, 100 * at))
  return {
    x1: percent(frame.x - x),
    y1: percent(frame.y - y),
    x2: percent(frame.x + x),
    y2: percent(frame.y + y),
  }
}

/** The circle around a part of the picture, which may not be a square. */
export function frameOf({ x1, y1, x2, y2 }: Corners, shape: Box): Frame {
  const side = Math.max((x2 - x1) * shape.width, (y2 - y1) * shape.height) / 100
  return hold({ x: (x1 + x2) / 200, y: (y1 + y2) / 200, size: side / shorter(shape) }, shape)
}

/** The same part, once the picture is turned clockwise by so many degrees. */
export function turnCorners(corners: Corners, degrees: number): Corners {
  let { x1, y1, x2, y2 } = corners
  for (let left = ((degrees % 360) + 360) % 360; left > 0; left -= 90) {
    ;[x1, y1, x2, y2] = [100 - y2, x1, 100 - y1, x2]
  }
  return { x1, y1, x2, y2 }
}

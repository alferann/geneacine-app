/** What part of the chart is on the screen: moving and zooming, without the screen. */
import type { Bounds } from './layout'

export interface View {
  /** Pixels for one unit of the chart. */
  zoom: number
  /** Where the centre of the chart is on the screen. */
  x: number
  y: number
}

export interface Screen {
  width: number
  height: number
}

export interface Margins {
  top: number
  bottom: number
  side: number
}

/** Somebody alone does not fill the screen. */
const LARGEST = 0.6

/** The whole chart, in the middle of what the controls leave free. */
export function fitView(bounds: Bounds, screen: Screen, margins: Margins): View {
  const width = Math.max(1, screen.width - 2 * margins.side)
  const height = Math.max(1, screen.height - margins.top - margins.bottom)
  const zoom = Math.min(
    width / (bounds.right - bounds.left),
    height / (bounds.bottom - bounds.top),
    LARGEST,
  )
  return {
    zoom,
    x: margins.side + width / 2 - (zoom * (bounds.left + bounds.right)) / 2,
    y: margins.top + height / 2 - (zoom * (bounds.top + bounds.bottom)) / 2,
  }
}

/** Closer or further, while the point under the pointer stays there. */
export function zoomAt(view: View, zoom: number, x: number, y: number): View {
  const factor = zoom / view.zoom
  return { zoom, x: x - (x - view.x) * factor, y: y - (y - view.y) * factor }
}

/** A step of the way: the points that both views share do not move in between. */
export function between(from: View, to: View, done: number): View {
  if (done >= 1) return to
  const zoom = from.zoom * (to.zoom / from.zoom) ** done
  const change = to.zoom - from.zoom
  const way = Math.abs(change) < 1e-6 * from.zoom ? done : (zoom - from.zoom) / change
  return { zoom, x: from.x + (to.x - from.x) * way, y: from.y + (to.y - from.y) * way }
}

/** Never let the chart leave the screen: a part of it stays within reach. */
export function keepInSight(view: View, bounds: Bounds, screen: Screen): View {
  const hold = (at: number, low: number, high: number, size: number) => {
    const kept = Math.min(size / 3, (high - low) * view.zoom)
    return Math.min(Math.max(at, kept - high * view.zoom), size - kept - low * view.zoom)
  }
  return {
    zoom: view.zoom,
    x: hold(view.x, bounds.left, bounds.right, screen.width),
    y: hold(view.y, bounds.top, bounds.bottom, screen.height),
  }
}

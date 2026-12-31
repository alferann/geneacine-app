/** Draws the fan on a canvas: only what is on the screen, at each image. */
import { initials, fullName, shorterNames, usualName, type Person } from '../ancestry'
import type { Tint } from '../colours'
import type { Faces } from './faces'
import { chooseLabel, DATES, HEIGHT, HEIGHT_WITH_DATES, placeFace, SMALLEST, type Text } from './label'
import { centreOf, innerRadius, outerRadius, type Fan, type Place } from './layout'
import type { Screen, View } from './view'

export type Colour = [number, number, number]

export interface Theme {
  paper: Colour
  surface: Colour
  ink: Colour
  chartInk: Colour
  soft: Colour
  line: Colour
  alert: Colour
  /** The light of what is new, and its edge. */
  shine: Colour
  shineEdge: Colour
  /** How much the names and portraits lose where the chain is broken, from 0 to 1. */
  faint: number
  portraitFaint: number
  /** One per grandparent, from left to right. */
  branches: Colour[]
  serif: string
  sans: string
}

export interface Scene {
  fan: Fan
  people: Person[]
  /** The colours of their cells, and which one each has. Null: one for each grandparent. */
  painted: { colours: Colour[]; of: number[] } | null
  /** Where the face of each is, for those who have one. */
  portraits: Map<number, string>
  faces: Faces
  /** Written under the name at the centre. */
  caption: string
  view: View
  screen: Screen
  /** Pixels of the device for one of the page. */
  density: number
  /** From 0 to 1: how far the proofs are shown. */
  proofs: number
  /** Everywhere these people are gets lit. */
  lit: Set<number>
  /** The place of a lead that is pointed at. */
  lead: Place | null
  /** Those of whom something new is known, and how strongly they shine, from 0 to 1. */
  shining: Set<number>
  glow: number
}

const TURN = Math.PI * 2
const QUARTER = Math.PI / 2
/** Letters are drawn at one size and scaled: changing the font costs far more. */
const DRAWN = 16
/** How much of the paper there is in the furthest cells, and in those not linked. */
const FURTHEST = 0.58
const FADED = 0.72
/** These colours say what they are: they fade less, not to look like others. */
const FURTHEST_PAINTED = 0.3
/** A gap between two cells that no eye can find, in pixels. */
const UNSEEN = 0.25
/** The name at the centre, in pixels. */
const SMALLEST_NAME = 7
/** The mark of a lead, from its middle to its points, in pixels. */
export const MARK = 5

export function readTheme(element: Element): Theme {
  const style = getComputedStyle(element)
  const colour = (name: string) => readToken(style, name)
  return {
    paper: colour('--paper'),
    surface: colour('--surface'),
    ink: colour('--ink'),
    chartInk: colour('--chart-ink'),
    soft: colour('--ink-soft'),
    line: colour('--line'),
    alert: colour('--alert'),
    shine: colour('--shine'),
    shineEdge: colour('--shine-edge'),
    faint: Number(style.getPropertyValue('--faint')),
    portraitFaint: Number(style.getPropertyValue('--portrait-faint')),
    branches: [1, 2, 3, 4].map((n) => colour(`--grandparent-${n}`)),
    serif: style.getPropertyValue('--serif'),
    sans: style.getPropertyValue('--sans'),
  }
}

function readToken(style: CSSStyleDeclaration, name: string): Colour {
  const said = style.getPropertyValue(name).trim().slice(1)
  // The build writes #fff for #ffffff.
  const value = parseInt(said.length === 3 ? said.replace(/./g, '$&$&') : said, 16)
  return [value >> 16, (value >> 8) & 255, value & 255]
}

/** As `cssOf` makes them for the page. */
export function readTints(element: Element, tints: Tint[]): Colour[] {
  const style = getComputedStyle(element)
  return tints.map(({ token, towards = '--ink', by = 0 }) => mix(readToken(style, token), readToken(style, towards), by / 100))
}

function mix(from: Colour, to: Colour, share: number): Colour {
  return from.map((value, i) => value + (to[i] - value) * share) as Colour
}

function css(colour: Colour, alpha = 1): string {
  return `rgb(${colour.map(Math.round).join(' ')} / ${alpha})`
}

interface Names {
  long: Text[]
  given: Text | null
  years: number
}

/** The widths of the names, measured once, away from the canvas being drawn. */
export class Letters {
  #names = new Map<Person, Names>()
  #ruler = document.createElement('canvas').getContext('2d')!

  constructor(readonly theme: Theme) {}

  /** The same, in other colours: the widths do not change. */
  in(theme: Theme): Letters {
    const same = new Letters(theme)
    same.#names = this.#names
    return same
  }

  of(person: Person): Names {
    let found = this.#names.get(person)
    if (!found) {
      const usual = usualName(person)
      found = {
        long: shorterNames(person).map((text, i) => this.#measure(text, this.theme.serif, i)),
        given: usual ? this.#measure(usual, this.theme.serif) : null,
        years: this.#measure(person.years, this.theme.sans).width,
      }
      this.#names.set(person, found)
    }
    return found
  }

  #measure(text: string, font: string, shortened = 0): Text {
    this.#ruler.font = `100px ${font}`
    const width = this.#ruler.measureText(text).width / 100
    return { text, width, shortened: shortened as Text['shortened'] }
  }
}

/** The part of the chart that the screen shows, seen from its centre. */
interface Sight {
  nearest: number
  furthest: number
  /** The middle of the angles in sight, and half of their width. */
  angle: number
  half: number
}

function sight({ view, screen }: Scene): Sight {
  const left = -view.x / view.zoom
  const top = -view.y / view.zoom
  const right = left + screen.width / view.zoom
  const bottom = top + screen.height / view.zoom
  const corners = [
    [left, top],
    [right, top],
    [left, bottom],
    [right, bottom],
  ]
  const nearX = Math.max(left, Math.min(0, right))
  const nearY = Math.max(top, Math.min(0, bottom))
  const nearest = Math.hypot(nearX, nearY)
  const angle = Math.atan2((left + right) / 2, -(top + bottom) / 2)
  const half = nearest
    ? Math.max(...corners.map(([x, y]) => Math.abs(turn(Math.atan2(x, -y) - angle))))
    : Math.PI
  return { nearest, furthest: Math.max(...corners.map(([x, y]) => Math.hypot(x, y))), angle, half }
}

/** The same angle between minus and plus half a turn. */
function turn(angle: number): number {
  return angle - TURN * Math.round(angle / TURN)
}

function visible(places: Place[], seen: Sight): Place[] {
  const found: Place[] = []
  const visit = (place: Place) => {
    if (innerRadius(place.generation) > seen.furthest) return
    const middle = (place.start + place.end) / 2
    const half = (place.end - place.start) / 2
    // Everybody beyond is between the same two sides.
    if (Math.abs(turn(middle - seen.angle)) > half + seen.half) return
    if (outerRadius(place.generation) >= seen.nearest) found.push(place)
    for (const parent of place.parents) visit(parent)
  }
  places.forEach(visit)
  return found
}

/**
 * Neighbours of the same colour, as the first of them and the angle where the last one
 * ends. Filling them at once is quicker, and leaves no pale seam in between; one path
 * with all the cells would be ten times slower than one for each.
 */
function runs(cells: Place[], zoom: number, look: (place: Place) => number): [Place, number][] {
  const found: [Place, number][] = []
  const last: [Place, number][] = []
  for (const place of cells) {
    const run = last[place.generation]
    if (
      run &&
      (place.start - run[1]) * outerRadius(place.generation) * zoom < UNSEEN &&
      look(place) === look(run[0])
    ) {
      run[1] = place.end
    } else {
      found.push((last[place.generation] = [place, place.end]))
    }
  }
  return found
}

function trace(
  path: Path2D | CanvasRenderingContext2D,
  place: Place,
  zoom: number,
  until = place.end,
): void {
  const inner = innerRadius(place.generation)
  const outer = outerRadius(place.generation)
  const start = place.start - QUARTER
  const end = until - QUARTER
  path.moveTo(inner * Math.cos(start), inner * Math.sin(start))
  if (((end - start) ** 2 * outer * zoom) / 8 < 0.1) {
    // Nobody can tell it from an arc.
    path.lineTo(inner * Math.cos(end), inner * Math.sin(end))
    path.lineTo(outer * Math.cos(end), outer * Math.sin(end))
    path.lineTo(outer * Math.cos(start), outer * Math.sin(start))
  } else {
    path.arc(0, 0, inner, start, end)
    path.arc(0, 0, outer, end, start, true)
  }
  path.closePath()
}

/** Lines around cells narrower than that would hide their colours. */
function finest(density: number): number {
  return 4 / Math.sqrt(density)
}

/** Whether an unknown parent is wide enough to be drawn. */
export function isDotted(place: Place, zoom: number, density: number): boolean {
  return (place.end - place.start) * innerRadius(place.generation) * zoom > finest(density)
}

export function paint(context: CanvasRenderingContext2D, letters: Letters, scene: Scene): void {
  const { fan, painted, view, screen, density, proofs, lit, lead } = scene
  const { theme } = letters
  const { zoom } = view
  const chart = () =>
    context.setTransform(zoom * density, 0, 0, zoom * density, view.x * density, view.y * density)
  context.setTransform(density, 0, 0, density, 0, 0)
  context.clearRect(0, 0, screen.width, screen.height)
  chart()

  const shown = visible(fan.root.parents, sight(scene))
  const cells = shown.filter((place) => place.person !== null)

  const depth = Math.max(9, fan.rings.length - 3)
  const palette = painted?.colours ?? theme.branches
  const which = (place: Place) => painted?.of[place.person!] ?? place.branch
  const furthest = painted ? FURTHEST_PAINTED : FURTHEST
  /** Two cells of a generation that look the same have the same number. */
  const look = (place: Place) => which(place) * 2 + Number(place.linked)
  const colours = new Map<number, string>()
  const colour = (place: Place) => {
    const key = place.generation * palette.length * 2 + look(place)
    let found = colours.get(key)
    if (!found) colours.set(key, (found = colourOf(place)))
    return found
  }
  const colourOf = (place: Place) => {
    const far = Math.max(0, (furthest * (place.generation - 3)) / depth)
    const own = mix(palette[which(place)], theme.paper, far)
    const near = place.generation === 2 ? mix(own, theme.ink, 0.04) : own
    return css(place.linked ? near : mix(near, theme.paper, FADED * proofs))
  }
  for (const [first, end] of runs(cells, zoom, look)) {
    context.fillStyle = colour(first)
    context.beginPath()
    trace(context, first, zoom, end)
    context.fill()
  }

  const lines = new Path2D()
  for (const place of cells) {
    const inner = innerRadius(place.generation)
    if ((place.end - place.start) * inner * zoom < finest(density)) continue
    const outer = outerRadius(place.generation)
    const start = place.start - QUARTER
    const end = place.end - QUARTER
    lines.moveTo(outer * Math.cos(start), outer * Math.sin(start))
    lines.lineTo(inner * Math.cos(start), inner * Math.sin(start))
    lines.arc(0, 0, inner, start, end)
    lines.lineTo(outer * Math.cos(end), outer * Math.sin(end))
  }
  context.strokeStyle = css(theme.line, 0.6)
  context.lineWidth = 1 / zoom
  context.stroke(lines)

  if (proofs) paintProofs(context, shown, scene, theme)

  if (scene.shining.size) paintShine(context, cells, scene, theme)

  if (lit.size || lead) {
    const outline = new Path2D()
    const here = [...lit].flatMap((person) => fan.places.get(person) ?? [])
    if (lead) here.push(lead)
    for (const place of here) if (place.child) trace(outline, place, zoom)
    context.fillStyle = css(theme.ink, 0.07)
    context.fill(outline)
    context.strokeStyle = css(theme.ink, 0.75)
    context.lineWidth = 1.2 / zoom
    context.stroke(outline)
  }

  paintNames(context, letters, cells, scene)
  chart()
  paintCentre(context, letters, scene)
}

/** Like a light behind the cell, that comes through its edges. */
const HALOES = [
  [11, 0.16],
  [6, 0.28],
  [2, 0.9],
]
function paintShine(context: CanvasRenderingContext2D, cells: Place[], { view: { zoom }, shining, glow }: Scene, { shine, shineEdge }: Theme): void {
  const here = cells.filter((place) => shining.has(place.person!))
  context.lineJoin = 'round'
  context.fillStyle = css(shine, 0.25 + 0.4 * glow)
  // Wide and pale, then narrow and bright.
  const haloes = HALOES.map(([width, alpha]) => [width / zoom, css(shineEdge, alpha * (0.35 + 0.65 * glow))] as const)
  // One path for each: a single one for all of them is much slower.
  for (const place of here) {
    context.beginPath()
    trace(context, place, zoom)
    context.fill()
    // Around a cell as thin as a line, one is enough.
    const thin = (place.end - place.start) * innerRadius(place.generation) * zoom < 6
    for (const [width, colour] of thin ? haloes.slice(1, 2) : haloes) {
      context.lineWidth = width
      context.strokeStyle = colour
      context.stroke()
    }
  }
  context.lineJoin = 'miter'
}

/** The unknown parents, dotted, those with a lead, and the first link that breaks each chain. */
function paintProofs(
  context: CanvasRenderingContext2D,
  shown: Place[],
  { view: { zoom }, density, proofs }: Scene,
  theme: Theme,
): void {
  const unknown = new Path2D()
  const breaks = new Path2D()
  const leads = new Path2D()
  for (const place of shown) {
    const inner = innerRadius(place.generation)
    if (place.person === null) {
      if (!isDotted(place, zoom, density)) continue
      trace(unknown, place, zoom)
      if (place.lead) traceMark(leads, place, zoom)
    } else if (!place.linked && place.child?.linked) {
      // A little shorter than the cell, so that two neighbours stay apart.
      const apart = Math.min(3 / zoom / inner, (place.end - place.start) / 6)
      const start = place.start - QUARTER + apart
      breaks.moveTo(inner * Math.cos(start), inner * Math.sin(start))
      breaks.arc(0, 0, inner, start, place.end - QUARTER - apart)
    }
  }
  context.strokeStyle = css(theme.soft, 0.55 * proofs)
  context.lineWidth = 1 / zoom
  context.setLineDash([2 / zoom, 3 / zoom])
  context.stroke(unknown)
  context.setLineDash([])
  // The edge keeps it apart from a cell that is narrower than it.
  context.strokeStyle = css(theme.paper, proofs)
  context.lineWidth = 3 / zoom
  context.stroke(leads)
  context.fillStyle = css(theme.ink, proofs)
  context.fill(leads)
  context.strokeStyle = css(theme.alert, proofs)
  context.lineWidth = 2.5 / zoom
  context.lineCap = 'round'
  context.stroke(breaks)
  context.lineCap = 'butt'
}

/** A diamond, as in the legend. */
function traceMark(path: Path2D, place: Place, zoom: number): void {
  const { x, y } = centreOf(place)
  const size = MARK / zoom
  path.moveTo(x, y - size)
  path.lineTo(x + size, y)
  path.lineTo(x, y + size)
  path.lineTo(x - size, y)
  path.closePath()
}

function paintNames(
  context: CanvasRenderingContext2D,
  letters: Letters,
  cells: Place[],
  { people, portraits, faces, view, screen, density, proofs }: Scene,
): void {
  const { theme } = letters
  const tallest = Math.min(26, 13 + 4 * view.zoom)
  const pixel = () => context.setTransform(density, 0, 0, density, 0, 0)
  const dates: (() => void)[] = []
  context.textAlign = 'center'
  context.textBaseline = 'alphabetic'
  context.font = `${DRAWN}px ${theme.serif}`
  for (const place of cells) {
    const outer = outerRadius(place.generation) * view.zoom
    // Most cells of a whole fan: not worth asking which name fits.
    if ((place.end - place.start) * outer < SMALLEST) continue
    const person = people[place.person!]
    const cell = {
      inner: innerRadius(place.generation) * view.zoom,
      outer,
      angle: place.end - place.start,
    }
    const middle = (place.start + place.end) / 2
    const at = (radius: number) => [view.x + radius * Math.sin(middle), view.y - radius * Math.cos(middle)]
    let [x, y] = at((cell.inner + cell.outer) / 2)
    // A name is never longer than its cell is.
    const reach = Math.max(cell.outer - cell.inner, cell.angle * cell.outer)
    if (x < -reach || y < -reach || x > screen.width + reach || y > screen.height + reach) continue
    const { long, given, years } = letters.of(person)
    const choose = (room: typeof cell, under = false) =>
      chooseLabel(room, long, place.generation <= 3 ? given : null, years, tallest, under)
    const fade = place.linked ? 0 : proofs
    const address = portraits.get(place.person!)
    const face = address ? placeFace(cell) : null
    const image = face && faces.get(address!, face.size * density)
    let label = face && image ? choose(face.rest, true) : choose(cell)
    if (face && image) {
      // A name that can be read comes before a face.
      const alone = label ? null : choose(cell)
      if (alone) label = alone
      else {
        const [left, top] = at(face.radius)
        pixel()
        context.globalAlpha = 1 - theme.portraitFaint * fade
        context.drawImage(image, left - face.size / 2, top - face.size / 2, face.size, face.size)
        context.globalAlpha = 1
        ;[x, y] = at((face.rest.inner + face.rest.outer) / 2)
      }
    }
    if (!label) continue

    const alpha = 1 - theme.faint * fade
    let rotation = label.radial ? middle - QUARTER : middle
    // Never upside down.
    if (Math.cos(rotation) < -0.2) rotation += Math.PI
    const { size } = label
    const top = -(size * (label.dates ? HEIGHT_WITH_DATES : HEIGHT)) / 2
    const write = (scale: number, down: number) => {
      const cos = Math.cos(rotation)
      const sin = Math.sin(rotation)
      const by = scale * density
      context.setTransform(
        cos * by,
        sin * by,
        -sin * by,
        cos * by,
        (x - sin * down) * density,
        (y + cos * down) * density,
      )
    }
    write(size / DRAWN, top + 0.84 * size)
    context.fillStyle = css(theme.chartInk, 0.92 * alpha)
    context.fillText(label.text, 0, 0)
    if (label.dates) {
      dates.push(() => {
        write((size * DATES) / DRAWN, top + 1.68 * size)
        context.fillStyle = css(theme.chartInk, 0.85 * alpha)
        context.fillText(person.years, 0, 0)
      })
    }
  }
  context.font = `${DRAWN}px ${theme.sans}`
  for (const write of dates) write()
}

function paintCentre(context: CanvasRenderingContext2D, letters: Letters, scene: Scene): void {
  const { theme } = letters
  const { zoom } = scene.view
  const person = scene.people[scene.fan.root.person!]
  const edge = innerRadius(2)
  context.fillStyle = css(theme.surface)
  context.beginPath()
  context.arc(0, 0, edge - 1 / zoom, 0, TURN)
  context.fill()
  if (scene.lit.has(scene.fan.root.person!)) {
    context.strokeStyle = css(theme.ink, 0.75)
    context.lineWidth = 1.2 / zoom
    context.stroke()
  }

  const name = fullName(person)
  const width = letters.of(person).long[0].width
  const size = Math.min(54, (1.72 * edge) / width)
  // Without room for the name, the initials take it all.
  const named = size * zoom >= SMALLEST_NAME
  const [y, radius] = named ? [-62, 118] : [0, 190]
  context.textAlign = 'center'
  const address = scene.portraits.get(scene.fan.root.person!)
  const image = address && scene.faces.get(address, 2 * radius * zoom * scene.density)
  if (image) context.drawImage(image, -radius, y - radius, 2 * radius, 2 * radius)
  else {
    context.fillStyle = css(mix(theme.paper, theme.ink, 0.05))
    context.beginPath()
    context.arc(0, y, radius, 0, TURN)
    context.fill()
    context.fillStyle = css(theme.ink, 0.7)
    context.font = `italic ${radius * 0.85}px ${theme.serif}`
    context.fillText(initials(person), 0, y + radius * 0.27)
  }
  if (!named) return
  context.fillStyle = css(theme.ink)
  context.font = `${size}px ${theme.serif}`
  context.fillText(name, 0, 118)
  context.fillStyle = css(theme.ink, 0.6)
  context.font = `32px ${theme.sans}`
  context.fillText(scene.caption, 0, 170)
}



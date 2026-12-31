/** The remarkable facts that /api/fun-facts gives, and where their bubbles go around the fan. */
import { fullName, holds, PROOFS, type Person, type Proof } from '../ancestry'
import { count } from '../news/words'
import { eventName } from '../person/known'
import { glue, type Chronology, type Event, type Piece } from '../time/chronology'
import type { Doubt, Model, Status } from '../viewer/reading'
import { centreOf, innerRadius, placeAt, type Fan, type Place } from './layout'
import type { Margins, Screen, View } from './view'

export type Mark = 'gardee' | 'cachee'

export interface FunFact {
  /** Always the same for the same fact, even once the tree corrects what it says. */
  id: string
  /** Elsewhere than in the fan, a number is a place in one of the lists of the answer. */
  person: number
  people: number[]
  title: Piece[]
  said: Piece[][]
  events: number[]
  links: { child: number; parent: number; proof: Proof }[]
  /** That of its weakest support; null when only a model says it. */
  proof: Proof | null
  /** Where a model read it, when it is not of the tree. */
  read: (Where & { line: number; model: Model; status: Status; doubts: Doubt[] }) | null
  /** All the way from the one at the centre to somebody known, out of the tree too. */
  path: Path | null
  /** The link that makes the place of this ancestor in the family uncertain. */
  doubt: number | null
  state: Mark | null
}

/** Where a search found a link that is not in the tree. */
interface Source {
  title: string
  page: string
  address: string
  /** Its own words. */
  passage: string
}

/** Somebody of the way: by their number, or by their name when the tree does not have them. */
export interface Step {
  person: number | null
  name: string | null
  /** What they are to the one before; null for the first one. */
  as: 'parent' | 'enfant' | null
  proof: Proof
  /** Null for a link of the tree. */
  source: Source | null
}

export interface Path {
  steps: Step[]
  known: { name: string; for: string; proof: Proof; source: Source }
  /** By somebody who made a genealogy, and not by the records. */
  published: boolean
}

/** What the searches could look for, that nothing says yet. */
export interface Question {
  person: number
  title: string
  why: Piece[]
  question: string
}

/** A place in what was read on a document. */
interface Where {
  document: number
  page: number
  reading: number
}

/** What was noted on a record and has no bubble. */
export interface Aside extends Where {
  what: string
  why: string
  /** By the application; otherwise the model left it out by itself. */
  refused: boolean
  /** Null when no line says it. */
  line: number | null
}

/** What an AI says of the events of the tree: words, and never who they are about. */
export interface Sorting {
  /** How many different texts it has not sorted yet, and how many it could not sort. */
  waiting: number
  failed: number
  /** False while the user has stopped the readings: this waits with them. */
  running: boolean
  /** Those that it says to be in every life. */
  common: Unsaid[]
  /** Those that it will never sort, and that a list of words leaves without a bubble. */
  silent: Unsaid[]
}

/** A text without a bubble, and of whom it is; `others` are not named. */
export interface Unsaid {
  title: Piece[]
  people: number[]
  others: number
}

/** What a fact rests on. */
export type Support = Pick<Event, 'id' | 'type' | 'date' | 'proof' | 'citations' | 'documents'> & { place: string; people: number[] }

export interface FunFacts extends Pick<Chronology, 'doubts' | 'citations' | 'sources' | 'documents'> {
  /** The most remarkable first. */
  facts: FunFact[]
  questions: Question[]
  /** How many times somebody known was looked for, and how many ways do not hold from here. */
  kin: { searched: number; lost: number } | null
  sorting: Sorting | null
  aside: Aside[]
  events: Support[]
  people: Person[]
}

/** What a bubble says, tied to the people of the fan. */
export interface Tied {
  id: string
  title: string
  name: string
  /** What to add when no record proves it. */
  worth: string
  person: number
  /** All those that it is about, `person` first. */
  people: number[]
  state: Mark | null
}

export const sayPieces = (pieces: Piece[]): string =>
  pieces.map((one) => (typeof one === 'string' ? glue(one) : 'said' in one ? one.said : 'type' in one ? eventName(one.type) : one.text)).join('')

/** The kept ones first, without those about somebody whom the fan does not have. */
export function tieFacts(found: FunFacts, people: Person[]): Tied[] {
  const at = new Map(people.map((one, i) => [one.id, i]))
  const placeOf = (number: number) => at.get(found.people[number].id)
  return [...found.facts]
    .sort((a, b) => Number(b.state === 'gardee') - Number(a.state === 'gardee'))
    .flatMap((fact) => {
      const person = placeOf(fact.person)
      if (person === undefined) return []
      const [name, worth] = [fullName(people[person]), worthOf(fact, found)]
      // Too long for one line of the bubble.
      const [first, ...rest] = fact.path?.published ? worth.split(', ') : []
      return {
        id: fact.id,
        title: sayPieces(fact.title),
        name: first ? `${name} · ${first}` : name,
        worth: first ? rest.join(', ') : worth,
        person,
        people: [person, ...fact.people.map(placeOf).filter((one) => one !== undefined)],
        state: fact.state,
      }
    })
}

/** "probable", "lien sans source": a bubble that says neither is about a proved fact, and
 * about somebody whom nothing doubtful ties to the family. */
export function worthOf({ proof, doubt, path }: FunFact, { doubts }: FunFacts): string {
  const link = doubt === null || holds(doubts[doubt].proof) ? '' : `lien ${PROOFS[doubts[doubt].proof]}`
  // Both have to hold on one line of the bubble.
  if (proof === null) return link ? `lu par une IA, ${link}` : 'lu par une IA, à vérifier'
  return [proof === 'prouve' || proof === 'connu' ? '' : PROOFS[proof], link, path?.published && 'd’après une généalogie publiée'].filter(Boolean).join(', ')
}

/** "Le chemin : Camille Valombre ; son parent, Barnabé Valombre, prouvé ; ...", for the list and for who hears it. */
export function sayPath({ steps }: Path, people: Person[]): string {
  const said = steps.map(({ person, name, as, proof, source }) => {
    const who = person === null ? name : fullName(people[person])
    return as ? [`son ${as}, ${who}`, PROOFS[proof], source && 'hors de l’arbre'].filter(Boolean).join(', ') : who
  })
  return `Le chemin : ${said.join(' ; ')}.`
}

/** Account for broken paths even when another one still holds. */
export function sayKin({ facts, kin }: FunFacts): string {
  if (!kin) return ''
  const lost = kin.lost > 1 ? `${kin.lost} parentés trouvées ne sont plus montrées : leur chemin ne tient plus dans l’arbre jusqu’à la personne au centre.` : 'Une parenté trouvée n’est plus montrée : son chemin ne tient plus dans l’arbre jusqu’à la personne au centre.'
  if (kin.lost) return lost
  if (facts.some(({ path }) => path)) return ''
  if (kin.searched) return `Parenté avec une personne connue : cherchée ${kin.searched} fois, personne n’a été trouvé.`
  return 'Parenté avec une personne connue : pas encore cherchée. Il se peut qu’il n’y ait personne.'
}

/** What no AI has sorted: a silence shows. */
export function saySorting({ sorting }: FunFacts): string {
  if (!sorting) return ''
  const { waiting, failed, running } = sorting
  return [
    waiting && `${count(waiting, 'texte de l’arbre attend', 'textes de l’arbre attendent')} d’être ${waiting > 1 ? 'triés' : 'trié'} par une IA. D’ici là, une liste de mots dit ce qui est marquant.`,
    waiting && !running && 'Le tri est en pause, comme la lecture des documents.',
    failed && `${count(failed, 'texte de l’arbre n’a', 'textes de l’arbre n’ont')} pas pu être ${failed > 1 ? 'triés' : 'trié'} par une IA : une liste de mots en a décidé.`,
  ].filter(Boolean).join(' ')
}

/** Every bubble has the same size, in pixels: where it goes is known before it is drawn. */
export const BUBBLE = { width: 280, height: 112 }
export const MOST_BUBBLES = 5
/** Between two of them, or between one and the centre. */
const APART = 12
/** From the cell to the bubble. */
const NEAREST = 34
const STEPS = [0, 40, 85, 135, 190, 250, 320, 400, 490]
const TURNS = 16
/** What it costs to hide a part of the fan: as many pixels further. */
const OVER = 160

/** A bubble, by its middle, from the middle of its cell: it follows it. */
export interface Bubble {
  fact: Tied
  place: Place
  dx: number
  dy: number
}

interface Point {
  x: number
  y: number
}

export function onScreen(place: Place, view: View): Point {
  const { x, y } = centreOf(place)
  return { x: view.x + x * view.zoom, y: view.y + y * view.zoom }
}

/** What the controls leave free; `side` is that of the left, `covered` what a panel hides. */
export interface Room {
  screen: Screen
  margins: Margins
  covered: number
}

function isWithin({ x, y }: Point, { screen, margins, covered }: Room, dx = 0, dy = 0): boolean {
  return (
    x - dx >= margins.side &&
    x + dx <= screen.width - covered - margins.side &&
    y - dy >= margins.top &&
    y + dy <= screen.height - margins.bottom
  )
}

/** The facts whose cell is in sight, each with that cell. */
export function inSight(facts: Tied[], fan: Fan, view: View, room: Room): { fact: Tied; place: Place }[] {
  return facts.flatMap((fact) => {
    const place = fan.places.get(fact.person)?.find((one) => isWithin(onScreen(one, view), room))
    return place ? [{ fact, place }] : []
  })
}

/** Where the line of a bubble ends: the closest point of its edge. */
export function edgeOf({ dx, dy }: Bubble): Point {
  const near = (at: number, half: number) => at - Math.max(-half, Math.min(half, at))
  return { x: near(dx, BUBBLE.width / 2), y: near(dy, BUBBLE.height / 2) }
}

/** How far a point is from a segment. */
function distance(point: Point, from: Point, to: Point): number {
  const [x, y] = [to.x - from.x, to.y - from.y]
  const along = ((point.x - from.x) * x + (point.y - from.y) * y) / (x * x + y * y || 1)
  const kept = Math.max(0, Math.min(1, along))
  return Math.hypot(point.x - from.x - kept * x, point.y - from.y - kept * y)
}

function cross(a: Point, b: Point, c: Point, d: Point): boolean {
  const side = (p: Point, q: Point, r: Point) => Math.sign((q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x))
  return side(a, b, c) !== side(a, b, d) && side(c, d, a) !== side(c, d, b)
}

/** A bubble as it is on the screen. */
function draw(bubble: Bubble, view: View) {
  const anchor = onScreen(bubble.place, view)
  const edge = edgeOf(bubble)
  return { anchor, middle: { x: anchor.x + bubble.dx, y: anchor.y + bubble.dy }, end: { x: anchor.x + edge.x, y: anchor.y + edge.y } }
}
type Drawn = ReturnType<typeof draw>

/** Whether it hides neither the centre nor one of the others, nor a line. */
function fits(one: Drawn, others: Drawn[], view: View, room: Room): boolean {
  const [halfWidth, halfHeight] = [BUBBLE.width / 2, BUBBLE.height / 2]
  if (!isWithin(one.anchor, room) || !isWithin(one.middle, room, halfWidth, halfHeight)) return false
  const centre = { x: view.x, y: view.y }
  const reach = innerRadius(2) * view.zoom + APART
  const away = Math.hypot(Math.max(0, Math.abs(centre.x - one.middle.x) - halfWidth), Math.max(0, Math.abs(centre.y - one.middle.y) - halfHeight))
  if (away < reach || distance(centre, one.anchor, one.end) < reach) return false
  const covers = ({ middle }: Drawn, from: Point, to: Point) => {
    const [x, y] = [halfWidth + APART / 2, halfHeight + APART / 2]
    const corners = [[-x, -y], [x, -y], [x, y], [-x, y]].map(([dx, dy]) => ({ x: middle.x + dx, y: middle.y + dy }))
    const inside = (at: Point) => Math.abs(at.x - middle.x) < x && Math.abs(at.y - middle.y) < y
    return inside(from) || inside(to) || corners.some((corner, i) => cross(from, to, corner, corners[(i + 1) % 4]))
  }
  return others.every(
    (other) =>
      (Math.abs(one.middle.x - other.middle.x) >= BUBBLE.width + APART || Math.abs(one.middle.y - other.middle.y) >= BUBBLE.height + APART) &&
      !covers(one, other.anchor, other.end) &&
      !covers(other, one.anchor, one.end) &&
      !cross(one.anchor, one.end, other.anchor, other.end),
  )
}

/** Those that can stay as they are while the fan moves: none ever hides another. */
export function keepFitting(bubbles: Bubble[], view: View, room: Room): Bubble[] {
  const kept: Drawn[] = []
  return bubbles.filter((bubble) => {
    const drawn = draw(bubble, view)
    if (!fits(drawn, kept, view, room)) return false
    kept.push(drawn)
    return true
  })
}

/**
 * The first facts in sight, one for each person, where there is room for their bubble:
 * close to the cell, beside the fan rather than over it. Those of `before` stay where
 * they were as long as they can.
 */
export function layBubbles(facts: Tied[], fan: Fan, view: View, room: Room, before: Bubble[] = []): Bubble[] {
  const found: Bubble[] = []
  const drawn: Drawn[] = []
  const add = (bubble: Bubble) => {
    found.push(bubble)
    drawn.push(draw(bubble, view))
  }
  for (const { fact, place } of inSight(facts, fan, view, room)) {
    if (found.length === MOST_BUBBLES) break
    if (found.some((one) => one.fact.person === fact.person)) continue
    const old = before.find((one) => one.fact.id === fact.id && one.place === place)
    const same = old && { ...old, fact }
    if (same && fits(draw(same, view), drawn, view, room)) {
      add(same)
      continue
    }
    let best: Bubble | null = null
    let least = Infinity
    const outwards = Math.atan2(centreOf(place).y, centreOf(place).x)
    for (let turn = 0; turn < TURNS; turn++) {
      const angle = outwards + (turn * 2 * Math.PI) / TURNS
      const [x, y] = [Math.cos(angle), Math.sin(angle)]
      const inside = Math.min(BUBBLE.width / 2 / Math.max(1e-6, Math.abs(x)), BUBBLE.height / 2 / Math.max(1e-6, Math.abs(y)))
      for (const step of STEPS) {
        const far = NEAREST + step
        if (far >= least) break
        const bubble = { fact, place, dx: x * (far + inside), dy: y * (far + inside) }
        const one = draw(bubble, view)
        const cost = far + (isOver(fan, view, one.middle) ? OVER : 0)
        if (cost >= least || !fits(one, drawn, view, room)) continue
        best = bubble
        least = cost
      }
    }
    if (best) add(best)
  }
  return found
}

function isOver(fan: Fan, view: View, { x, y }: Point): boolean {
  return [-1, 0, 1].some((side) => {
    const at = x + (side * BUBBLE.width) / 2
    return placeAt(fan, (at - view.x) / view.zoom, (y - view.y) / view.zoom)?.person != null
  })
}

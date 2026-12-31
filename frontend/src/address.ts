/** The address of the page: what Back, a reload and the login page bring back. */

export interface Route {
  view: 'fan' | 'flow' | 'gallery' | 'index' | 'map' | 'list' | 'trips' | 'time'
  /** Who is at the centre of the fan and of the flow, and whose panel is open. */
  centre: string | null
  person: string | null
  /** The document that is open, and the one beside it. */
  document: string | null
  beside: string | null
  /** The filters of the documents: only identifiers, never a name. */
  who: string | null
  kind: string | null
  /** On the map, the one whose panel is open. */
  place: string | null
  /** The line whose panel is open, or TRIPS for all of them. */
  trip: string | null
  /** The grandparent whose lines are not in grey. In the chronology, whoever is followed. */
  branch: string | null
  /** In the chronology, the fact or the story where something was opened: its key. */
  moment: string | null
  since: number | null
  until: number | null
  sort: string | null
  /** The sheet of what is new: NEWS, HISTORY, or the number of one that was seen. */
  news: string | null
  /** What is about to be cancelled, or put back. */
  undo: string | null
  /** RESEARCH when the searches are open, GAPS for what nobody knows yet. */
  research: string | null
}

/** All the trips, in their panel. */
export const TRIPS = 'tous'
export const NEWS = 'oui'
export const HISTORY = 'historique'
export const RESEARCH = 'oui'
export const GAPS = 'inconnu'

const NAMES = {
  view: 'vue',
  centre: 'centre',
  person: 'personne',
  document: 'document',
  beside: 'avec',
  who: 'qui',
  kind: 'type',
  place: 'lieu',
  trip: 'trajet',
  branch: 'branche',
  moment: 'moment',
  since: 'depuis',
  until: 'jusqua',
  sort: 'tri',
  news: 'nouveautes',
  undo: 'annuler',
  research: 'recherches',
} as const satisfies Record<keyof Route, string>

const VIEWS: Record<string, Route['view']> = {
  flux: 'flow',
  documents: 'gallery',
  index: 'index',
  lieux: 'map',
  liste: 'list',
  trajets: 'trips',
  chronologie: 'time',
}

export const NO_FILTER = { who: null, kind: null, place: null, trip: null, branch: null, moment: null, since: null, until: null }

export function readAddress(search = location.search): Route {
  const said = new URLSearchParams(search)
  const text = (name: keyof Route) => said.get(NAMES[name]) || null
  const year = (name: keyof Route) => (/^\d{1,4}$/.test(text(name) ?? '') ? Number(text(name)) : null)
  return {
    view: VIEWS[text('view') ?? ''] ?? 'fan',
    centre: text('centre'),
    person: text('person'),
    document: text('document'),
    beside: text('beside'),
    who: text('who'),
    kind: text('kind'),
    place: text('place'),
    trip: text('trip'),
    branch: text('branch'),
    moment: text('moment'),
    since: year('since'),
    until: year('until'),
    sort: text('sort'),
    news: text('news'),
    undo: text('undo'),
    research: text('research'),
  }
}

/** Without what is as usual. */
export function writeAddress(route: Route): string {
  const views = Object.entries(VIEWS).map(([name, view]) => [view, name])
  const said = { ...route, view: Object.fromEntries(views)[route.view] ?? null }
  return write((name) => said[name])
}

/** The same page elsewhere: what is not in the list above is not kept. */
export function keepAddress(page: string, search = location.search): string {
  const said = new URLSearchParams(search)
  return page + write((name) => said.get(NAMES[name]))
}

function write(value: (name: keyof Route) => string | number | null): string {
  const parts = (Object.keys(NAMES) as (keyof Route)[]).flatMap((name) => {
    const one = value(name)
    return one === null || one === '' ? [] : [`${NAMES[name]}=${encodeURIComponent(one)}`]
  })
  return parts.length ? `?${parts.join('&')}` : ''
}

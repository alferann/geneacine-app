<script lang="ts">
  import { tick, untrack } from 'svelte'
  import { GAPS, HISTORY, NEWS, NO_FILTER, readAddress, RESEARCH, TRIPS, writeAddress, type Route } from './address'
  import { fullName, of, usualName, type Ancestry, type Person } from './ancestry'
  import { ApiError, loadAncestry, loadAtlas, loadChronology, loadFunFacts, loadLibrary, loadMigrations, loadNews, loadOrigins, loadResearch, markFunFact } from './api'
  import { COLOURINGS, keepColouring, LEGENDS, readColouring, type Colouring, type Tint } from './colours'
  import { copy } from './copy.svelte'
  import Discard from './editing/Discard.svelte'
  import { draft } from './editing/draft.svelte'
  import Choice from './fan/Choice.svelte'
  import Doubts from './fan/Doubts.svelte'
  import { firstDoubts, proofCounts, type Doubt } from './fan/doubts'
  import { tieFacts, type FunFacts as Facts, type Mark, type Tied } from './fan/facts'
  import Fan from './fan/Fan.svelte'
  import FunFacts from './fan/FunFacts.svelte'
  import Generations from './fan/Generations.svelte'
  import { firstBreak, layFan, samePath, type Place } from './fan/layout'
  import { breakOf } from './fan/words'
  import Flow from './flow/Flow.svelte'
  import { floorsOf, MOST_FLOORS, placesOf } from './flow/layout'
  import { branchLegend, panelShare, solidityLegend } from './flow/words'
  import Filters from './gallery/Filters.svelte'
  import Gallery from './gallery/Gallery.svelte'
  import { aroundOf, choose, countUndated, sortBy, type Library } from './gallery/library'
  import Icon, { type IconName } from './Icon.svelte'
  import Menu from './Menu.svelte'
  import Centuries from './map/Centuries.svelte'
  import { centuryOf, chosenCentury, cutsAt, drawable, gatherLines, ordinal, tintOf, type Migrations } from './map/migrations'
  import PlaceList from './map/PlaceList.svelte'
  import PlacePanel from './map/PlacePanel.svelte'
  import { chosen, isLocated, lookAt, yearsOf, type Atlas } from './map/places'
  import type { Background } from './map/world'
  import TripsLegend from './map/TripsLegend.svelte'
  import TripsPanel from './map/TripsPanel.svelte'
  import WorldMap from './map/WorldMap.svelte'
  import Years from './map/Years.svelte'
  import { periodName, type Period } from './period'
  import NewsPanel from './news/NewsPanel.svelte'
  import type { News } from './news/words'
  import Legend from './origins/Legend.svelte'
  import { paintOrigins, type Origins } from './origins/origins'
  import PersonPanel from './person/PersonPanel.svelte'
  import { forgetPortraits } from './portrait/portraits.svelte'
  import ResearchPanel from './research/ResearchPanel.svelte'
  import type { Research } from './research/words'
  import Search from './search/Search.svelte'
  import { countVague, descend, follow, UNDATED, type Chronology } from './time/chronology'
  import Timeline from './time/Timeline.svelte'
  import type { Spot } from './viewer/reading'
  import Viewer from './viewer/Viewer.svelte'
  import Views from './Views.svelte'

  /** Neither what is new nor the searches. */
  const NO_SHEET = { news: null, undo: null, research: null }
  const COMMAND = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl'

  let ancestry = $state.raw<Ancestry | null>(null)
  let problem = $state<string | null>(null)
  /** The places, once they were asked for. */
  let atlas = $state.raw<Atlas | null>(null)
  let migrations = $state.raw<Migrations | null>(null)
  /** What is shown: it is in the address, so that Back and a reload work. */
  let route = $state.raw(readAddress())
  const { centre, person: opened } = $derived(route)
  const documents = $derived(route.view === 'gallery' || route.view === 'index')
  const trips = $derived(route.view === 'trips')
  const timed = $derived(route.view === 'time')
  const places = $derived(route.view === 'map' || route.view === 'list' || trips || timed)
  /** The ancestors, in one of their two views. */
  const tree = $derived(!documents && !places)
  const flowing = $derived(route.view === 'flow')
  let generations = $state(Infinity)
  /** Whether the fan has the mark of a lead. */
  let hinted = $state(false)
  let proofs = $state(false)
  let colouring = $state(readColouring())
  /** Where the user clicked, for somebody who has several places. */
  let clicked = $state.raw<Place | null>(null)
  /** The doubtful link that the flow shows, while the panel of its child is open. */
  let aimed = $state.raw<Place | null>(null)
  let byKeyboard = $state(true)
  let searching = $state(false)
  /** Looking for the document to put beside the one that is open. */
  let comparing = $state(false)
  let width = $state(0)
  let height = $state(0)
  /** What the open panel hides, on the right: on a phone, everything. */
  let hidden = $state(0)
  /** The height of the controls at the bottom: two lines where one is too short. */
  let below = $state(0)
  let legend = $state(0)
  /** The same of what is said when nobody has a parent yet. The fan lets a legend of one
   * line cover its edge: not this. */
  let alone = $state(0)
  const ONE_LINE = 40
  let full = $state(false)
  let zoom = $state(1)
  let fan = $state<Fan>()
  let flow = $state<Flow>()
  let panel = $state<PersonPanel>()
  let gallery = $state<Gallery>()
  let world = $state<WorldMap>()
  let placeList = $state<PlaceList>()
  let placePanel = $state<PlacePanel>()
  let timeline = $state<Timeline>()
  let tripsLegend = $state<TripsLegend>()
  let tripsPanel = $state<TripsPanel>()
  /** The view that is shown. */
  const page = $derived(documents ? gallery : places ? (world ?? placeList ?? timeline) : (fan ?? flow))
  const placed = $derived(places && route.news === null && route.research === null ? route.place : null)
  /** The line whose panel is open, or TRIPS. */
  const travelled = $derived(trips && placed === null && route.news === null && route.research === null ? route.trip : null)

  /** One panel at a time beside the page: somebody, then what is new or the searches, then a place. */
  const beside = $derived(opened !== null || route.news !== null || route.research !== null || (placed !== null && atlas !== null) || (travelled !== null && migrations !== null))
  const buried = $derived(beside && hidden >= width)
  const covered = $derived(!beside || buried ? 0 : hidden)
  /** What is left for the controls. */
  const room = $derived(width - covered)

  const people = $derived(ancestry?.people ?? [])
  const index = $derived(
    Math.max(
      0,
      people.findIndex((one) => one.id === (centre ?? ancestry?.you)),
    ),
  )
  const central = $derived(people[index] as Person | undefined)
  const you = $derived(people.find((one) => one.id === ancestry?.you))
  const everything = $derived(central ? layFan(people, index) : null)
  /** Each ancestor counts once, wherever they are. */
  const { known, linked } = $derived(proofs && central ? proofCounts(people, index) : { known: 0, linked: 0 })
  /** Beyond, it is not where to search first any more. */
  const MOST_DOUBTS = 5
  const doubts = $derived(proofs && central ? firstDoubts(people, index).slice(0, MOST_DOUBTS) : [])
  /** The place of the open panel, when it is about somebody of the fan. */
  const selected = $derived.by(() => {
    const at = people.findIndex((one) => one.id === opened)
    if (!everything) return null
    const path = clicked?.person === at ? samePath(everything, clicked) : null
    return path ?? everything.places.get(at)?.[0] ?? null
  })

  /** The centre being asked for; undefined when nothing is awaited. */
  let awaited: string | null | undefined
  /** The tree was written since `ancestry` came. */
  let stale = false
  let loads = 0

  async function load() {
    problem = null
    const wanted = (awaited = centre)
    const turn = ++loads
    // Something else was asked for since: what comes is too late.
    const late = () => awaited !== wanted || turn !== loads
    try {
      let found = await loadAncestry()
      // Somebody who is not an ancestor of the usual centre.
      if (!late() && wanted !== null && !found.people.some((one) => one.id === wanted)) {
        try {
          found = await loadAncestry(wanted)
        } catch (error) {
          if (late() || !(error instanceof ApiError && error.status === 404)) throw error
          route = { ...route, centre: null }
        }
      }
      if (late()) return
      awaited = undefined
      stale = false
      const again = ancestry !== null
      const held = document.activeElement?.closest('.page') ? document.activeElement : null
      ancestry = found
      // A correction may have proved or removed the link the panel was showing.
      if (aimed) {
        const link = everything && samePath(everything, aimed)
        aimed = link && link.child === selected && firstBreak(link) === link ? link : null
      }
      // Another fan takes the place of the one that had the keyboard.
      const free = !beside && !searching && tree && route.document === null
      if (again) tick().then(() => (free || held?.isConnected === false) && page?.focus())
    } catch (error) {
      if (late()) return
      awaited = undefined
      problem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  load()

  function reload() {
    stale = true
    load()
  }

  /** The fan has « Preuves » for that: each of its cells is a person, whatever the way. */
  const colour = $derived(colouring === 'proof' && !flowing ? 'branch' : colouring)
  const regional = $derived(colour === 'origin' || colour === 'place')
  let origins = $state.raw<Origins | null>(null)
  let originsProblem = $state<string | null>(null)
  /** Null as long as they are not those of these people: the grandparents give the colours. */
  const painted = $derived.by(() => {
    if ((colour !== 'origin' && colour !== 'place') || !origins || !everything) return null
    const drawn = flowing ? ribbons.known.map(({ person }) => person!) : [...everything.places.keys()]
    return paintOrigins(origins, people, [...new Set(drawn)].filter((one) => one !== index), colour)
  })
  const COLOURS = Object.entries(COLOURINGS).map(([value, label]) => ({ value: value as Colouring, label }))

  const floors = $derived(everything ? floorsOf(everything, generations) : 1)
  const ribbons = $derived(everything ? placesOf(everything, floors) : { known: [], unknown: [] })
  /** What the colours of the flow say; null until they come. */
  const entries = $derived.by(() => {
    if (regional || !flowing || !everything) return painted?.legend ?? null
    return colour === 'proof' ? solidityLegend(ribbons.known.slice(1)) : branchLegend(people, everything)
  })

  /** What the legend of the fan tells. */
  const provable = $derived(!flowing && proofs && (known > 0 || hinted))
  const coloured = $derived((flowing || regional) && (everything?.rings.length ?? 0) > 1)

  let originsLoads = 0
  async function loadColours() {
    originsProblem = null
    const turn = ++originsLoads
    try {
      const found = await loadOrigins(people[0].id)
      if (turn === originsLoads) origins = found
    } catch (error) {
      if (turn !== originsLoads) return
      // Those before may not be true any more.
      origins = null
      originsProblem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  // Again each time that the tree comes: it may have been corrected.
  $effect(() => {
    if (regional && people.length) untrack(loadColours)
  })

  let remarked = $state(false)
  let facts = $state.raw<Facts | null>(null)
  let factsProblem = $state<string | null>(null)
  let funFacts = $state<FunFacts>()
  /** Those whose cell is in sight, and whom the one that is read is about. */
  let sighted = $state.raw<string[]>([])
  let pointed = $state.raw<number[]>([])
  /** No room for bubbles around the fan. */
  const single = $derived(room <= 800 || height <= 640)
  const tied = $derived(remarked && facts ? tieFacts(facts, people) : [])
  const bubbles = $derived(tied.filter(({ state }) => state !== 'cachee'))

  let factsLoads = 0
  /** Whose facts they are, and how many were kept or hidden since. */
  let factsOf: string | null = null
  let marks = 0
  async function loadFacts() {
    factsProblem = null
    const { id } = central!
    if (id !== factsOf) facts = null
    factsOf = id
    const [turn, before] = [++factsLoads, marks]
    try {
      const found = await loadFunFacts(id)
      if (turn !== factsLoads) return
      if (marks !== before) return loadFacts()
      facts = found
    } catch (error) {
      if (turn !== factsLoads) return
      // Those before may not be true any more.
      facts = null
      factsProblem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  // Again each time that the tree comes: it may have been corrected.
  $effect(() => {
    if (remarked && tree && !flowing && central) untrack(loadFacts)
  })

  async function markFact(id: string, state: Mark | null): Promise<string | null> {
    try {
      await markFunFact(id, state)
    } catch (error) {
      return error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
    marks++
    if (facts) facts = { ...facts, facts: facts.facts.map((one) => (one.id === id ? { ...one, state } : one)) }
    // Only the mark may have held it.
    if (state === null) void loadFacts()
    return null
  }

  const toSearches = () => (route.research === RESEARCH && opened === null ? searches?.focus() : openResearch())

  async function showFact({ person }: Tied, below: number) {
    // Hidden by the user: up to them is enough.
    const generation = everything?.places.get(person)?.[0].generation ?? 0
    if (generation > generations) {
      generations = generation
      await tick()
    }
    return fan?.show(person, below) ?? null
  }

  let news = $state.raw<News | null>(null)
  let newsProblem = $state<string | null>(null)
  let sheet = $state<NewsPanel>()

  let newsLoads = 0
  async function loadWhatIsNew() {
    newsProblem = null
    const turn = ++newsLoads
    try {
      const found = await loadNews()
      if (turn === newsLoads) news = found
    } catch (error) {
      if (turn === newsLoads) newsProblem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }

  let research = $state.raw<Research | null>(null)
  let researchProblem = $state<string | null>(null)
  let searches = $state<ResearchPanel>()

  let researchLoads = 0
  async function loadSearches() {
    const turn = ++researchLoads
    try {
      const found = await loadResearch()
      if (turn !== researchLoads) return
      const known = research
      research = found
      researchProblem = null
      // The searches wrote: the page behind their list is not the tree any more.
      if (known && found.written !== known.written) treeChanged()
    } catch (error) {
      if (turn === researchLoads) researchProblem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  /** What was just answered goes at once, even if the next question cannot come. */
  function replied() {
    if (research) research = { ...research, asked: null }
    loadSearches()
  }
  function openResearch() {
    // It may be under somebody.
    if (route.research === RESEARCH) close()
    else openStep({ ...NO_SHEET, person: null, research: RESEARCH })
  }
  /** At the climb. */
  async function openClimb() {
    openResearch()
    await tick()
    searches?.showClimb()
  }
  /** What going up from the one at the centre will do, or where it is. */
  async function climbFrom({ id }: Person) {
    if (research?.climb?.id === id) return openClimb()
    if (id === opened) panel?.focus()
    else open(id)
    await tick()
    panel?.askClimb()
  }
  function closeResearch() {
    if (route.research === GAPS) go({ research: null })
    else closeStep({ research: null })
  }
  const leaveGaps = () => closeStep({ research: RESEARCH })

  /** On a phone, the page stays open for days: to come back to it is a visit too. */
  const VISIT = 30 * 60_000
  let visited = 0
  async function visit() {
    if (document.hidden || Date.now() - visited < VISIT) return
    visited = Date.now()
    const known = news
    loadSearches()
    await loadWhatIsNew()
    if (!news?.new || news.mark === known?.mark) return
    if (known) reload()
    // It opens by itself, unless the user came to read something else.
    if (!beside && placed === null && travelled === null && route.document === null && !searching) openStep({ news: NEWS })
  }
  visit()

  /** What was opened last closes: Back would have done the same. */
  const STEP = 'step'
  function openStep(to: Partial<Route>, instead = false) {
    const state = instead ? history.state : STEP
    if (go(to, instead)) history.replaceState(state, '')
  }
  function closeStep(to: Partial<Route>) {
    if (history.state === STEP) history.back()
    else go(to)
  }

  /** `written` is what was just cancelled or put back: the user may have left it since. */
  function stepBack(written: string | null = null) {
    if (written !== null && route.undo !== written) {
      // Nothing to close any more.
    } else if (route.undo !== null) closeStep({ undo: null })
    else if (route.news === HISTORY) closeStep({ news: NEWS })
    else if (route.news !== NEWS) closeStep({ news: HISTORY })
    else closeNews()
    if (written !== null) treeChanged()
  }

  /** People came or went, or are not the same. */
  function treeChanged() {
    reload()
    loadWhatIsNew()
    if (library) loadDocuments()
    if (atlas) loadPlaces()
  }

  function closeNews() {
    const deep = route.undo !== null || route.news !== NEWS
    if (deep) go({ news: null, undo: null })
    else closeStep({ news: null })
  }

  /** `instead` when Back must not come here again. False while the user is asked whether to
   * lose what is being typed. */
  function go(to: Partial<Route>, instead = false): boolean {
    clearTimeout(periodTimer)
    // Keep a slider move that has not yet been written to the address.
    const kept = moving && !('since' in to) && !('until' in to) ? moving : {}
    const next = { ...route, ...kept, ...to }
    if (loses(next)) {
      draft.then = () => go(to, instead)
      return false
    }
    if (next.centre === ancestry?.you) next.centre = null
    const address = location.pathname + writeAddress(next)
    if (instead) history.replaceState(null, '', address)
    else history.pushState(null, '', address)
    arrive()
    return true
  }

  /** What is being typed is on the panel, or beside a document. */
  function loses(next: Route): boolean {
    return draft.typed && (['person', 'document', 'beside'] as const).some((name) => next[name] !== route[name])
  }

  /** Back or Forward. */
  function travel() {
    if (!loses(readAddress())) {
      const { branch, since, until } = route
      const left = timed
      arrive()
      // Other people or years are shown again: what was read is elsewhere on the page.
      const other = route.branch !== branch || route.since !== since || route.until !== until
      if (left && timed && other && route.moment !== null) tick().then(() => timeline?.returnTo(route.moment!))
      return
    }
    // The page moved already: the address comes back until the user agrees.
    history.pushState(null, '', location.pathname + writeAddress(route))
    draft.then = () => history.back()
  }

  function arrive() {
    const before = route
    route = readAddress()
    const moved = route.view !== before.view
    if (moved || route.place !== null) marked = null
    clearTimeout(periodTimer)
    moving = null
    if (route.person !== before.person || route.centre !== before.centre) clicked = aimed = null
    if (moved || (['document', 'person', 'place', 'trip', 'branch', 'news', 'research'] as const).some((name) => route[name] !== before[name])) playing = false
    const closed = (name: 'document' | 'person' | 'news' | 'research' | 'place' | 'trip') => before[name] !== null && route[name] === null
    if (closed('document')) backTo(before.document!)
    else if (route.document !== null || route.news !== null || route.research !== null) {
      // What is open there takes the keys by itself.
    } else if (closed('person') || ((closed('news') || closed('research')) && opened === null)) backToPage()
    else if (closed('place') && places) {
      const left = before.place
      tick().then(() => (timed ? timeline?.focus() : (world ?? placeList)?.focus(left)))
    } else if (closed('trip') && trips && placed === null) tick().then(() => tripsLegend?.focus())
    else if (moved && opened === null) {
      // What was pressed may be gone with the other view.
      tick().then(() => document.activeElement === document.body && backToPage())
    }
    const wanted = centre ?? ancestry?.you
    if (ancestry && !stale && (wanted ? people.some((one) => one.id === wanted) : !people.length)) {
      problem = null
      awaited = undefined
    } else if (awaited !== centre) load()
  }

  function putAtCentre(id: string | null) {
    go({ view: flowing ? 'flow' : 'fan', centre: id, person: null, ...NO_SHEET, ...NO_FILTER, sort: null })
    backToPage()
  }

  /** Once the panel is gone: on a phone, nothing can have the focus behind it. */
  function backToPage() {
    tick().then(() => (placed !== null ? placePanel : travelled !== null ? tripsPanel : (page ?? later))?.focus())
  }

  /** The viewer closes on the document it showed, wherever it is on the page. */
  async function backTo(id: string) {
    await tick()
    // The same document can be that of many facts.
    const here = fromTime
    fromTime = false
    if (here && timeline) return timeline.focus()
    const matches = document.querySelectorAll<HTMLElement>(`[data-document="${CSS.escape(id)}"]`)
    const there = [...matches].find((one) => !one.closest('[inert]'))
    if (there) there.focus()
    else if (opened !== null) panel?.focus()
    else if (route.news !== null) sheet?.focus()
    else if (route.research !== null) searches?.focus()
    else if (placed !== null) placePanel?.focus()
    else (page ?? later).focus()
  }

  /** Other documents are shown: from the first one. */
  async function filter(to: Partial<Route>) {
    go(to)
    scrollTo(0, 0)
    await tick()
    if (document.activeElement === document.body) gallery?.focus()
  }

  /** `keyboard` when the panel takes the focus. */
  function open(id: string, keyboard = true) {
    byKeyboard = keyboard
    if (id !== opened || route.document !== null) go({ person: id, document: null, beside: null })
  }

  function openDocument(id: string) {
    go({ document: id, beside: null })
  }

  /** Where the document that is open was to be read, for the time that it is. */
  let spot = $state.raw<Spot | null>(null)
  $effect(() => {
    if (route.document === null) spot = null
  })

  function openAt(id: string, at: Spot | null = null) {
    spot = at
    openDocument(id)
  }

  function select(place: Place | null, keyboard: boolean) {
    if (!place) {
      if (opened !== null) go({ person: null })
      return
    }
    // Nobody is there yet: the leads are with the child.
    const somebody = place.person === null ? place.child! : place
    open(people[somebody.person!].id, keyboard)
    clicked = somebody
    aimed = null
    if (place.lead) tick().then(() => panel?.showLeads())
  }

  /** Where the link is in the fan, and the panel of the child. */
  async function showDoubt({ child, role }: Doubt) {
    const generation = everything?.places.get(child)?.find((place) => place.linked)?.generation ?? 0
    // Hidden by the user: up to the parent is enough.
    if (generation >= generations) {
      generations = generation + 1
      await tick()
    }
    const id = people[child].id
    if (id === opened) panel?.focus()
    else open(id)
    clicked = fan?.showLink(child, role) ?? null
  }

  /** The same from a ribbon: this very way, and the panel tells the link. */
  function showWeak() {
    const weak = firstBreak(selected!)!
    // Hidden by the user: up to the parent is enough.
    generations = Math.max(generations, weak.generation)
    open(people[weak.child!.person!].id)
    clicked = weak.child
    aimed = weak
  }

  /** On a narrow page, only the button of the other view is there: it takes the keys. */
  async function turnTo(view: 'fan' | 'flow', event: MouseEvent) {
    if (route.view === view) return
    const pressed = event.currentTarget as HTMLElement
    go({ view })
    await tick()
    if (pressed.offsetParent === null) pressed.parentElement!.querySelector<HTMLElement>('[aria-pressed="false"]')!.focus()
  }

  function close() {
    go({ person: null })
  }

  function key(event: KeyboardEvent) {
    if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === 'k') {
      event.preventDefault()
      if (!comparing) searching = true
    }
    // Wherever the focus is, unless something else is open and closes first.
    const first = route.document === null && !searching && !event.defaultPrevented
    if (event.key !== 'Escape' || !first) return
    if (opened !== null) close()
    else if (route.news !== null) stepBack()
    else if (route.research === GAPS) leaveGaps()
    else if (route.research !== null) closeResearch()
    else if (placed !== null) closePlace()
    else if (travelled !== null) closeTrip()
  }

  let library = $state.raw<Library | null>(null)
  let libraryProblem = $state<string | null>(null)

  async function loadDocuments() {
    libraryProblem = null
    try {
      library = await loadLibrary()
    } catch (error) {
      libraryProblem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  const needed = $derived(documents || route.document !== null || placed !== null)
  $effect(() => {
    if (needed) untrack(() => library || loadDocuments())
  })

  const shown = $derived(library ? sortBy(choose(library.documents, route), route.sort) : [])

  let atlasProblem = $state<string | null>(null)
  /** Why the map cannot be shown: the list takes its place. */
  let mapProblem = $state<string | null>(null)
  /** The place or the trip to find on the map, without its panel. */
  let marked = $state<string | null>(null)
  let background = $state<Background>('coming')
  /** The years while their slider moves: the address only has the last ones. */
  let moving = $state.raw<Period | null>(null)
  let periodTimer: ReturnType<typeof setTimeout> | undefined
  $effect(() => () => clearTimeout(periodTimer))

  function movePeriod(period: Period) {
    moving = period
    if (timed) scrollTo(0, 0)
    // An address for each year crossed would be too many.
    clearTimeout(periodTimer)
    periodTimer = setTimeout(() => go({ since: period.since, until: period.until }, true), 250)
  }

  const choosePeriod = ({ since, until }: Period) => void go({ since, until }, true)

  async function loadPlaces() {
    atlasProblem = null
    try {
      atlas = await loadAtlas()
    } catch (error) {
      atlasProblem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  $effect(() => {
    if (places) untrack(() => atlas || loadPlaces())
  })

  // One by one: what depends on them stays as it is when only a panel opens.
  const since = $derived((moving ?? route).since)
  const until = $derived((moving ?? route).until)
  const period = $derived({ since, until })
  const ofPlace = $derived({ ...NO_FILTER, place: placed, ...period })
  const placeDocuments = $derived(library && placed !== null ? sortBy(choose(library.documents, ofPlace), null) : null)
  const around = $derived(
    library && route.document !== null
      ? aroundOf(route.document, library.documents, documents ? shown : (placeDocuments ?? []), opened)
      : [],
  )
  const spots = $derived(atlas ? lookAt(atlas, period) : [])
  const seen = $derived(chosen(spots, period))
  const years = $derived(yearsOf(atlas?.events ?? []))
  const undated = $derived(spots.reduce((sum, one) => sum + one.undated, 0))
  /** How many places the map cannot show. */
  const lost = $derived(seen.filter((spot) => !isLocated(spot)).length)
  const mapped = $derived((route.view === 'map' || trips) && mapProblem === null)

  let chronology = $state.raw<Chronology | null>(null)
  let chronologyProblem = $state<string | null>(null)
  /** The century that is on the screen. */
  let century = $state<number | null>(null)
  /** Whether the open document was opened from there. */
  let fromTime = false
  let chronologyLoads = 0
  /** What had the keys is gone, and the chronology that takes them is not there yet. */
  let awaitedByKeys = false
  const later = { focus: () => void (awaitedByKeys = timed) }
  async function loadTimeline() {
    // It is that of the family of whom the fan is about.
    if (!ancestry) return load()
    chronologyProblem = null
    const turn = ++chronologyLoads
    try {
      const found = await loadChronology(central?.id ?? null)
      if (turn === chronologyLoads) chronology = found
    } catch (error) {
      if (turn !== chronologyLoads) return
      // The one before may not be true any more.
      chronology = null
      chronologyProblem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
    await tick()
    if (awaitedByKeys && document.activeElement === document.body) timeline?.focus()
    awaitedByKeys = false
  }
  // Again each time that the tree comes: it may have been corrected.
  $effect(() => {
    if (timed && ancestry) untrack(loadTimeline)
  })

  const followed = $derived(timed && chronology ? follow(chronology, route.branch) : null)
  const sections = $derived(timed && chronology ? descend(chronology, followed, period) : [])
  /** Everybody, the four branches, and the line that was asked for from somebody. */
  const ways = $derived.by(() => {
    const all: { value: string | null; label: string; tint?: Tint }[] = [{ value: null, label: 'Toute la famille' }]
    const isThere = (id: string | null) => all.some(({ value }) => value === id)
    for (const { at, person } of chronology?.branches ?? []) {
      const one = chronology!.people[person]
      // Cousins who married can have the same grandparent on two sides.
      if (!isThere(one.id)) all.push({ value: one.id, label: `Branche ${of(fullName(one))}`, tint: tintOf(at) })
    }
    if (isThere(route.branch)) return all
    const one = chronology?.people.find(({ id }) => id === route.branch)
    return [...all, { value: route.branch, label: one ? `Lignée ${of(fullName(one))}` : 'Personne non reliée à la famille' }]
  })
  const way = $derived(ways.find(({ value }) => value === route.branch)!.label)

  function followLine(id: string) {
    if (go({ ...NO_FILTER, view: 'time', branch: id, person: null, sort: null, ...NO_SHEET })) scrollTo(0, 0)
  }

  /** What they open is written in the address with where it was. */
  function openFrom(moment: string, open: () => void) {
    route = { ...route, moment }
    open()
  }

  let migrationsProblem = $state<string | null>(null)
  let migrationsLoads = 0
  async function loadTrips() {
    // The branches are those of whom the fan is about.
    if (!ancestry) return load()
    migrationsProblem = null
    const turn = ++migrationsLoads
    try {
      const found = await loadMigrations(central?.id ?? null)
      if (turn === migrationsLoads) migrations = found
    } catch (error) {
      if (turn !== migrationsLoads) return
      // Those before may not be true any more.
      migrations = null
      migrationsProblem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  // Again each time that the tree comes: it may have been corrected.
  $effect(() => {
    if (trips && ancestry) untrack(loadTrips)
  })

  const lines = $derived(trips && migrations ? gatherLines(migrations, period) : [])
  /** 0 to 3, the grandparent whose lines are not in grey. */
  const branch = $derived(migrations?.branches.find(({ person }) => migrations!.people[person].id === route.branch)?.at ?? null)
  const cuts = $derived(trips && migrations ? cutsAt(migrations, period, branch) : new Map<string, number>())
  const drawn = $derived(drawable(lines, branch, travelled ?? marked))
  /** The two ends of a line are there, even when nothing else is known there in these years. */
  const mapSpots = $derived.by(() => {
    if (!lines.length) return seen
    const ids = new Set([...drawn.flatMap(({ from, to }) => [from.id, to.id]), ...seen.map(({ place }) => place.id)])
    return spots.filter(({ place }) => ids.has(place.id))
  })
  const centuries = $derived.by((): [number, number] | null => {
    const found = trips && migrations && yearsOf(migrations.trips)
    return found ? [centuryOf(found[0]), centuryOf(found[1])] : null
  })
  let playing = $state(false)
  let folded = $state(0)

  const PLACES: { is: Route['view']; name: string; icon: IconName }[] = [
    { is: 'map', name: 'Carte', icon: 'place' },
    { is: 'trips', name: 'Trajets', icon: 'paths' },
    { is: 'time', name: 'Chronologie', icon: 'clock' },
    { is: 'list', name: 'Liste', icon: 'list' },
  ]
  /** The list takes the place of a map that cannot be shown. */
  const shownPlaces = $derived(trips || timed || mapped ? route.view : 'list')

  function turnPlaces(view: Route['view']) {
    if (view === 'map' || view === 'trips') mapProblem = null
    if (view === route.view) return
    go({ view, trip: null, moment: null, ...((view === 'map' || view === 'list') && { branch: null }) })
  }

  function openTrip(key: string) {
    if (key !== travelled || opened !== null) go({ trip: key, place: null, person: null, ...NO_SHEET })
  }

  function closeTrip() {
    go({ trip: null })
  }

  function showTripOnMap() {
    const key = travelled
    closeTrip()
    marked = key
  }

  function openPlace(id: string) {
    if (id !== placed || opened !== null) go({ place: id, trip: null, person: null, ...NO_SHEET })
  }

  function closePlace() {
    go({ place: null })
  }

  /** On a phone, the panel would hide the map: its place is only marked there. */
  function showOnMap() {
    if (!buried) return go({ view: 'map' })
    const id = placed
    go({ view: 'map', place: null })
    marked = id
  }

  function findPlace(id: string) {
    go({ ...NO_FILTER, view: 'map', place: id, person: null, document: null, beside: null, sort: null, ...NO_SHEET })
    // Already there, the map may be anywhere.
    tick().then(() => world?.show(id))
  }

  function toggleFull() {
    if (document.fullscreenElement) document.exitFullscreen()
    else document.documentElement.requestFullscreen()
  }
</script>

<svelte:window
  onpopstate={travel}
  onkeydown={key}
  onbeforeunload={(event) => draft.typed && event.preventDefault()}
  bind:innerWidth={width}
  bind:innerHeight={height}
/>
<svelte:document onfullscreenchange={() => (full = !!document.fullscreenElement)} onvisibilitychange={visit} />

{#snippet waiting(problem: string | null, reassuring: string, retry: () => void)}
  <main class="message">
    {#if problem}
      <h2>{problem}</h2>
      <p>{reassuring}</p>
      <button class="pill" onclick={retry}>Réessayer</button>
    {:else}
      <p class="slow" role="status">Chargement…</p>
    {/if}
  </main>
{/snippet}

{#snippet nobody()}
  Aucun parent {of((central && usualName(central)) || 'cette personne')} n’est encore dans l’arbre.
  {#if central}
    <button class="pill climb" onclick={() => climbFrom(central)}>
      <Icon name="up" /> {research?.climb?.id === central.id ? 'Voir sa remontée' : 'Chercher ses parents'}
    </button>
  {/if}
  {#if central === you}<span class="import">Ou importez un arbre plus complet avec <code>geneacine importer</code>.</span>{/if}
{/snippet}

{#snippet fullScreen()}
  {#if document.fullscreenEnabled}
    <button class="pill full" aria-label={full ? 'Quitter le plein écran' : 'Plein écran'} onclick={toggleFull}>
      <Icon name={full ? 'reduce' : 'expand'} />
    </button>
  {/if}
{/snippet}

{#snippet chosenName()}{ordinal(chosenCentury(period)!)} s<span class="long">iècle</span><span class="brief">.</span>{/snippet}

{#snippet slider(years: [number, number] | null, undated: number)}
  {#if years}
    <Years
      {years}
      {period}
      {undated}
      onmove={movePeriod}
      onchange={choosePeriod}
      name={(trips || timed) && chosenCentury(period) ? chosenName : undefined}
    />
  {/if}
{/snippet}

<div
  class={['page', { short: room <= 1200, crowded: room <= (documents ? 920 : places ? 1140 : 1000), tight: room <= 800, narrow: room <= (places ? 860 : 620), iconic: places && room <= 620, tighter: room <= (places ? 420 : 380), compact: room <= (places ? 420 : documents ? 380 : 440), tightest: room <= (places ? 358 : 370) }]}
  inert={buried}
  style:--covered="{covered}px"
>
  {#if timed}
    {#if chronology}
      <Timeline
        bind:this={timeline}
        found={chronology}
        {sections}
        followed={route.branch === null ? null : way}
        years={periodName(period)}
        start={route.moment}
        {covered}
        {below}
        bind:century
        onperson={(id, item) => openFrom(item, () => open(id))}
        onplace={(id, item) => openFrom(item, () => openPlace(id))}
        ondocument={(id, item) => openFrom(item, () => ((fromTime = true), openDocument(id)))}
        onall={() => {
          go({ branch: null, since: null, until: null }, true)
          scrollTo(0, 0)
          tick().then(() => timeline?.focus())
        }}
      />
    {:else}
      {@render waiting(chronologyProblem ?? (ancestry ? null : problem), 'Vos données n’ont pas bougé.', () => (later.focus(), loadTimeline()))}
    {/if}
  {:else if places}
    {#if atlas && !atlas.places.length}
      <main class="message">
        <h2>Aucun lieu</h2>
        <p>Ceux de votre arbre viennent ici quand vous l’importez.</p>
      </main>
    {:else if atlas && mapped}
      <WorldMap
        bind:this={world}
        spots={mapSpots}
        selected={placed ?? marked}
        {covered}
        below={trips ? below + legend + 10 : below}
        bind:background
        lines={trips && migrations ? drawn : null}
        {branch}
        trip={travelled ?? marked}
        bind:folded
        {cuts}
        onopen={openPlace}
        ontrip={openTrip}
        onfail={(reason) => (mapProblem = reason)}
      />
    {:else if atlas}
      <PlaceList
        bind:this={placeList}
        spots={seen}
        selected={placed}
        left={spots.length - seen.length}
        notice={route.view === 'list' ? null : mapProblem}
        {covered}
        below={trips ? below + legend + 10 : below}
        onopen={openPlace}
      />
    {:else}{@render waiting(atlasProblem, 'Vos lieux n’ont pas bougé.', loadPlaces)}{/if}
  {:else if documents}
    {#if library}
      <Gallery bind:this={gallery} {library} {shown} {route} {covered} onopen={openDocument} onchange={filter} />
    {:else}
      {@render waiting(libraryProblem, 'Vos documents n’ont pas bougé.', loadDocuments)}
    {/if}
  {:else if ancestry && central && everything && flowing}
    <main>
      {#key people}
        <Flow
          bind:this={flow}
          {people}
          fan={everything}
          centre={central === you ? 'Vous' : usualName(central) || fullName(central)}
          {floors}
          colouring={colour}
          {painted}
          selected={aimed ?? selected}
          {covered}
          below={below + (coloured ? legend + 10 : 0)}
          onselect={select}
          nobody={everything.rings.length === 1 ? nobody : undefined}
        />
      {/key}
    </main>
  {:else if ancestry && central}
    <main>
      <!-- Other people: nothing of the fan before may stay, neither place nor drawing. -->
      {#key people}
        <Fan
          bind:this={fan}
          bind:zoom
          bind:marked={hinted}
          {people}
          centre={index}
          caption={central === you ? 'Vous' : central.years}
          {generations}
          {proofs}
          {painted}
          {selected}
          {covered}
          {below}
          legend={provable || coloured || remarked ? legend : everything?.rings.length === 1 && alone ? alone + ONE_LINE : 0}
          fresh={news?.people ?? []}
          facts={bubbles}
          {single}
          bind:sighted
          pointed={remarked ? pointed : []}
          onfact={(id) => funFacts?.tell(id)}
          onselect={select}
        />
      {/key}
    </main>
  {:else}
    <main class="message">
      {#if problem}
        <h2>{problem}</h2>
        <p>Vos données n’ont pas bougé.</p>
        <button class="pill" onclick={load}>Réessayer</button>
      {:else if ancestry?.choices.length}
        <h2>Qui mettre au centre ?</h2>
        <p>L’arbre ne dit pas de qui partir.</p>
        <ul>
          {#each ancestry.choices as person (person.id)}
            <li>
              <button onclick={() => putAtCentre(person.id)}>
                {fullName(person)} <small>{person.years}</small>
              </button>
            </li>
          {/each}
        </ul>
      {:else if ancestry}
        <h2>L’arbre est vide</h2>
        <p>Exportez le vôtre depuis Gramps (.gramps) ou un autre logiciel (.ged), puis importez-le :</p>
        <code>uv run --project backend geneacine importer mon_arbre.gramps</code>
        <p>Une seule personne suffit : les recherches peuvent remonter depuis elle.</p>
        <button class="pill" onclick={load}>C’est fait</button>
      {/if}
    </main>
  {/if}

  {#if problem && central && tree}
    <p class="problem" role="alert">
      {problem} <button class="pill" onclick={load}>Réessayer</button>
    </p>
  {/if}

  {#if timed && placed !== null && atlasProblem}
    <p class="problem" role="alert">
      {atlasProblem} <button class="pill" onclick={loadPlaces}>Réessayer</button>
    </p>
  {/if}

  {#if mapped && (background === 'missing' || background === 'nameless')}
    <p class="problem" role="alert">
      {background === 'missing' ? 'Le fond de carte n’a pas pu être chargé.' : 'Les noms de la carte n’ont pas pu être chargés.'}
      <button class="pill" onclick={() => world?.retry()}>Réessayer</button>
    </p>
  {/if}

  <header>
    <h1 class="pill">Arbre familial</h1>
    {#if documents}
      <div class="pill modes" role="group" aria-label="Présentation">
        <button aria-pressed={route.view === 'gallery'} onclick={() => go({ view: 'gallery' })}>Galerie</button>
        <button aria-pressed={route.view === 'index'} onclick={() => go({ view: 'index' })}>Index</button>
      </div>
    {:else if places}
      <div class="pill modes four" role="group" aria-label="Présentation">
        {#each PLACES as { is, name, icon } (is)}
          <button aria-pressed={shownPlaces === is} aria-label={name} title={name} onclick={() => turnPlaces(is)}>
            <Icon name={icon} /><span>{name}</span>
          </button>
        {/each}
      </div>
    {:else if central}
      {#if ancestry?.you && central !== you}
        <button class="pill back" onclick={() => putAtCentre(null)}>
          <Icon name="back" />
          <span><span class="to">Revenir à</span> {(you && usualName(you)) || 'vous'}</span>
        </button>
      {/if}
      <div class="pill modes tree" role="group" aria-label="Présentation">
        <button aria-pressed={!flowing} aria-label="Éventail" onclick={(event) => turnTo('fan', event)}>
          <Icon name="fan" /><span>Éventail</span>
        </button>
        <button aria-pressed={flowing} aria-label="Flux" onclick={(event) => turnTo('flow', event)}>
          <Icon name="flow" /><span>Flux</span>
        </button>
      </div>
    {/if}
    <button
      class={['pill', 'news', { some: news?.new || research?.asked || news?.waiting.some((one) => one.kind !== 'question') }]}
      aria-label={news?.new ? 'Quoi de neuf : des nouveautés' : research?.asked ? 'Quoi de neuf : une question pour vous' : 'Quoi de neuf'}
      title="Quoi de neuf"
      aria-expanded={route.news !== null && opened === null}
      onclick={() => {
        if (route.news === null) openStep({ news: NEWS, person: null, research: null })
        else if (opened !== null) close()
        else closeNews()
      }}
    >
      <Icon name="news" />
    </button>
    <button
      class="pill research"
      aria-label="Recherches"
      title="Recherches"
      aria-expanded={route.research !== null && opened === null}
      onclick={() => (route.research !== null && opened === null ? closeResearch() : openResearch())}
    >
      <Icon name="research" />
    </button>
    <button class="pill search" aria-label="Rechercher" aria-keyshortcuts="Control+K Meta+K" onclick={() => (searching = true)}>
      <Icon name="search" /> <span>Rechercher</span> <kbd>{COMMAND} K</kbd>
    </button>
    <Menu />
  </header>

  <div class="bar" bind:offsetHeight={below}>
    <Views
      view={documents ? 'gallery' : places ? 'map' : 'fan'}
      onchange={(view) => go({ view, person: null, ...NO_FILTER, sort: null })}
    />
    {#if documents}
      {#if library?.documents.length}
        <footer><Filters {library} {route} onchange={filter} /></footer>
      {/if}
    {:else if timed}
      {#if chronology?.events.length}
        <footer>
          <Choice
            legend="Qui suivre"
            label="Suivre : {way}"
            options={ways}
            value={route.branch}
            onchange={(id) => timeline?.stay(() => go({ branch: id }, true))}
          >
            <Icon name="filter" /> <span class="wide">Suivre</span>
          </Choice>
          {#if century !== null}
            <Choice
              legend="Aller au siècle"
              label="Aller au siècle, ici : {century === UNDATED ? 'sans date' : `${ordinal(century)} siècle`}"
              options={sections.map(({ century }) => ({ value: century, label: century === UNDATED ? 'Sans date' : `${ordinal(century)} siècle` }))}
              value={century}
              onchange={(wanted) => timeline?.goTo(wanted)}
              onchosen={(wanted) => timeline?.focusCentury(wanted)}
            >
              <span>{#if century === UNDATED}Sans date{:else}{ordinal(century)} s<span class="long">iècle</span><span class="brief">.</span>{/if}</span>
              <Icon name="chevron" />
            </Choice>
          {/if}
          {@render slider(yearsOf(chronology.events), countVague(chronology, followed, period))}
        </footer>
      {/if}
    {:else if places}
      {#if atlas?.places.length}
        <footer>
          {#if trips}
            <div class="legend" bind:offsetHeight={legend}>
              <TripsLegend
                bind:this={tripsLegend}
                found={migrations}
                problem={migrationsProblem ?? (ancestry ? null : problem)}
                {lines}
                {branch}
                folded={mapped ? folded : 0}
                undrawn={mapped ? lines.length - drawn.length : 0}
                years={chosenCentury(period) ? `au ${ordinal(chosenCentury(period)!)} siècle` : periodName(period)}
                open={travelled !== null}
                onretry={loadTrips}
                onbranch={(id) => go({ branch: id }, true)}
                onopen={() => (travelled === TRIPS && opened === null ? closeTrip() : openTrip(TRIPS))}
              />
            </div>
          {/if}
          {#if mapped && !trips && lost}
            <button class="pill lost" onclick={() => go({ view: 'list' })}>
              <span>{lost} <span class="places">lieu{lost > 1 ? 'x' : ''}</span> hors carte</span>
            </button>
          {/if}
          {#if centuries}
            <Centuries span={centuries} {period} bind:playing onchange={choosePeriod}>{@render slider(years, undated)}</Centuries>
          {:else}{@render slider(years, undated)}{/if}
          {#if mapped}
            <div class="pill zoom" role="group" aria-label="Zoom">
              <button aria-label="Réduire" onclick={() => world?.zoomStep(-1)}><Icon name="minus" /></button>
              <button class="value kept" aria-label="Voir tous les lieux" onclick={() => world?.showAll()}>Tout</button>
              <button aria-label="Agrandir" onclick={() => world?.zoomStep(1)}><Icon name="plus" /></button>
            </div>
            {#if room > 520}{@render fullScreen()}{/if}
          {/if}
        </footer>
      {/if}
    {:else if central && everything}
      {#if everything.rings.length === 1 && !flowing && !(proofs && hinted)}<p class="alone" style:bottom="calc(var(--edge) + {below + 10}px)" bind:offsetHeight={alone}>{@render nobody()}</p>{/if}

      <footer>
        {#if provable || coloured || (remarked && !flowing)}
          <div class={['legend', { still: flowing }]} bind:offsetHeight={legend}>
            {#if coloured}
              <Legend
                {entries}
                {...LEGENDS[colour]}
                unknown={flowing && ribbons.unknown.length > 0}
                problem={originsProblem}
                onretry={loadColours}
              />
            {/if}
            {#if provable}
              <p role="status">
                {#if known}
                  <span>
                    <strong>{linked} ancêtre{linked > 1 ? 's' : ''} sur {known}</strong>
                    relié{linked > 1 ? 's' : ''} par des liens connus, probables ou prouvés
                  </span>
                  <span><i></i> premier lien qui casse</span>
                {/if}
                <span><i class="missing"></i> parent à chercher</span>
                {#if hinted}
                  <span><i class="lead"></i> une piste existe</span>
                {/if}
              </p>
              {#if doubts.length}
                <Doubts
                  {people}
                  {doubts}
                  centre={central === you ? null : usualName(central) || 'cette personne'}
                  {research}
                  onshow={showDoubt}
                  onsearch={loadSearches}
                  onresearch={toSearches}
                />
              {/if}
            {/if}
            {#if remarked && !flowing}
              <FunFacts
                bind:this={funFacts}
                found={facts}
                problem={factsProblem}
                facts={tied}
                {sighted}
                {single}
                bind:pointed
                {research}
                onsearch={loadSearches}
                onresearch={toSearches}
                onshow={showFact}
                onmark={markFact}
                onretry={loadFacts}
                onperson={open}
                ondocument={openAt}
              />
            {/if}
          </div>
        {/if}
        {#if everything.rings.length > 1}
          <Generations
            bind:value={() => generations, (value) => (generations = value)}
            known={flowing ? floorsOf(everything) : everything.rings.length}
            more={everything.cut || (flowing && everything.rings.length > MOST_FLOORS)}
          />
          <Choice
            legend="Couleurs"
            label="Couleurs : {COLOURINGS[colour].toLowerCase()}"
            options={flowing ? COLOURS : COLOURS.filter(({ value }) => value !== 'proof')}
            value={colour}
            onchange={(value) => keepColouring((colouring = value))}
          >
            <Icon name="colours" /> <span class="wide">Couleurs</span>
          </Choice>
        {/if}
        {#if !flowing}
          <button class="pill proofs" aria-pressed={proofs} aria-label="Preuves" onclick={() => (proofs = !proofs)}>
            <span class="icon"><Icon name="proofs" /></span> <span class="word">Preuves</span>
          </button>
          <button class="pill facts" aria-pressed={remarked} aria-label="Fun facts" title="Fun facts" onclick={() => (remarked = !remarked)}>
            <Icon name="facts" /> <span class="wide">Fun facts</span>
          </button>
          <div class="pill zoom" role="group" aria-label="Zoom">
            <button aria-label="Réduire" onclick={() => fan?.zoomStep(1 / 1.4)}><Icon name="minus" /></button>
            <button class="value" aria-label="Voir tout l’éventail" title="Tout voir" onclick={() => fan?.showAll()}>
              {Math.round(zoom * 100)} %
            </button>
            <button aria-label="Agrandir" onclick={() => fan?.zoomStep(1.4)}><Icon name="plus" /></button>
          </div>
        {/if}
        {@render fullScreen()}
      </footer>
    {/if}
  </div>
</div>

{#if route.news !== null}
  <NewsPanel
    sheet={route.news}
    undo={route.undo}
    current={news}
    problem={newsProblem}
    asked={research?.asked ?? null}
    unasked={research ? null : researchProblem}
    away={opened !== null}
    bind:this={sheet}
    onopen={open}
    ondocument={openDocument}
    onsheet={(news) => openStep({ news })}
    onundo={(undo, instead) => openStep({ undo }, instead)}
    onback={stepBack}
    onseen={async () => {
      closeNews()
      await loadWhatIsNew()
      if (news?.new) load()
    }}
    onclose={closeNews}
    onreply={replied}
    onresearch={openResearch}
    onreload={async () => {
      await Promise.all([loadWhatIsNew(), loadSearches()])
    }}
    bind:hidden
  />
{:else if route.research !== null}
  <ResearchPanel
    bind:this={searches}
    sheet={route.research}
    tree={{ people: ancestry && people, centre: central ?? null, yours: central === you, problem, onreload: reload }}
    {research}
    problem={researchProblem}
    away={opened !== null}
    onopen={open}
    ondocument={openDocument}
    ongaps={() => openStep({ research: GAPS })}
    onback={leaveGaps}
    onclose={closeResearch}
    onreload={loadSearches}
    onreply={() => {
      replied()
      loadWhatIsNew()
    }}
    bind:hidden
  />
{/if}

{#if placed !== null && atlas}
  <PlacePanel
    bind:this={placePanel}
    id={placed}
    {atlas}
    {spots}
    route={{ ...route, ...period }}
    documents={placeDocuments}
    undated={library ? countUndated(library.documents, ofPlace) : 0}
    unlisted={libraryProblem !== null}
    behind={opened !== null}
    drawable={mapProblem === null}
    onretry={loadDocuments}
    onopen={openPlace}
    onperson={open}
    ondocument={openDocument}
    onchange={(to) => go(to)}
    onmap={showOnMap}
    onclose={closePlace}
    bind:hidden
  />
{/if}

{#if travelled !== null && migrations}
  <TripsPanel
    bind:this={tripsPanel}
    trip={travelled}
    found={migrations}
    {lines}
    {branch}
    {period}
    behind={opened !== null}
    drawable={mapped}
    ontrip={openTrip}
    onperson={open}
    onbranch={(id) => go({ branch: id }, true)}
    onallyears={() => choosePeriod({ since: null, until: null })}
    onmap={showTripOnMap}
    onclose={closeTrip}
    bind:hidden
  />
{/if}

{#if opened !== null}
  <PersonPanel
    id={opened}
    doubt={(flowing || proofs) && selected ? breakOf(people, aimed ?? selected) : null}
    share={flowing && selected?.child ? panelShare(people, everything!, selected) : null}
    onlink={flowing && !aimed ? showWeak : null}
    bind:this={panel}
    centre={tree ? (central?.id ?? null) : null}
    focused={byKeyboard}
    onopen={open}
    oncentre={putAtCentre}
    onfollow={timed && route.branch === opened ? null : followLine}
    ondocument={openDocument}
    ondocuments={() => library && loadDocuments()}
    onchanged={treeChanged}
    onclose={close}
    {research}
    onsearch={loadSearches}
    onresearch={openResearch}
    onclimb={openClimb}
    bind:hidden
  />
{/if}

{#if route.document !== null}
  <Viewer
    id={route.document}
    beside={route.beside}
    {spot}
    list={around}
    unlisted={libraryProblem !== null}
    onlist={loadDocuments}
    onshow={(to) => go(to, true)}
    oncompare={() => (comparing = true)}
    onperson={open}
    onchanged={() => {
      forgetPortraits()
      if (panel) panel.correct(null)
      else treeChanged()
    }}
    onclose={() => go({ document: null, beside: null })}
  />
{/if}

{#if copy.late}
  <p class="problem copy" role="alert">
    <span>
      C’est enregistré. Mais arbre.ged, la copie de l’arbre, n’est plus à jour : elle serait trop grosse, ou le disque
      est plein.
    </span>
    <button class="pill" onclick={() => (copy.late = false)}>Compris</button>
  </p>
{/if}

{#if draft.then}<Discard />{/if}

{#if searching || comparing}
  <Search
    documents={comparing}
    except={comparing ? route.document : null}
    onopen={open}
    onplace={findPlace}
    ondocument={comparing ? (id) => go({ beside: id }, true) : openDocument}
    onclose={() => (searching = comparing = false)}
  />
{/if}

<style>
  .page {
    display: contents;
  }

  /* As on a phone, wherever the panel leaves as little room. */
  .tight {
    --edge: 12px;
  }

  header {
    position: fixed;
    top: var(--edge);
    right: calc(var(--edge) + var(--covered));
    left: var(--edge);
    display: flex;
    gap: 10px;
    pointer-events: none;
  }

  header > :global(*) {
    pointer-events: auto;
  }

  /* On a phone lying down, it reaches the bar below. */
  header:has(:global(.menu)) {
    z-index: 1;
  }

  header > :global(.box > .pill) {
    padding: 0 15px;
  }

  h1 {
    margin: 0;
    font: italic 400 25px/1 var(--serif);
    letter-spacing: -0.03em;
  }

  .research {
    padding: 0 15px;
  }

  .news {
    position: relative;
    margin-left: auto;
    padding: 0 15px;
  }

  .news.some::after {
    position: absolute;
    top: 11px;
    right: 11px;
    width: 8px;
    height: 8px;
    border: 1.5px solid var(--surface);
    border-radius: 50%;
    background: var(--alert);
    content: '';
  }

  kbd {
    color: var(--ink-soft);
    font: 400 12px/1 var(--sans);
  }

  /* The views, and the controls beside them, or above them when one line is too short. */
  .bar {
    position: fixed;
    right: calc(var(--edge) + var(--covered));
    bottom: var(--edge);
    left: var(--edge);
    display: flex;
    flex-wrap: wrap-reverse;
    justify-content: space-between;
    gap: 8px 10px;
    pointer-events: none;
  }

  .bar > :global(*) {
    pointer-events: auto;
  }

  footer {
    position: relative;
    display: flex;
    max-width: 100%;
    margin-left: auto;
    justify-content: flex-end;
    gap: 10px;
  }

  .zoom {
    padding: 0 5px;
    gap: 0;
  }

  .zoom button {
    display: grid;
    height: 40px;
    min-width: 40px;
    padding: 0;
    place-items: center;
    border: 0;
    border-radius: 999px;
    background: none;
  }

  .zoom .value {
    min-width: 58px;
    font-variant-numeric: tabular-nums;
  }

  .modes {
    position: absolute;
    left: 50%;
    padding: 0 5px;
    gap: 2px;
    transform: translateX(-50%);
  }

  .modes button {
    height: 40px;
    padding: 0 16px;
    border: 0;
    border-radius: 999px;
    background: none;
  }

  .modes button[aria-pressed='true'] {
    background: var(--surface-active);
  }

  .back {
    min-width: 0;
  }

  .crowded .back {
    max-width: 200px;
  }

  .back > span {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .lost {
    min-width: 0;
    color: var(--ink-soft);
  }

  .lost > span {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .full {
    flex: none;
    width: 48px;
    padding: 0;
    justify-content: center;
  }

  .icon {
    display: contents;
  }

  .legend {
    position: absolute;
    right: 0;
    bottom: calc(100% + 10px);
    display: flex;
    padding: 9px 18px;
    flex-wrap: wrap;
    align-items: center;
    gap: 2px 18px;
    border-radius: 27px;
    background: var(--surface);
    box-shadow: var(--shadow);
    color: var(--ink-soft);
    font-size: 13px;
    white-space: nowrap;
  }

  /* On one line, wider than the controls under it. */
  .still {
    width: max-content;
    max-width: calc(100vw - var(--covered) - 2 * var(--edge));
  }

  .legend p {
    display: contents;
  }

  .legend strong {
    color: var(--ink);
    font-weight: 500;
  }

  .legend i {
    display: inline-block;
    width: 20px;
    margin: 0 4px 4px 0;
    border-top: 2.5px solid var(--alert);
  }

  .legend .missing {
    border-top: 1.5px dotted var(--ink-soft);
  }

  /* As paint.ts draws it. */
  .legend .lead {
    width: 10px;
    height: 10px;
    margin: 0 5px 0 0;
    border: 0;
    background: var(--ink);
    clip-path: polygon(50% 0, 100% 50%, 50% 100%, 0 50%);
  }

  .problem {
    position: fixed;
    top: calc(var(--edge) + 62px);
    left: calc(50% - var(--covered) / 2);
    display: flex;
    width: max-content;
    max-width: calc(100vw - var(--covered) - 2 * var(--edge));
    margin: 0;
    padding: 8px 8px 8px 20px;
    align-items: center;
    gap: 14px;
    border-radius: 32px;
    background: var(--ink);
    color: var(--surface);
    transform: translateX(-50%);
  }

  .problem .pill {
    color: var(--ink);
  }

  /* Over the panel too, which takes the whole of a phone. */
  .copy {
    top: auto;
    bottom: var(--edge);
    left: 50%;
    z-index: 5;
    width: min(560px, 100vw - 2 * var(--edge));
    max-width: none;
  }

  .copy .pill {
    flex: none;
  }

  .alone {
    position: fixed;
    right: calc(24px + var(--covered));
    left: 24px;
    margin: 0;
    color: var(--ink-soft);
    text-align: center;
    pointer-events: none;
  }

  .climb {
    display: flex;
    /* In the middle, even of a ribbon that is narrower. */
    position: relative;
    left: 50%;
    width: max-content;
    margin: 10px 0;
    transform: translateX(-50%);
    color: var(--ink);
    pointer-events: auto;
  }

  /* Nobody types a command on a phone. */
  .compact .import {
    display: none;
  }

  .message {
    display: grid;
    min-height: 100vh;
    min-height: 100dvh;
    padding: 96px 24px 24px;
    align-content: center;
    justify-items: center;
    gap: 14px;
    text-align: center;
  }

  .message h2 {
    margin: 0;
    font: 400 34px/1.15 var(--serif);
    letter-spacing: -0.02em;
  }

  /* Only when it is long: most of the time, there is nothing to read. */
  .slow {
    animation: appear 200ms 500ms backwards;
  }

  @keyframes appear {
    from {
      opacity: 0;
    }
  }

  .message p {
    margin: 0;
    color: var(--ink-soft);
  }

  code {
    padding: 8px 14px;
    border-radius: 12px;
    background: var(--surface);
    font-size: 13px;
    overflow-wrap: anywhere;
  }

  ul {
    width: min(420px, 100%);
    max-height: 50vh;
    margin: 0;
    padding: 6px;
    overflow-y: auto;
    border-radius: 22px;
    background: var(--surface);
    box-shadow: var(--shadow);
    list-style: none;
  }

  li button {
    display: flex;
    width: 100%;
    padding: 9px 14px;
    justify-content: space-between;
    gap: 16px;
    border: 0;
    border-radius: 16px;
    background: none;
    text-align: left;
  }

  li button:hover {
    background: var(--surface-active);
  }

  small {
    color: var(--ink-soft);
  }

  .tight h1 {
    font-size: 21px;
  }

  .tight .search,
  .tight .news,
  .tight .research {
    padding: 0 13px;
  }

  .narrow header {
    gap: 6px;
  }

  .tighter h1 {
    display: none;
  }

  /* No room beside the two modes: « Quoi de neuf » leads there too. */
  .tightest .modes:not(.tree) ~ .research {
    display: none;
  }

  .tighter .modes {
    padding: 0 3px;
  }

  .tighter .modes button {
    padding: 0 9px;
  }

  .iconic .four button {
    padding: 0 13px;
  }

  /* Four of them, beside the four others. */
  .tighter header:has(.four) {
    gap: 4px;
  }

  .tighter .four button {
    padding: 0 9px;
  }

  .tighter .four ~ :global(.pill),
  .tighter .four ~ :global(.box > .pill) {
    padding: 0 12px;
  }

  /* No room for the title beside the way back. */
  .crowded h1:has(+ .back),
  .narrow h1:has(+ .modes) {
    display: none;
  }

  .narrow .modes {
    position: static;
    transform: none;
  }

  :is(.tree, .four) :global(svg),
  .iconic .four span {
    display: none;
  }

  .iconic .four :global(svg) {
    display: block;
  }

  .narrow .tree button {
    padding: 0 12px;
  }

  /* Beside the way back, or on the narrowest phones: only the other view, or their icons. */
  .narrow .back + .tree button[aria-pressed='true'],
  .narrow .back + .tree span,
  .tightest .tree span {
    display: none;
  }

  .narrow .back + .tree :global(svg),
  .tightest .tree :global(svg) {
    display: block;
  }

  .crowded .modes ~ .search :is(span, kbd),
  .tight .search span,
  .tight kbd {
    display: none;
  }

  /* Above the line of the views. */
  .tight footer {
    flex: 1 1 100%;
    justify-content: space-between;
    gap: 6px;
  }

  .brief,
  .short .facts .wide,
  .tight .long,
  .tight .icon,
  .tight .wide,
  .tight .places,
  .tight .zoom .value:not(.kept) {
    display: none;
  }

  .tight .brief {
    display: inline;
  }

  .tight .zoom .kept {
    min-width: 44px;
  }

  /* Said to those who listen, the arrow says it to the others. */
  .tight .to {
    position: absolute;
    clip-path: inset(50%);
  }

  .tight .full {
    width: 44px;
  }

  .tight .legend {
    left: 0;
    padding: 9px 14px;
    border-radius: 20px;
    font-size: 12px;
    white-space: normal;
  }

  /* All the controls hold on the narrowest phones. */
  .compact footer {
    gap: 4px;
  }

  .compact footer :global(.pill:not(.zoom, .full)) {
    padding: 0 9px;
    gap: 5px;
  }

  /* No room for the word beside the four others. */
  .compact .proofs .word {
    display: none;
  }

  .compact .proofs .icon {
    display: contents;
  }

  .compact .zoom {
    padding: 0 3px;
  }

  .compact .zoom button {
    min-width: 36px;
  }

  .compact .zoom .kept {
    min-width: 34px;
  }

  /* Two fingers do it, except seeing everything again. */
  .tightest .zoom:not(:has(.kept)),
  .tightest .zoom button:not(.kept) {
    display: none;
  }
</style>

<script lang="ts">
  import { onMount, tick, untrack } from 'svelte'
  import { readTints } from '../fan/paint'
  import { shownTheme } from '../theme.svelte'
  import { countTrips, ofBranch, strokesOf, type Line } from './migrations'
  import { CLOSEST, gather, isLocated, LONGEST_NAME, many, nameGroups, namesWithRoom, neighbours, project, sayGroup, sizeOf, type Spot } from './places'
  import type { Background, Drawing, Drawn } from './world'

  interface Props {
    /** Those of the chosen years. */
    spots: Spot[]
    /** The place that is marked: the one of the open panel. */
    selected: string | null
    /** The width that the panel hides, on the right. */
    covered: number
    /** The height of the controls at the bottom. */
    below: number
    background: Background
    /** The trips of these years. Null when they are not shown, or not there yet. */
    lines: Line[] | null
    /** The branch in colour, 0 to 3, and the line that is marked. */
    branch: number | null
    trip: string | null
    /** How many trips are between two places that are only one badge from here. */
    folded: number
    /** How many lines stop at each place. */
    cuts: Map<string, number>
    onopen: (id: string) => void
    ontrip: (key: string) => void
    /** The map cannot be shown, and why. */
    onfail: (reason: string) => void
  }
  let { spots, selected, covered, below, background = $bindable(), lines, branch, trip, folded = $bindable(), cuts, onopen, ontrip, onfail }: Props = $props()

  /** What a badge keeps around itself, in pixels, for its name and the controls. */
  const MARGIN = 90
  /** Close enough to know where a village is, with its region around. */
  const NEAR = 8

  let box: HTMLElement
  let layer: HTMLElement
  let map: Drawing | undefined
  let drawn: Drawn | undefined
  /** The place that waits for the map to have the focus. */
  let awaited: string | null | undefined
  /** By half steps: the badges do not change at each image of a zoom. */
  let step = $state(0)
  /** Where each badge is on the screen: moves with the map. */
  let badges = $state.raw<{ group: (typeof groups)[number]; x: number; y: number }[]>([])

  const located = $derived(spots.filter(isLocated))
  const groups = $derived.by(() => {
    const found = gather(located, step)
    const names = nameGroups(found, step)
    const placed = found.map((group, i) => {
      const [x, y] = project(group.main.place.latitude!, group.main.place.longitude!, step)
      return { x, y, size: sizeOf(group), name: names[i] }
    })
    const room = namesWithRoom(placed)
    return found
      .map((group, i) => ({
        ...group,
        id: group.main.place.id,
        name: names[i],
        size: placed[i].size,
        room: room[i],
        said: sayGroup(group, names[i]),
        cuts: group.spots.reduce((sum, { place }) => sum + (cuts.get(place.id) ?? 0), 0),
        kind: group.people ? '' : group.spots.some((one) => one.leads.length) ? 'lead' : 'empty',
      }))
      // Always the same order: a badge that moves on the page would lose the keyboard.
      .sort((a, b) => (a.id < b.id ? -1 : 1))
  })

  onMount(() => {
    let left = false
    for (const type of ['mousedown', 'touchstart', 'touchend', 'dblclick']) box.addEventListener(type, hush, { capture: true })
    start().catch((error) => {
      console.warn(error)
      if (!left) onfail('La carte n’a pas pu être chargée.')
    })
    async function start() {
      const probe = document.createElement('canvas').getContext('webgl2')
      if (!probe) {
        onfail('Ce navigateur ne sait pas dessiner la carte : il lui faut WebGL 2, qui est absent ou désactivé.')
        return
      }
      probe.getExtension('WEBGL_lose_context')?.loseContext()
      const { draw } = await import('./world')
      if (left) return
      const open = located.find(({ place }) => place.id === selected)
      drawn = draw(box, initialView(open), (now) => (background = now), (key) => ontrip(key))
      map = drawn.map
      drawTrips()
      // With the drawing, so that the wheel and the fingers move the map from a badge too.
      map.getCanvasContainer().append(layer)
      map.on('move', follow)
      map.on('resize', follow)
      follow()
      await tick()
      if (awaited !== undefined) focus(awaited)
    }
    return () => {
      left = true
      background = 'coming'
      map?.remove()
      map = undefined
      drawn = undefined
    }
  })

  const line = $derived(lines?.find(({ key }) => key === trip) ?? null)
  const strokes = $derived(strokesOf(lines ?? [], branch, trip))
  const own = $derived(ofBranch(lines ?? [], branch))
  const holders = $derived(new Map(own.length ? groups.flatMap(({ id, spots }) => spots.map(({ place }) => [place.id, id])) : []))
  const isFolded = ({ from, to }: Line) => holders.get(from.id) === holders.get(to.id)
  $effect(() => {
    folded = countTrips(own.filter(isFolded))
  })

  function drawTrips() {
    const colours = readTints(box, strokes.map(({ tint }) => tint))
    drawn?.trace(strokes.map(({ tint, ...stroke }, i) => ({ ...stroke, colour: `rgb(${colours[i].map(Math.round).join(',')})` })))
  }
  $effect(() => {
    void [strokes, shownTheme()]
    untrack(drawTrips)
  })
  $effect(() => {
    void shownTheme()
    untrack(() => drawn?.recolour())
  })

  interface Located {
    place: Pick<Spot['place'], 'latitude' | 'longitude'>
  }
  const at = ({ place }: Located): [number, number] => [place.longitude!, place.latitude!]

  function follow() {
    if (!map) return
    // The closest zoom is reached a hair short.
    step = Math.floor(map.getZoom() * 2 + 0.001) / 2
    locate()
  }

  /** Only the badges that are on the screen: there may be thousands. */
  function locate() {
    if (!map) return
    const { clientWidth: width, clientHeight: height } = box
    const active = layer.contains(document.activeElement) ? (document.activeElement as HTMLElement).dataset.place : undefined
    badges = groups.flatMap((group) => {
      const { x, y } = map!.project(at(group.main))
      const shown = x > -MARGIN && y > -MARGIN && x < width - covered + MARGIN && y < height + MARGIN
      return shown ? [{ group, x, y }] : []
    })
    if (active !== undefined) keepFocus(active)
  }
  $effect(() => {
    void [groups, covered]
    untrack(locate)
  })

  /** The badge that had the keyboard is gone: to the one that holds its place now. */
  async function keepFocus(id: string) {
    await tick()
    if (document.activeElement === document.body) focus(id)
  }

  function paddingOf() {
    const small = box.clientWidth - covered < 640
    // Lying down, a phone has no room for more.
    return { top: small ? 80 : 110, bottom: Math.min(below + 72, box.clientHeight / 2), left: small ? 45 : 90, right: covered + (small ? 45 : 90) }
  }

  function boundsOf(shown: Located[]): [number, number, number, number] {
    const [longitudes, latitudes] = [0, 1].map((axis) => shown.map((one) => at(one)[axis]))
    return [Math.min(...longitudes), Math.min(...latitudes), Math.max(...longitudes), Math.max(...latitudes)]
  }

  function initialView(open: Spot | undefined) {
    if (open) {
      const [lng, lat] = at(open)
      return {
        bounds: [lng, lat, lng, lat] as [number, number, number, number],
        fitBoundsOptions: { padding: { top: 0, bottom: 0, left: 0, right: covered }, maxZoom: NEAR },
      }
    }
    if (located.length) return { bounds: boundsOf(located), fitBoundsOptions: { padding: paddingOf(), maxZoom: NEAR } }
    return { bounds: [-25, 34, 45, 62] as [number, number, number, number] }
  }

  /** Every place of the chosen years. */
  export function showAll() {
    // A single place, or a few very close: what is around says where they are.
    if (located.length) map?.fitBounds(boundsOf(located), { padding: paddingOf(), maxZoom: NEAR })
    else map?.fitBounds([-25, 34, 45, 62])
  }

  /** This place, close enough to see it alone. */
  export function show(id: string) {
    const spot = located.find(({ place }) => place.id === id)
    if (map && spot) map.easeTo({ center: at(spot), zoom: Math.max(NEAR, map.getZoom()), offset: [-covered / 2, 0] })
  }

  export function retry() {
    drawn?.retry()
    focus()
  }

  export function zoomStep(by: 1 | -1) {
    if (by > 0) map?.zoomIn()
    else map?.zoomOut()
  }

  /** On the badge of this place, or on the one that holds it. */
  export function focus(id = selected) {
    if (!map) {
      awaited = id
      return
    }
    awaited = undefined
    const holder = badges.find(({ group }) => group.spots.some(({ place }) => place.id === id))
    const badge = holder && layer.querySelector<HTMLElement>(`[data-place="${CSS.escape(holder.group.id)}"]`)
    ;(badge ?? map?.getCanvas())?.focus()
  }

  /** When a badge was last pressed. */
  let pressed = -Infinity
  /** The second press of a double one would stop the map on its way to the first. */
  const hush = (event: Event) => {
    if (performance.now() - pressed < 500) event.stopPropagation()
  }

  function press({ id, spots: held }: (typeof groups)[number]) {
    pressed = performance.now()
    // What no zoom takes apart opens at once: the panel names the others.
    if (held.length === 1 || neighbours(held, id).length === held.length - 1) onopen(id)
    else map?.fitBounds(boundsOf(held), { padding: paddingOf(), maxZoom: CLOSEST })
  }

  // The open place comes out from under the panel, wherever it was opened from.
  $effect(() => {
    const [id, hidden] = [selected, covered]
    untrack(() => {
      const spot = located.find(({ place }) => place.id === id)
      if (!map || !spot || isSeen(spot)) return
      map.easeTo({ center: at(spot), offset: [-hidden / 2, 0] })
    })
  })

  // So do both ends of the open trip, then the trips when they come, and those of a branch.
  $effect(() => {
    void [line?.key, covered]
    return follows(() => line && [line])
  })
  const there = $derived(lines !== null)
  $effect(() => {
    void [there, branch]
    return follows(() => (line || selected !== null ? null : own))
  })

  /** Once the controls have the height that they will keep. */
  function follows(which: () => Line[] | null) {
    const timer = setTimeout(() => {
      const wanted = which() ?? []
      const ends = wanted.flatMap(({ from, to }) => [from, to]).map((place) => ({ place }))
      const close = (branch === null && !line) || !wanted.every(isFolded)
      if (!map || !ends.length || (close && ends.every(isSeen))) return
      map.fitBounds(boundsOf(ends), { padding: paddingOf(), maxZoom: Math.max(NEAR, map.getZoom()) })
    }, 50)
    return () => clearTimeout(timer)
  }

  function isSeen(spot: Located) {
    const { x, y } = map!.project(at(spot))
    return x > 30 && y > 80 && x < box.clientWidth - covered - 30 && y < box.clientHeight - below - 32
  }
</script>

<div class="world" style:--longest="{LONGEST_NAME}px" aria-busy={background === 'coming'}>
  <div class="drawing" bind:this={box}></div>
  <div class="layer" role="group" aria-label="Lieux sur la carte" bind:this={layer}>
    {#each badges as { group, x, y } (group.id)}
      <button
        data-place={group.id}
        class={['badge', group.kind, { active: selected !== null && group.spots.some(({ place }) => place.id === selected), quiet: !group.room }]}
        aria-label={group.said + (group.cuts ? `, ${many(group.cuts, 'trace perdue', 'traces perdues')} ici` : '')}
        style:transform="translate(calc({x}px - 50%), calc({y}px - 50%))"
        style:--size="{group.size}px"
        onclick={({ detail }) => detail < 2 && press(group)}
      >
        <span class={['round', { vague: group.spots.length === 1 && group.main.place.approximate }]}>{group.people || ''}</span>
        <span class="name">{group.name}</span>
        {#if group.cuts}<span class="cut">?</span>{/if}
      </button>
    {/each}
  </div>
  <p class="credit">{background === 'coming' ? 'Le fond de carte arrive…' : background === 'missing' ? '' : 'Natural Earth'}</p>
</div>

<style>
  .world {
    position: fixed;
    inset: 0;
    overflow: clip;
    background: var(--sea);
  }

  .drawing {
    width: 100%;
    height: 100%;
    /* The few rules of MapLibre's own style that matter without its controls. */
    overflow: hidden;
    position: relative;
    -webkit-tap-highlight-color: transparent;
    -webkit-touch-callout: none;
  }

  .drawing :global(canvas) {
    position: absolute;
    top: 0;
    left: 0;
  }

  .drawing :global(canvas:focus-visible) {
    outline-offset: -4px;
  }

  .drawing :global(.maplibregl-canvas-container) {
    cursor: grab;
    user-select: none;
    touch-action: none;
  }

  .drawing :global(.maplibregl-canvas-container:active) {
    cursor: grabbing;
  }

  .layer {
    position: absolute;
    top: 0;
    left: 0;
  }

  .badge {
    position: absolute;
    display: grid;
    /* A finger needs more than a dot. */
    width: max(var(--size), 40px);
    height: max(var(--size), 40px);
    padding: 0;
    place-items: center;
    border: 0;
    border-radius: 50%;
    background: none;
    outline: none;
  }

  .round {
    display: grid;
    width: var(--size);
    height: var(--size);
    place-items: center;
    border-radius: 999px;
    background: var(--pin);
    box-shadow: 0 0 0 2px color-mix(in srgb, var(--surface), transparent 25%), 0 2px 8px color-mix(in srgb, var(--shade), transparent 75%);
    color: var(--surface);
    font-size: 12px;
    font-variant-numeric: tabular-nums;
    transition: background 120ms;
  }

  .vague {
    outline: 1.5px dashed var(--pin);
    outline-offset: 4px;
  }

  .lead .round {
    border: 1.5px dashed var(--pin);
    background: var(--surface);
  }

  .empty .round {
    background: color-mix(in srgb, var(--pin), var(--paper) 35%);
  }

  .name {
    position: absolute;
    top: calc(50% + var(--size) / 2 + 3px);
    left: 50%;
    max-width: var(--longest);
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--ink);
    font-size: 12px;
    line-height: 16px;
    text-shadow: 0 0 3px var(--paper), 0 0 3px var(--paper), 0 0 5px var(--paper), 0 0 5px var(--paper);
    white-space: nowrap;
    pointer-events: none;
    transform: translateX(-50%);
  }

  .vague + .name {
    margin-top: 5px;
  }

  /* A line stops there: what was before is not known. */
  .cut {
    position: absolute;
    top: calc(50% - var(--size) / 2 - 8px);
    left: calc(50% + var(--size) / 2 - 8px);
    display: grid;
    width: 18px;
    height: 18px;
    place-items: center;
    border: 1.5px dashed var(--alert);
    border-radius: 50%;
    background: var(--surface);
    color: var(--alert);
    font-size: 11px;
    font-weight: 600;
    line-height: 1;
  }

  .quiet .name {
    display: none;
  }

  .badge:hover,
  .badge:focus-visible,
  .active {
    z-index: 1;
  }

  .badge:hover .name,
  .badge:focus-visible .name,
  .active .name {
    display: block;
  }

  .badge:hover .round,
  .badge:focus-visible .round,
  .active .round {
    background: var(--pin-active);
    color: var(--surface);
  }

  .badge:focus-visible .round {
    outline: 2px solid var(--ink);
    outline-offset: 3px;
  }

  .credit {
    position: absolute;
    bottom: 4px;
    left: 50%;
    margin: 0;
    color: var(--ink-soft);
    font-size: 11px;
    pointer-events: none;
    transform: translateX(-50%);
  }

  /* Above the controls, which take the whole width there. */
  :global(.tight) .credit {
    bottom: 124px;
    left: var(--edge);
    transform: none;
  }

  @media (prefers-reduced-motion: reduce) {
    .round {
      transition: none;
    }
  }
</style>

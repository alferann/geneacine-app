<script lang="ts">
  import { untrack, type Snippet } from 'svelte'
  import type { Attachment } from 'svelte/attachments'
  import { fullName, PROOFS, type Person } from '../ancestry'
  import { cssOf, type Colouring, type Tint } from '../colours'
  import { chooseLabel, DATES, HEIGHT, HEIGHT_WITH_DATES } from '../fan/label'
  import { firstBreak, type Fan, type Place } from '../fan/layout'
  import { Letters, readTheme } from '../fan/paint'
  import { breakOf, describe, nameOf, relationOf } from '../fan/words'
  import type { Painted } from '../origins/origins'
  import { outline, placeAt, placesOf, ribbonOf, visibleOnPath, type Ribbon } from './layout'
  import { branchTint, floorName, sayShare, SOLIDITY, weakest, yearsOf } from './words'

  interface Props {
    people: Person[]
    fan: Fan
    /** How the person at the centre is called on the first floor. */
    centre: string
    floors: number
    colouring: Colouring
    /** The colours by place or by origin. Null: by grandparent, or by proof. */
    painted: Painted | null
    /** The ribbon of the open panel, or the doubtful one that it leads to. */
    selected: Place | null
    /** The width that the panel hides, on the right. */
    covered: number
    /** The height of the controls and of the legend at the bottom. */
    below: number
    /** `keyboard` when the panel should take the focus. */
    onselect: (place: Place | null, keyboard: boolean) => void
    /** What is said under a ribbon that has no other. */
    nobody?: Snippet
  }
  let { people, fan, centre, floors, colouring, painted, selected, covered, below, onselect, nobody }: Props = $props()

  /** A floor that is lower has no room for its two lines, nor for a finger: the page scrolls. */
  const LOWEST = 44
  const HIGHEST = 170
  const TIGHT = 800
  /** Seen from that far, the two sides of a cell of the fan are parallel. */
  const FAR = 1e5
  const LARGEST = 24

  let screen = $state({ width: 0, height: 0 })
  const tight = $derived(screen.width - covered <= TIGHT)
  const gutter = $derived(tight ? 70 : 176)
  const side = $derived(tight ? 12 : 32)
  const top = $derived(tight ? 70 : 92)
  const bottom = $derived(below + (tight ? 22 : 36))
  const river = $derived({
    width: Math.max(1, screen.width - covered - gutter - 2 * side),
    floor: Math.min(HIGHEST, Math.max(LOWEST, (screen.height - top - bottom) / floors)),
    floors,
  })
  const height = $derived(river.floor * floors)
  /** A small family stays in the middle. */
  const above = $derived(top + Math.max(0, (screen.height - top - bottom - height) / 2))

  const places = $derived(placesOf(fan, floors))
  const ribbons = $derived(new Map([...places.known, ...places.unknown].map((place) => [place, ribbonOf(place, river)])))
  const levels = $derived(
    fan.rings.slice(0, floors).map((ring, i) => ({
      name: floorName(i + 1, centre),
      short: i ? `${i + 1}e` : centre,
      years: yearsOf(ring.map(({ person }) => people[person!])),
    })),
  )

  function tintOf(place: Place): Tint {
    if (!place.child) return { token: '--surface' }
    if (colouring === 'proof') return SOLIDITY[weakest(place)!]
    return painted ? painted.tints[painted.of[place.person!]] : branchTint(place.branch)
  }

  let letters = $state.raw<Letters | null>(null)
  const middle = ({ left, width, bottom, top, bend }: Ribbon) => ({ x: left + width / 2, y: (bottom - bend + top) / 2 })
  const names = $derived.by(() => {
    if (!letters) return []
    const measured = letters
    return places.known.flatMap((place) => {
      const ribbon = ribbons.get(place)!
      const person = people[place.person!]
      const { long, given, years } = measured.of(person)
      const cell = { inner: FAR, outer: FAR + ribbon.bottom - ribbon.bend - ribbon.top, angle: ribbon.width / FAR }
      // Across, whenever it fits, as under a face.
      const label = chooseLabel(cell, long, place.generation <= 3 ? given : null, years, LARGEST, true)
      if (!label) return []
      const { x, y } = middle(ribbon)
      const { text, size, radial, dates } = label
      const first = y - (size * (dates ? HEIGHT_WITH_DATES : HEIGHT)) / 2 + 0.84 * size
      return [{ place, text, size, x, y, first, turned: radial, years: dates ? person.years : '' }]
    })
  })
  /** Where a grey ribbon is wide enough to say it. */
  const unsaid = $derived(
    places.unknown.flatMap((place) => {
      const ribbon = ribbons.get(place)!
      const text = place.role === 'father' ? 'père inconnu' : 'mère inconnue'
      return ribbon.width > 90 && ribbon.bottom - ribbon.top > 30 ? [{ place, text, ...middle(ribbon) }] : []
    }),
  )
  const breaks = $derived(colouring === 'proof' ? places.known.filter((place) => !place.linked && place.child!.linked) : [])

  let hovered = $state.raw<Place | null>(null)
  let pointer = $state({ x: 0, y: 0 })
  /** Where the arrows are. */
  let reached = $state.raw<Place | null>(null)
  let focused = $state(false)
  /** The last gesture was not one of the pointer. */
  let keys = $state(true)

  const shown = $derived(selected && ribbons.has(selected) ? selected : null)
  const current = $derived(hovered ?? (focused && keys ? reached : null))

  /** The way down to the centre, the other ribbons of the same person, and the first link that breaks. */
  const lit = $derived.by(() => {
    const from = current ?? shown
    if (!from || !ribbons.has(from)) return null
    const way: Place[] = []
    for (let one: Place | null = from; one; one = one.child) way.push(one)
    const same = from.person === null ? [] : fan.places.get(from.person)!.filter((place) => place !== from && ribbons.has(place))
    return { way, ends: [from, ...same], broken: firstBreak(from.person === null ? from.child! : from) }
  })

  // The panel that closes leaves the arrows where it was.
  $effect(() => {
    if (shown) reached = shown
  })
  $effect(() => {
    if (reached && !ribbons.has(reached)) reached = visibleOnPath(reached, ribbons)
  })

  function find(event: MouseEvent): Place | null {
    const box = svg.getBoundingClientRect()
    return placeAt(fan.root, event.clientX - box.left, event.clientY - box.top, river)
  }

  const WAYS = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight']

  function key(event: KeyboardEvent) {
    if (event.ctrlKey || event.metaKey || event.altKey) return
    if (WAYS.includes(event.key)) walk(event.key)
    else if (event.key === 'Enter' || event.key === ' ') onselect(reached ?? fan.root, true)
    else if (event.key === 'Escape') {
      reached = null
      onselect(null, true)
    } else return
    keys = true
    hovered = null
    event.preventDefault()
  }

  /** As in the fan, and through those that nobody knows: they are ribbons too. */
  function walk(arrow: string) {
    const from = reached ?? shown
    let to: Place | null | undefined = fan.root
    if (from) {
      if (arrow === 'ArrowUp') to = from.parents.find(({ person }) => person !== null) ?? from.parents[0]
      else if (arrow === 'ArrowDown') to = from.child
      else {
        const ring = [...ribbons.keys()].filter(({ generation }) => generation === from.generation)
        ring.sort((a, b) => ribbons.get(a)!.left - ribbons.get(b)!.left)
        to = ring[ring.indexOf(from) + (arrow === 'ArrowRight' ? 1 : -1)]
      }
    }
    reached = to && ribbons.has(to) ? to : from
    if (reached) reveal(reached)
  }

  function reveal(place: Place) {
    const ribbon = ribbons.get(place)!
    const from = above + Math.max(ribbon.top, ribbon.bottom - river.floor)
    const to = above + ribbon.bottom
    if (from - box.scrollTop < top) box.scrollTop = from - top
    else if (to - box.scrollTop > screen.height - bottom) box.scrollTop = to - screen.height + bottom
  }

  /** The person at the centre stays in sight, until the user goes up. */
  let low = true
  $effect(() => {
    void [above, height, bottom]
    if (low) box.scrollTop = box.scrollHeight
  })

  // Not under the panel, nor out of sight on a low screen.
  $effect(() => {
    if (shown && screen.width) untrack(() => ribbons.has(shown) && reveal(shown))
  })

  let box: HTMLElement
  let svg: SVGSVGElement
  let scrolled = $state(0)

  const setUp: Attachment<HTMLElement> = (element) => {
    box = element
    const theme = readTheme(element)
    let gone = false
    const everything = people.map((one) => `${one.given} ${one.surname} ${one.years}`).join('')
    const fonts = [`16px ${theme.serif}`, `16px ${theme.sans}`]
    // Names measured with another font would come out of their ribbons.
    Promise.allSettled(fonts.map((font) => document.fonts.load(font, everything))).then(() => {
      if (!gone) letters = new Letters(theme)
    })
    const resized = new ResizeObserver(() => {
      screen = { width: element.clientWidth, height: element.clientHeight }
    })
    resized.observe(element)
    return () => {
      gone = true
      resized.disconnect()
    }
  }

  export function focus() {
    keys = true
    box.focus()
  }

  /** What the colour says, and why the chain breaks. */
  function meaning(place: Place): string[] {
    const said = []
    const weak = weakest(place)
    if (place.person !== null && painted) said.push(painted.said[place.person])
    if (place.person !== null && colouring === 'proof' && weak) said.push(`Lien le plus faible jusqu’au centre : ${PROOFS[weak]}`)
    const reason = breakOf(people, place)
    return reason ? [...said, reason] : said
  }

  const tip = $derived.by(() => {
    if (!current) return null
    if (current === hovered) return pointer
    const ribbon = ribbons.get(current)
    if (!ribbon) return null
    return { x: side + gutter + ribbon.left + ribbon.width / 2, y: above + Math.max(ribbon.top, ribbon.bottom - river.floor) - scrolled }
  })
  let tipWidth = $state(0)
  const tipLeft = $derived.by(() => {
    const half = tipWidth / 2 + 8
    return Math.max(half, Math.min(tip?.x ?? 0, screen.width - covered - half))
  })
</script>

<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
  {@attach setUp}
  class={['flow', { tight, pointing: hovered }]}
  tabindex="0"
  role="application"
  aria-label="Flux des ancêtres"
  aria-describedby="flow-keys"
  onkeydown={key}
  onpointerdown={() => (keys = false)}
  onpointermove={(event) => {
    if (event.pointerType !== 'mouse') return
    pointer = { x: event.clientX, y: event.clientY }
    hovered = find(event)
  }}
  onpointerleave={() => (hovered = null)}
  onclick={(event) => onselect(find(event), false)}
  onfocus={() => (focused = true)}
  onblur={() => (focused = false)}
  onscroll={() => {
    scrolled = box.scrollTop
    low = scrolled + box.clientHeight > box.scrollHeight - 2
    hovered = null
  }}
>
  <div class="whole" style:height="{above + height + bottom}px">
    <ol style:top="{above}px" style:left="{side}px" style:width="{gutter + river.width}px">
      {#each levels as { name, short, years }, i (i)}
        <li style:top="{(floors - 1 - i) * river.floor}px" style:height="{river.floor}px">
          <span style:width="{gutter - 8}px">
            {#if tight}<span aria-hidden="true">{short}</span><span class="unseen">{name}</span>{:else}{name}{/if}
            {#if years}<small>{years}</small>{/if}
          </span>
        </li>
      {/each}
    </ol>
    <svg
      bind:this={svg}
      width={river.width}
      {height}
      style:top="{above}px"
      style:left="{side + gutter}px"
      aria-hidden="true"
    >
      <defs>
        <pattern id="unknown" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="6" height="6" class="ground" />
          <rect width="1.5" height="6" class="hatch" />
        </pattern>
      </defs>
      {#each places.unknown as place (place)}<path class="unknown" d={outline(ribbons.get(place)!)} />{/each}
      {#each places.known as place (place)}
        <path class="known" d={outline(ribbons.get(place)!)} style:fill={cssOf(tintOf(place))} />
      {/each}
      {#each breaks as place (place)}
        {const at = $derived(ribbons.get(place)!)}
        <path class="break" d="M{at.from} {at.bottom}h{at.width}" />
      {/each}
      {#if lit}
        {#each lit.way as place (place)}<path class="way" d={outline(ribbons.get(place)!)} />{/each}
        {#each lit.ends as place (place)}<path class="end" d={outline(ribbons.get(place)!)} />{/each}
        {#if lit.broken}
          {const at = $derived(ribbons.get(lit.broken)!)}
          <path class="break first" d="M{at.from - 3} {at.bottom}h{at.width + 6}" />
        {/if}
      {/if}
      {#each unsaid as { place, text, x, y } (place)}<text class="unsaid" {x} y={y + 4}>{text}</text>{/each}
      {#each names as { place, text, size, x, y, first, turned, years } (place)}
        <g transform={turned ? `rotate(-90 ${x} ${y})` : undefined}>
          <text {x} y={first} font-size={size}>{text}</text>
          {#if years}<text class="years" {x} y={first + 0.84 * size} font-size={size * DATES}>{years}</text>{/if}
        </g>
      {/each}
    </svg>
    {#if nobody}
      <p class="nobody" style:top="{above + height + 8}px" style:left="{side + gutter}px" style:width="{river.width}px">{@render nobody()}</p>
    {/if}
  </div>
</div>
<p id="flow-keys" class="unseen">
  Flèche haut pour les parents, bas pour l’enfant, gauche et droite dans la même génération, Entrée pour ouvrir la
  fiche.
</p>
<p class="unseen" aria-live="polite">
  {reached ? [describe(people, reached, true), `${sayShare(fan, reached)}.`, ...meaning(reached).map((one) => one.replace(/\.?$/, '.'))].join(' ') : ''}
</p>

<div class="fade" aria-hidden="true"></div>

{#if current && tip}
  <div
    class={['tip', tip.y < 150 && 'under']}
    aria-hidden="true"
    bind:offsetWidth={tipWidth}
    style:left="{tipLeft}px"
    style:top="{tip.y}px"
  >
    {nameOf(people, current)}
    {#if current.child && current.person !== null}<small>{relationOf(people, current)}</small>{/if}
    <small>{sayShare(fan, current)}</small>
    {#each meaning(current) as one (one)}<small>{one}</small>{/each}
  </div>
{/if}

<style>
  .nobody {
    position: absolute;
    margin: 0;
    color: var(--ink-soft);
    text-align: center;
  }

  .flow {
    position: fixed;
    inset: 0;
    overflow: hidden auto;
    outline-offset: -3px;
    scrollbar-width: none;
    user-select: none;
    -webkit-user-select: none;
  }

  .pointing {
    cursor: pointer;
  }

  .whole {
    position: relative;
    min-height: 100%;
  }

  ol,
  svg {
    position: absolute;
    margin: 0;
  }

  svg {
    overflow: visible;
  }

  ol {
    padding: 0;
    list-style: none;
  }

  li {
    position: absolute;
    display: flex;
    width: 100%;
    align-items: center;
    border-top: 1px solid var(--line);
    font: 400 15px/1.25 var(--serif);
  }

  li > span {
    overflow-wrap: anywhere;
  }

  small {
    display: block;
    color: var(--ink-soft);
    font: 400 12.5px/1.3 var(--sans);
  }

  .tight li {
    font-size: 13px;
    line-height: 1.1;
  }

  .tight li small {
    font-size: 11px;
    line-height: 1.15;
  }

  .ground {
    fill: var(--origin-mixed);
  }

  .hatch {
    fill: color-mix(in srgb, var(--origin-mixed), var(--ink) 14%);
  }

  .unknown {
    fill: url('#unknown');
  }

  .way {
    fill: color-mix(in srgb, var(--ink), transparent 91%);
  }

  .end {
    fill: color-mix(in srgb, var(--ink), transparent 94%);
    stroke: var(--ink);
    stroke-width: 1.4;
  }

  .break {
    fill: none;
    stroke: var(--alert);
    stroke-width: 2.5;
  }

  .first {
    stroke-width: 4;
  }

  text {
    fill: var(--chart-ink);
    font-family: var(--serif);
    text-anchor: middle;
  }

  .years {
    font-family: var(--sans);
    opacity: var(--flow-years-opacity);
  }

  .unsaid {
    font-family: var(--sans);
    font-size: 12px;
    paint-order: stroke;
    stroke: var(--origin-mixed);
    stroke-width: 5px;
  }

  .tip {
    position: fixed;
    width: max-content;
    max-width: min(340px, 90vw);
    padding: 6px 14px;
    border-radius: 18px;
    background: color-mix(in srgb, var(--ink), transparent 8%);
    color: var(--surface);
    font-size: 14px;
    text-align: center;
    transform: translate(-50%, calc(-100% - 14px));
    pointer-events: none;
  }

  .tip.under {
    transform: translate(-50%, 22px);
  }

  .tip small {
    color: var(--on-ink-soft);
    font-size: 12px;
    line-height: 1.4;
  }
</style>

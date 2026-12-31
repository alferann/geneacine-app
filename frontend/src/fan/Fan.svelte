<script lang="ts">
  import { flushSync, untrack } from 'svelte'
  import type { Attachment } from 'svelte/attachments'
  import { prefersReducedMotion } from 'svelte/motion'
  import type { Person, Role } from '../ancestry'
  import type { Painted } from '../origins/origins'
  import { portraitOf } from '../portrait/portraits.svelte'
  import { shownTheme } from '../theme.svelte'
  import Bubbles from './Bubbles.svelte'
  import { Faces } from './faces'
  import type { Tied } from './facts'
  import {
    boundsOf,
    centreOf,
    innerRadius,
    layFan,
    narrowest,
    outerRadius,
    placeAt,
    samePath,
    SPAN,
    TALL_SPAN,
    type Place,
  } from './layout'
  import { isDotted, Letters, MARK, paint, readTheme, readTints } from './paint'
  import { between, fitView, keepInSight, zoomAt, type View } from './view'
  import { breakOf, describe, nameOf } from './words'

  interface Props {
    people: Person[]
    /** The index of the person at the centre. */
    centre: number
    caption: string
    generations: number
    proofs: boolean
    /** The colours by origin. Null: by grandparent. */
    painted: Painted | null
    selected: Place | null
    /** The width that the panel hides, on the right. */
    covered: number
    /** Those who shine: something new is known of them. */
    fresh: string[]
    /** The height of the controls at the bottom. */
    below: number
    /** The height of the legend over them. */
    legend: number
    /** 1 when the letters have their full size, for the controls around. */
    zoom: number
    /** Whether a lead has its mark somewhere, for the legend. */
    marked?: boolean
    /** The remarkable facts, to put around: none as long as they are not asked for. */
    facts: Tied[]
    /** One is said elsewhere: there is no room for them here. */
    single: boolean
    /** Those whose cell is in sight. */
    sighted?: string[]
    /** Whom the fact that is said elsewhere is about. */
    pointed: number[]
    onfact: (id: string) => void
    /** `keyboard` when the card should take the focus. */
    onselect: (place: Place | null, keyboard: boolean) => void
  }
  let { people, centre, caption, generations, proofs, painted, selected, covered, below, legend, fresh, zoom = $bindable(), marked = $bindable(false), facts, single, sighted = $bindable([]), pointed, onfact, onselect }: Props = $props()

  const MARGINS = { top: 92, bottom: 96, side: 32 }
  const TALL_MARGINS = { top: 76, bottom: 84, side: 12 }
  /** Where little room is left, the controls take two lines. */
  const TIGHT = 800
  const LINE = 52
  /** What a legend of one line hides at the bottom of the fan is little. */
  const LEGEND = 40
  const QUICK = 180
  const SLOW = 320
  /** The height that the narrowest cell can reach, in pixels. */
  const OPEN = 16
  /** The width of a link that is shown, in pixels. */
  const READABLE = 60
  /** How far from a mark a finger may fall, in pixels. */
  const FINGER = 12

  let screen = $state({ width: 0, height: 0 })
  let view = $state.raw<View>({ zoom: 1, x: 0, y: 0 })
  let hovered = $state.raw<Place | null>(null)
  /** Whom the bubble under the pointer is about. */
  let bubbled = $state.raw<number[]>([])
  /** Where the arrows are; the pointer has its own. */
  let reached = $state.raw<Place | null>(null)
  let focused = $state(false)
  let pointer = $state({ x: 0, y: 0 })
  let dragging = $state(false)
  let shownProofs = $state(0)

  const tall = $derived(screen.height > 1.2 * screen.width)
  const fan = $derived(layFan(people, centre, generations, tall ? TALL_SPAN : SPAN))
  const bounds = $derived(boundsOf(fan, proofs))
  /** The unknown parents that can be reached: they lead somewhere. */
  const leads = $derived(proofs ? fan.unknown.filter((place) => place.lead) : [])
  function around(room: number, stacked: boolean) {
    const usual = tall ? TALL_MARGINS : MARGINS
    return room <= TIGHT || stacked ? { ...usual, bottom: usual.bottom + LINE } : usual
  }
  const stacked = $derived(below > LINE)
  /** Without a panel: the whole fan keeps its size when one opens. */
  let usually = $state(false)
  let hides = $state(0)
  $effect.pre(() => {
    // Not when a panel closes: the controls are only measured again a moment later.
    const now = stacked
    if (untrack(() => covered) === 0) usually = now
  })
  /** What the legend hides without a panel, once it is measured again. */
  $effect(() => {
    const over = Math.max(0, legend - LEGEND)
    if (covered) return
    const timer = setTimeout(() => (hides = over), 60)
    return () => clearTimeout(timer)
  })
  const whole = $derived.by(() => {
    const margins = around(screen.width, usually)
    // On a low screen, a part under the legend rather than a fan that nobody can read.
    const half = Math.max(0, screen.height - margins.top - margins.bottom) / 2
    return fitView(bounds, screen, { ...margins, bottom: margins.bottom + Math.min(hides, half) })
  })
  const closest = $derived(Math.max(4, OPEN / narrowest(fan)))
  const furthest = $derived(whole.zoom * 0.7)

  /** Its place in this very fan: the one given may come from another drawing of it. */
  const shown = $derived(selected && (samePath(fan, selected) ?? fan.places.get(selected.person!)?.[0] ?? null))

  const current = $derived(hovered ?? (focused ? reached : null))
  const tip = $derived.by(() => {
    if (!current || dragging) return null
    if (current === hovered) return pointer
    const { x, y } = centreOf(current)
    return { x: view.x + x * view.zoom, y: view.y + y * view.zoom }
  })

  let tipWidth = $state(0)
  /** The whole bubble stays on the screen, whoever it is about. */
  const tipLeft = $derived.by(() => {
    const half = tipWidth / 2 + 8
    return Math.max(half, Math.min(tip?.x ?? 0, screen.width - half))
  })

  let canvas: HTMLCanvasElement
  let context: CanvasRenderingContext2D
  let letters = $state.raw<Letters | null>(null)
  const ready = $derived(letters !== null)
  /** Until the user moves, the whole fan follows the size of the window. */
  let untouched = true

  // Moving on its own: one trip at a time, which a gesture interrupts.
  let trip = 0
  function go(to: View, duration: number) {
    stop()
    const from = view
    heading = to
    if (prefersReducedMotion.current || !duration) {
      view = to
      return
    }
    const began = performance.now()
    const step = (now: number) => {
      const done = Math.min(1, Math.max(0, (now - began) / duration))
      view = between(from, to, 1 - (1 - done) ** 3)
      trip = done < 1 ? requestAnimationFrame(step) : 0
    }
    trip = requestAnimationFrame(step)
  }
  /** Where the trip goes: turning the wheel again starts from there. */
  let heading: View = { zoom: 1, x: 0, y: 0 }

  function stop() {
    cancelAnimationFrame(trip)
    trip = 0
  }

  function move(to: View) {
    stop()
    untouched = false
    heading = view = keepInSight(to, bounds, screen)
  }

  function zoomBy(factor: number, x: number, y: number, duration: number) {
    const from = duration && performance.now() - turned < duration ? heading : view
    turned = performance.now()
    const zoom = Math.min(closest, Math.max(furthest, from.zoom * factor))
    const to = keepInSight(zoomAt(from, zoom, x, y), bounds, screen)
    if (duration) {
      untouched = false
      go(to, duration)
    } else move(to)
  }
  let turned = 0

  export function zoomStep(factor: number) {
    zoomBy(factor, screen.width / 2, screen.height / 2, QUICK)
  }

  export function showAll() {
    untouched = true
    go(whole, SLOW)
  }

  // Another fan, or another size of window.
  let last: typeof fan | null = null
  let lastProofs = false
  let lastHides = 0
  $effect(() => {
    if (!screen.width) return
    const to = whole
    const another = fan !== last
    const first = last === null
    last = fan
    // The parents to look for and the legend need some room: the fan makes it without a
    // jump.
    const wider = (proofs !== lastProofs || hides !== lastHides) && !another
    lastProofs = proofs
    lastHides = hides
    if (another) {
      hovered = null
      reached = untrack(() => shown ?? (reached && samePath(fan, reached)))
    }
    if (another || untouched) {
      untouched = true
      untrack(() => go(to, wider ? SLOW : 0))
    }
    if (another && !first && !prefersReducedMotion.current) {
      canvas.animate(
        [{ opacity: 0, transform: 'scale(.97)' }, { opacity: 1, transform: 'none' }],
        { duration: SLOW, easing: 'cubic-bezier(.2, .7, .2, 1)' },
      )
    }
  })

  $effect(() => {
    if (!proofs && reached?.person === null) reached = reached.child
  })

  $effect(() => {
    marked = leads.length > 0
  })

  $effect(() => {
    zoom = view.zoom
  })

  $effect(() => {
    const to = proofs ? 1 : 0
    if (prefersReducedMotion.current) {
      shownProofs = to
      return
    }
    let frame = requestAnimationFrame(function step() {
      const left = to - shownProofs
      shownProofs = Math.abs(left) < 0.02 ? to : shownProofs + left * 0.25
      if (shownProofs !== to) frame = requestAnimationFrame(step)
    })
    return () => cancelAnimationFrame(frame)
  })

  // Several changes of one image are drawn once. The drawing already asked for is never
  // cancelled: a trip changes the view at each image, and would put it off to its end.
  let drawing = 0
  let draw = () => {}
  function drawSoon() {
    drawing ||= requestAnimationFrame(() => {
      drawing = 0
      draw()
    })
  }

  const faces = new Faces(drawSoon)
  // Cutting a new face takes the time of an image or two: not while the fan moves.
  let still = false
  $effect(() => {
    void view
    still = false
    const timer = setTimeout(() => {
      still = true
      drawSoon()
    }, 150)
    return () => clearTimeout(timer)
  })
  const portraits = $derived(
    new Map(
      people.flatMap((person, i) => {
        const address = portraitOf(person)
        return address ? [[i, address] as const] : []
      }),
    ),
  )
  const shining = $derived.by(() => {
    const keys = new Set(fresh)
    return new Set(people.flatMap((person, i) => (keys.has(person.id) ? [i] : [])))
  })
  const colours = $derived(letters && painted && { colours: readTints(document.documentElement, painted.tints), of: painted.of })
  /** They breathe three times, then only shine: a fan at rest costs nothing. */
  const BREATH = 2400
  let glow = $state(1)
  $effect(() => {
    if (!shining.size || !ready || prefersReducedMotion.current) {
      glow = 1
      return
    }
    const began = performance.now()
    let last = 0
    let frame = requestAnimationFrame(function step(now) {
      const done = (now - began) / BREATH
      if (done >= 3) {
        glow = 1
        return
      }
      // Each change draws the whole fan: few are enough for a slow breath, and none
      // while the user moves it.
      if (still && now - last > 65) {
        glow = 0.5 - 0.45 * Math.cos((done + 0.5) * Math.PI * 2)
        last = now
      }
      frame = requestAnimationFrame(step)
    })
    return () => cancelAnimationFrame(frame)
  })
  $effect(() => {
    if (!letters || !screen.width) return
    const drawn = letters
    const lit = new Set([...(facts.length ? bubbled : []), ...pointed])
    for (const place of [current, selected]) if (place?.person != null) lit.add(place.person)
    const lead = current?.lead ? current : null
    const density = sharpness()
    const width = Math.round(screen.width * density)
    const height = Math.round(screen.height * density)
    const scene = { fan, people, painted: colours, portraits, faces, caption, view, screen, density, proofs: shownProofs, lit, lead, shining, glow }
    draw = () => {
      if (canvas.width !== width) canvas.width = width
      if (canvas.height !== height) canvas.height = height
      paint(context, drawn, scene)
      faces.load(still)
    }
    drawSoon()
  })

  /** opening.js made the page light: the fan goes on paper so, without waiting for an image. */
  function print() {
    flushSync()
    draw()
  }

  // Another theme: the same fan, at the same place.
  $effect(() => {
    void shownTheme()
    untrack(() => letters && (letters = letters.in(readTheme(canvas))))
  })

  /** Pixels of the device for one of the page. */
  function sharpness() {
    return Math.min(3, devicePixelRatio)
  }

  const setUp: Attachment<HTMLCanvasElement> = (element) => {
    canvas = element
    context = element.getContext('2d')!
    const theme = readTheme(element)
    let gone = false
    const measure = () => {
      // The theme may have changed since.
      if (!gone) letters = new Letters(readTheme(element))
    }
    // Names measured with another font would come out of their cells.
    const everything = people.map((one) => `${one.given} ${one.surname} ${one.years}`).join('')
    const fonts = [`16px ${theme.serif}`, `italic 16px ${theme.serif}`, `16px ${theme.sans}`]
    Promise.allSettled(fonts.map((font) => document.fonts.load(font, everything))).then(measure)

    const resized = new ResizeObserver(() => {
      screen = { width: element.clientWidth, height: element.clientHeight }
    })
    resized.observe(element)
    // Svelte listens to the wheel without the right to stop the page.
    element.addEventListener('wheel', wheel, { passive: false })
    return () => {
      gone = true
      resized.disconnect()
      element.removeEventListener('wheel', wheel)
      stop()
      cancelAnimationFrame(drawing)
      // A face that is still on its way changes nothing any more.
      draw = () => {}
    }
  }

  function wheel(event: WheelEvent) {
    event.preventDefault()
    const lines = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 30 : 1
    const turn = Math.max(-150, Math.min(150, event.deltaY * lines))
    // A pinch on a touchpad comes as a wheel with Ctrl, in small steps.
    const factor = Math.exp(-turn * (event.ctrlKey ? 0.01 : 0.0022))
    zoomBy(factor, event.offsetX, event.offsetY, Math.abs(turn) >= 50 ? QUICK : 0)
  }

  // One finger or the mouse moves, two fingers zoom.
  const fingers = new Map<number, { x: number; y: number }>()
  let travelled = 0

  function hands() {
    const all = [...fingers.values()]
    const x = all.reduce((sum, one) => sum + one.x, 0) / all.length
    const y = all.reduce((sum, one) => sum + one.y, 0) / all.length
    return { x, y, apart: all.length > 1 ? Math.hypot(all[0].x - all[1].x, all[0].y - all[1].y) : 0 }
  }

  function down(event: PointerEvent) {
    if (event.button) return
    canvas.setPointerCapture(event.pointerId)
    fingers.set(event.pointerId, { x: event.offsetX, y: event.offsetY })
    if (fingers.size === 1) travelled = 0
    else travelled = Infinity
    reached = null
  }

  function moved(event: PointerEvent) {
    const at = { x: event.offsetX, y: event.offsetY }
    if (!fingers.has(event.pointerId)) {
      if (event.pointerType === 'mouse') {
        pointer = at
        hovered = find(at.x, at.y)
      }
      return
    }
    const before = hands()
    fingers.set(event.pointerId, at)
    const after = hands()
    travelled += Math.hypot(after.x - before.x, after.y - before.y)
    // A hand is never quite still when it clicks.
    if (travelled < 5) return
    dragging = true
    let to = { ...view, x: view.x + after.x - before.x, y: view.y + after.y - before.y }
    if (before.apart && after.apart) {
      const zoom = (view.zoom * after.apart) / before.apart
      to = zoomAt(to, Math.min(closest, Math.max(furthest, zoom)), after.x, after.y)
    }
    move(to)
  }

  function up(event: PointerEvent) {
    if (!fingers.delete(event.pointerId) || fingers.size) return
    dragging = false
    if (event.type === 'pointerup' && travelled < 5) {
      const place = find(event.offsetX, event.offsetY, event.pointerType === 'mouse' ? MARK : FINGER)
      onselect(opens(place) ? place : null, false)
    }
  }

  /** `reach` is how far around a mark counts: it may be wider than its place. */
  function find(x: number, y: number, reach = MARK): Place | null {
    const at = { x: (x - view.x) / view.zoom, y: (y - view.y) / view.zoom }
    const place = placeAt(fan, at.x, at.y)
    if (place?.lead && proofs) return place
    let nearest = reach / view.zoom
    let marked: Place | null = null
    for (const lead of leads) {
      const middle = centreOf(lead)
      const far = Math.hypot(middle.x - at.x, middle.y - at.y)
      if (far > nearest || !isDotted(lead, view.zoom, sharpness())) continue
      nearest = far
      marked = lead
    }
    return marked ?? (place?.person === null && !proofs ? null : place)
  }

  /** Whether a click there leads to somebody. */
  function opens(place: Place | null): boolean {
    return place !== null && (place.person !== null || place.lead)
  }

  const STEP = 80
  const WAYS: Record<string, [number, number]> = {
    ArrowLeft: [1, 0],
    ArrowRight: [-1, 0],
    ArrowUp: [0, 1],
    ArrowDown: [0, -1],
  }

  function key(event: KeyboardEvent) {
    if (event.ctrlKey || event.metaKey || event.altKey) return
    if (event.key in WAYS) {
      const [x, y] = WAYS[event.key]
      if (event.shiftKey) move({ ...view, x: view.x + x * STEP, y: view.y + y * STEP })
      else walk(event.key)
    } else if (event.key === '+' || event.key === '=') zoomStep(1.4)
    else if (event.key === '-') zoomStep(1 / 1.4)
    else if (event.key === '0') showAll()
    else if (event.key === 'Enter' || event.key === ' ') onselect(reached ?? fan.root, true)
    else if (event.key === 'Escape') {
      reached = null
      onselect(null, true)
    } else return
    // Somebody else may come under the pointer, which has not moved.
    hovered = null
    event.preventDefault()
  }

  /**
   * Up to the parents, down to the child, left and right in the same generation. With the
   * proofs, a parent of whom there is a lead is one of them; up prefers a known one.
   */
  function walk(arrow: string) {
    const from = reached ?? shown
    hovered = null
    let to: Place | null | undefined = fan.root
    if (from) {
      if (arrow === 'ArrowUp') {
        to = from.parents.find((parent) => parent.person !== null) ?? from.parents.find((parent) => leads.includes(parent))
      } else if (arrow === 'ArrowDown') to = from.child
      else {
        const marked = leads.filter((place) => place.generation === from.generation)
        const ring = [...(fan.rings[from.generation - 1] ?? []), ...marked].sort((a, b) => a.start - b.start)
        to = ring[ring.indexOf(from) + (arrow === 'ArrowRight' ? 1 : -1)]
      }
    }
    reached = to ?? from
    if (reached) reveal(reached)
  }

  /** What is left to show somebody: nothing goes behind the legend. */
  function beside() {
    const margins = around(screen.width - covered, stacked)
    return { ...margins, bottom: margins.bottom + legend }
  }

  /** `under` is what else hides the bottom. */
  function reveal(place: Place, under = 0) {
    const from = trip ? heading : view
    const { x, y } = centreOf(place)
    const at = { x: from.x + x * from.zoom, y: from.y + y * from.zoom }
    const margins = beside()
    const right = screen.width - margins.side - covered
    const bottom = screen.height - Math.max(margins.bottom, under)
    const dx = Math.max(margins.side - at.x, Math.min(0, right - at.x))
    const dy = Math.max(margins.top - at.y, Math.min(0, bottom - at.y))
    if (!dx && !dy) return
    untouched = false
    // A little further than the edge, but never past the middle.
    const further = (by: number, room: number) =>
      by + Math.sign(by) * Math.min(Math.abs(by), Math.max(0, room)) * 0.5
    const to = {
      ...from,
      x: from.x + further(dx, right - margins.side),
      y: from.y + further(dy, bottom - margins.top),
    }
    go(keepInSight(to, bounds, screen), QUICK)
  }

  /** Somebody of the fan, in sight. On which side of it they then are. */
  export function show(person: number, under = 0): 'left' | 'right' | null {
    const place = fan.places.get(person)?.[0]
    if (!place) return null
    reveal(place, under)
    const to = trip ? heading : view
    return to.x + centreOf(place).x * to.zoom < (screen.width - covered) / 2 ? 'left' : 'right'
  }

  /** The link that is shown, while the panel of its child is open. */
  let aimed: Place | null = null

  /** The link between somebody and a parent, close enough to be seen. Where the child is. */
  export function showLink(child: number, role: Role): Place | null {
    const from = fan.places.get(child)?.find((place) => place.linked)
    if (!from) return null
    aimed = reached = from.parents.find((parent) => parent.role === role && parent.person !== null) ?? from
    hovered = null
    aim(aimed)
    return from
  }

  function aim(place: Place) {
    const margins = beside()
    const width = screen.width - covered - 2 * margins.side
    const height = screen.height - margins.top - margins.bottom
    const edge = innerRadius(place.generation)
    // Both sides of the link must be there, however thin they are.
    const most = Math.min(closest, Math.min(width, height) / 3 / (outerRadius(place.generation) - edge))
    const zoom = Math.max(whole.zoom, Math.min(most, READABLE / ((place.end - place.start) * edge)))
    const angle = (place.start + place.end) / 2
    const to = {
      zoom,
      x: margins.side + width / 2 - zoom * edge * Math.sin(angle),
      y: margins.top + height / 2 + zoom * edge * Math.cos(angle),
    }
    untouched = false
    go(keepInSight(to, bounds, screen), SLOW)
  }

  // Not under the panel that opens on them.
  $effect(() => {
    void covered
    if (aimed?.child !== shown) aimed = null
    if (shown && screen.width) untrack(() => (aimed ? aim(aimed) : reveal(shown)))
  })

  export function focus() {
    canvas.focus()
  }

  const reason = $derived(proofs && current ? breakOf(people, current) : null)
  const origin = $derived(current?.person != null ? painted?.said[current.person] : undefined)
</script>

<svelte:window onbeforeprint={print} />

<!-- A canvas may have any role: https://www.w3.org/TR/html-aria/#el-canvas -->
<!-- svelte-ignore a11y_no_interactive_element_to_noninteractive_role -->
<canvas
  {@attach setUp}
  class={{ dragging, pointing: opens(hovered) }}
  tabindex="0"
  role="application"
  aria-label="Éventail des ancêtres"
  aria-describedby="fan-keys"
  onpointerdown={down}
  onpointermove={moved}
  onpointerup={up}
  onpointercancel={up}
  onpointerleave={() => (hovered = null)}
  onkeydown={key}
  onfocus={() => (focused = true)}
  onblur={() => (focused = false)}
></canvas>
<p id="fan-keys" class="unseen">
  Flèche haut pour les parents, bas pour l’enfant, gauche et droite dans la même génération, Entrée
  pour ouvrir la fiche. Plus et moins pour le zoom, zéro pour tout voir, Majuscule et les flèches
  pour se déplacer.
</p>
<p class="unseen" aria-live="polite">{reached ? describe(people, reached, proofs, painted?.said) : ''}</p>

<div class="fade" aria-hidden="true"></div>

{#if facts.length && screen.width}
  <Bubbles
    {facts}
    {fan}
    {view}
    room={{ screen, margins: beside(), covered }}
    hidden={single}
    bind:sighted
    onpoint={(people) => (bubbled = people)}
    onopen={onfact}
    onwheel={wheel}
  />
{/if}

{#if current && tip}
  <div
    class={['tip', tip.y < 90 && 'below']}
    aria-hidden="true"
    bind:offsetWidth={tipWidth}
    style:left="{tipLeft}px"
    style:top="{tip.y}px"
  >
    {nameOf(people, current)}
    {#if origin}<small>{origin}</small>{/if}
    {#if reason}<small>{reason}</small>{/if}
  </div>
{/if}

<style>
  canvas {
    position: fixed;
    inset: 0;
    width: 100%;
    height: 100%;
    outline-offset: -3px;
    cursor: grab;
    touch-action: none;
    user-select: none;
    -webkit-user-select: none;
  }

  .pointing {
    cursor: pointer;
  }

  .dragging {
    cursor: grabbing;
  }

  .tip {
    position: fixed;
    width: max-content;
    max-width: min(320px, 90vw);
    padding: 6px 14px;
    border-radius: 18px;
    background: color-mix(in srgb, var(--ink), transparent 8%);
    color: var(--surface);
    font-size: 14px;
    text-align: center;
    transform: translate(-50%, calc(-100% - 14px));
    pointer-events: none;
  }

  .tip.below {
    transform: translate(-50%, 22px);
  }

  .tip small {
    display: block;
    color: var(--on-ink-soft);
    font-size: 12px;
    line-height: 1.4;
  }
</style>

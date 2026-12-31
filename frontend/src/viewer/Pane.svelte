<script module lang="ts">
  import type { Area } from './view'

  /** What is shown on the image of a page. */
  export interface Marks {
    page: number
    lines: { line: number; place: Area }[]
    /** Among all the lines, those without a place too. */
    chosen: number | null
  }
</script>

<script lang="ts">
  import { untrack } from 'svelte'
  import type { Attachment } from 'svelte/attachments'
  import { ApiError, checkImage, cutOut, imageAddress, loadDocument, type Size } from '../api'
  import { originalOf, sayCut, whenOf, type Detail } from '../gallery/library'
  import { turnOf, turnTo } from '../gallery/turned.svelte'
  import Icon from '../Icon.svelte'
  import type { Titled } from '../person/known'
  import { closeTo, fitted, frameIn, grab, hold, moveOf, pull, seenIn, stretch, toImage, touched, upright, WHOLE, zoomAt, type Box, type Sides, type View } from './view'

  /** One document of the viewer: its image, its title and what moves it. */
  interface Props {
    id: string
    /** What the page knows already, before the answer of the server. */
    known: Titled | undefined
    /** There are two of them side by side. */
    double: boolean
    /** The keyboard and the information are about this one. */
    active: boolean
    detail: Detail | null
    /** What went wrong, in words for the user. */
    problem: string | null
    page: number
    /** Its reading is under it or beside it: what is not the image makes room. */
    bare: boolean
    /** Two of them on a small screen: it is under the buttons of the viewer, or under the other one. */
    paired: 'above' | 'below' | null
    marks: Marks | null
    /** To the document before or after; null when there is none. */
    onstep: ((by: 1 | -1) => void) | null
    /** A line was touched on the image. */
    onmark: (line: number) => void
    /** A detail was cut out: its identifier. */
    oncut: (id: string) => void
  }
  let {
    id,
    known,
    double,
    active,
    detail = $bindable(),
    problem = $bindable(),
    page = $bindable(),
    bare,
    paired,
    marks,
    onstep,
    onmark,
    oncut,
  }: Props = $props()

  /** Around the document: the buttons above, its title below, on two lines when it is long. */
  const MARGINS = { top: 76, bottom: 160, side: 64 }
  const NARROW = { top: 68, bottom: 176, side: 10 }
  /** On a telephone, the pages have a line of their own. */
  const NARROW_PAGES = { ...NARROW, bottom: 228 }
  /** A telephone on its side, or a page zoomed twice: all that can be goes to the document. */
  const SHORT = { top: 66, bottom: 66, side: 64 }
  const BARE = { ...SHORT, side: 10 }
  const PAIRED = { above: { top: 66, bottom: 102, side: 10 }, below: { top: 10, bottom: 102, side: 10 } }
  const SHARP = 2000
  const STEP = 90

  let screen = $state<Box>({ width: 0, height: 0 })
  let shape = $state.raw<Box | null>(null)
  let view = $state.raw<View>(WHOLE)
  /** The file itself is not there, or cannot be drawn. */
  let failed = $state<'missing' | 'damaged' | null>(null)
  /** The image did not come, but another try may bring it. */
  let late = $state(false)
  let tries = $state(0)
  /** False while one goes fast from one to the next: nothing is asked for on the way. */
  let settled = $state(true)
  /** The server said that there is no such document. */
  let unknown = $state(false)
  /** It was there a moment ago: the user deleted it. */
  let gone = $state(false)
  let dragging = $state(false)
  /** The finest image that is there, and the one that comes. */
  let sharpness = $state(0)
  let closer = $state(false)
  /** What to bring on the screen, once its page is there. */
  let awaited = $state.raw<Area | null>(null)
  /** Where a detail was cut out of it, for whoever comes from there. */
  let pointed = $state.raw<Area | null>(null)
  /** What is being cut out, on the upright image, and what it will be called. */
  let frame = $state.raw<Area | null>(null)
  let called = $state('')
  let cutting = $state(false)
  let refused = $state<string | null>(null)
  let stage: HTMLElement

  const short = $derived(bare || paired !== null || (screen.height > 0 && screen.height < 520))
  const turn = $derived(turnOf(id, detail?.turn))
  const margins = $derived(bare ? BARE : paired ? PAIRED[paired] : short ? SHORT : screen.width >= 700 ? MARGINS : (detail?.pages ?? 1) > 1 ? NARROW_PAGES : NARROW)
  const free = $derived({
    width: Math.max(0, screen.width - 2 * margins.side),
    height: Math.max(0, screen.height - margins.top - margins.bottom),
  })
  const whole = $derived(shape ? fitted(shape, free, turn) : { width: 0, height: 0 })
  /** Before it is turned: the image itself never changes. */
  const size = $derived(upright(whole, view.scale, turn))
  const marked = $derived(marks?.page === page ? marks : null)
  const title = $derived(detail?.title ?? known?.title ?? '')
  const missing = $derived((detail?.missing ?? known?.missing ?? false) || failed === 'missing')
  const readable = $derived(!missing && !failed && !unknown && detail?.pages !== 0)
  /** The server could not count them for now. */
  const uncounted = $derived(readable && detail?.pages === null)
  /** Not asked for before knowing whether there is a file. */
  const ready = $derived(settled && (known !== undefined || detail !== null))

  /** Again too, once it was corrected, deleted or put back. */
  export async function load(asked = id) {
    problem = null
    try {
      const found = await loadDocument(asked)
      if (asked !== id) return
      detail = found
      unknown = gone = false
    } catch (error) {
      if (asked !== id) return
      unknown = error instanceof ApiError && error.status === 404
      problem = say(error)
      if (!unknown) return
      gone = detail !== null
      detail = null
      blank()
    }
  }
  const say = (error: unknown) => (error instanceof ApiError ? error.message : 'Cette page a un problème.')

  const FAST = 250
  let changed = -Infinity

  // Before the page is drawn: the page 2 of one document is never asked of the next.
  $effect.pre(() => {
    const asked = id
    untrack(() => {
      detail = problem = null
      unknown = gone = false
      page = 1
      frame = null
      blank()
      const now = performance.now()
      settled = now - changed > FAST
      changed = now
      if (settled) load(asked)
    })
    if (untrack(() => settled)) return
    const rest = setTimeout(() => {
      settled = true
      load(asked)
    }, FAST)
    return () => clearTimeout(rest)
  })

  function blank() {
    shape = null
    failed = null
    late = closer = false
    tries = 0
    sharpness = 0
    view = WHOLE
    awaited = pointed = null
  }

  function go(next: number) {
    page = next
    blank()
  }

  /** The image says nothing of why it did not come: the server is asked. */
  async function why(size: Size) {
    const [asked, on] = [id, page]
    if (size === 'full' || late || failed) return
    late = true
    try {
      await checkImage(imageAddress(asked, size, { page: on, turn: 0 }))
      if (asked !== id || on !== page) return
      // It comes, and still the browser does not show it.
      if (tries < 3) again()
      else failed = 'damaged'
    } catch (error) {
      if (asked !== id || on !== page) return
      const status = error instanceof ApiError ? error.status : 0
      if (status === 404) failed = 'missing'
      else if (status === 422) failed = 'damaged'
      else problem = say(error)
    }
  }

  /** The button goes away: the keys must go on moving the document. */
  function retry() {
    again()
    stage.focus()
  }

  function again() {
    problem = null
    if (late) tries++
    late = false
    if (detail?.pages == null) load(id)
  }

  function loaded(event: Event) {
    const { naturalWidth: width, naturalHeight: height } = event.currentTarget as HTMLImageElement
    if (Math.max(width, height) <= sharpness) return
    sharpness = Math.max(width, height)
    shape = { width, height }
  }

  // The largest image is only for whoever comes close enough to need it.
  // Allow a few pixels of rounding from PDF rendering at `SHARP`.
  $effect(() => {
    const drawn = Math.max(size.width, size.height) * devicePixelRatio
    if (sharpness >= SHARP - 4 && drawn > SHARP * 1.1) closer = true
  })

  function move(to: View) {
    if (!shape) return
    view = hold(to, whole)
  }

  /** From the middle of the free part, where the view starts. */
  function at(event: { clientX: number; clientY: number }) {
    const box = stage.getBoundingClientRect()
    return {
      x: event.clientX - box.left - screen.width / 2,
      y: event.clientY - box.top - margins.top - free.height / 2,
    }
  }

  export function zoomBy(factor: number, point = { x: 0, y: 0 }) {
    move(zoomAt(view, view.scale * factor, point.x, point.y))
  }

  export function showWhole() {
    view = WHOLE
  }

  export function pan(x: number, y: number) {
    move({ ...view, x: view.x + x * STEP, y: view.y + y * STEP })
  }

  export function isClose() {
    return view.scale > 1
  }

  export function turnPage(by: number) {
    const next = page + by
    if (next >= 1 && next <= (detail?.pages ?? 1)) go(next)
  }

  /** What is on the screen of the upright image. Null when it is not there. */
  export function look(): Area | null {
    if (!shape || !readable) return null
    const [across, down] = [screen.width / 2, margins.top + free.height / 2]
    return seenIn([-across, -down, across, screen.height - down], view, whole, turn)
  }

  export function show(on: number, place: Area) {
    if (detail && on > (detail.pages ?? 1)) return
    if (on !== page) go(on)
    awaited = place
  }

  /** The same, and a mark stays there. */
  export function point(on: number, place: Area) {
    show(on, place)
    pointed = awaited
  }

  $effect(() => {
    if (!awaited || !shape) return
    view = closeTo(awaited, untrack(() => view), whole, free, turn)
    awaited = null
  })

  /** `chosen`: where to start from, when something was. */
  export function startCut(chosen: Area | null) {
    const seen = look()
    if (!seen) return
    frame = frameIn(seen, chosen)
    awaited = chosen && frame
    called = ''
    refused = null
    stage.focus()
  }

  /** Whether there was one. */
  export function stopCut(): boolean {
    if (!frame) return false
    frame = null
    stage.focus()
    return true
  }

  async function keepCut() {
    if (!frame || cutting) return
    const asked = id
    cutting = true
    refused = null
    try {
      const made = await cutOut(id, page, frame, called)
      if (asked === id) stopCut()
      oncut(made)
    } catch (error) {
      refused = say(error)
    } finally {
      cutting = false
    }
  }

  const ARROWS: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
  /** What an arrow moves a frame by, in pixels. */
  const NUDGE = 10

  /** Whether the key was for the frame: the arrows move it, and stretch it with Shift. */
  export function cutKey({ key, shiftKey, target }: KeyboardEvent): boolean {
    if (!frame) return false
    if (key === 'Enter' && target === stage) keepCut()
    else if (Object.hasOwn(ARROWS, key)) {
      const [x, y] = ARROWS[key].map((by) => by * NUDGE)
      if (shiftKey) frame = stretch(frame, x, y, size, turn)
      else moveFrame([true, true, true, true], x, y)
      awaited = frame
    } else return false
    return true
  }

  function moveFrame(sides: Sides, x: number, y: number) {
    const by = moveOf(x, y, size, turn)
    if (frame) frame = pull(frame, sides, by.x, by.y)
  }

  export async function rotate() {
    if (!detail || !readable) return
    const key = id
    view = WHOLE
    try {
      await turnTo(key, (turn + 90) % 360)
      if (key === id && !late) problem = null
    } catch (error) {
      if (key === id) problem = error instanceof ApiError ? error.message : 'La rotation n’a pas pu être gardée.'
    }
  }

  export function focus() {
    stage.focus()
  }

  // One finger or the mouse moves, two fingers zoom.
  const fingers = new Map<number, { x: number; y: number }>()
  let began = { x: 0, y: 0 }
  let several = false
  /** It did not stay where it was put down: it is not a touch. */
  let strayed = false
  /** What the finger holds of the frame. */
  let held: Sides | null = null
  const STILL = 6
  /** Around a line, for a finger. */
  const REACH = 14

  function hands() {
    const [a, b = a] = fingers.values()
    return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, apart: Math.hypot(a.x - b.x, a.y - b.y) }
  }

  function down(event: PointerEvent) {
    if (event.button) return
    stage.setPointerCapture(event.pointerId)
    fingers.set(event.pointerId, at(event))
    if (fingers.size === 1) {
      began = at(event)
      several = strayed = false
      held = frame && grab(frame, toImage(began, view, whole, turn), size, REACH)
    } else {
      several = true
      held = null
    }
  }

  function moved(event: PointerEvent) {
    if (!fingers.has(event.pointerId)) return
    const before = hands()
    fingers.set(event.pointerId, at(event))
    const after = hands()
    dragging = true
    if (Math.hypot(after.x - began.x, after.y - began.y) > STILL) strayed = true
    if (held) return moveFrame(held, after.x - before.x, after.y - before.y)
    const to = { ...view, x: view.x + after.x - before.x, y: view.y + after.y - before.y }
    const factor = before.apart && after.apart ? after.apart / before.apart : 1
    move(zoomAt(to, to.scale * factor, after.x, after.y))
  }

  const SWIPE = 60

  function up(event: PointerEvent) {
    if (!fingers.delete(event.pointerId) || fingers.size) return
    dragging = false
    held = null
    if (frame) return
    const { x, y } = at(event)
    if (event.type === 'pointerup' && !several && !strayed) touch({ x, y })
    const [dx, dy] = [x - began.x, y - began.y]
    const swiped = event.type === 'pointerup' && event.pointerType === 'touch' && !several && view.scale === 1
    if (swiped && Math.abs(dx) > SWIPE && Math.abs(dx) > 2 * Math.abs(dy)) onstep?.(dx < 0 ? 1 : -1)
  }

  function touch(point: { x: number; y: number }) {
    if (!marked?.lines.length || !shape) return
    const places = marked.lines.map(({ place }) => place)
    const found = marked.lines[touched(places, toImage(point, view, whole, turn), size, REACH)]
    if (found) onmark(found.line)
  }

  function wheel(event: WheelEvent) {
    event.preventDefault()
    const lines = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 30 : 1
    const by = Math.max(-150, Math.min(150, event.deltaY * lines))
    // A pinch on a touchpad comes as a wheel with Ctrl, in small steps.
    zoomBy(Math.exp(-by * (event.ctrlKey ? 0.01 : 0.0022)), at(event))
  }

  const setUp: Attachment<HTMLElement> = (element) => {
    stage = element
    const resized = new ResizeObserver(() => {
      screen = { width: element.clientWidth, height: element.clientHeight }
      view = hold(view, whole)
    })
    resized.observe(element)
    // Svelte listens to the wheel without the right to stop the page.
    element.addEventListener('wheel', wheel, { passive: false })
    // Otherwise Chrome sees a scroll with a speed, and the next tap only stops it.
    const still = (event: TouchEvent) => event.preventDefault()
    element.addEventListener('touchmove', still, { passive: false })
    return () => {
      resized.disconnect()
      element.removeEventListener('touchmove', still)
      element.removeEventListener('wheel', wheel)
    }
  }

  const said = $derived.by(() => {
    if (detail?.cut) return [sayCut(detail.cut), whenOf(detail)].filter(Boolean).join(' · ')
    const source = detail?.sources[0]
    const from = source && [source.title, source.page].filter(Boolean).join(', ')
    const original = detail && originalOf(detail)
    return [detail?.by === 'model' && 'Titre écrit par une IA', original && `d’origine : ${original}`, detail && whenOf(detail), from]
      .filter(Boolean)
      .join(' · ')
  })
</script>

{#snippet image(size: Size)}
  <img
    src={imageAddress(id, size, { page, turn: 0 })}
    alt={size === 'small' ? title : ''}
    draggable="false"
    onload={loaded}
    onerror={() => why(size)}
  />
{/snippet}

<!-- It follows the image, zoomed and turned. The list of the lines says it all to whoever does not see it. -->
{#snippet mark([left, top, right, bottom]: Area, kind: string)}
  <i
    class={kind}
    aria-hidden="true"
    style:left="{left}%"
    style:top="{top}%"
    style:width="{right - left}%"
    style:height="{bottom - top}%"
  ></i>
{/snippet}

<section class={{ double, short, bare, paired, active: double && active, close: view.scale > 1 }} aria-label={title || 'Document'}>
  <!-- svelte-ignore a11y_no_noninteractive_element_interactions, a11y_no_noninteractive_tabindex (the keys of the viewer work from here) -->
  <div
    class={['stage', dragging && 'dragging']}
    role="group"
    aria-label="Image du document"
    aria-describedby="viewer-keys"
    tabindex="0"
    {@attach setUp}
    onpointerdown={down}
    onpointermove={moved}
    onpointerup={up}
    onpointercancel={up}
    ondblclick={(event) => (view.scale > 1 ? showWhole() : zoomBy(3, at(event)))}
  >
    {#if readable}
      {#key `${id} ${page} ${tries}`}
        <div
          class="document"
          style:left="{screen.width / 2 + view.x}px"
          style:top="{margins.top + free.height / 2 + view.y}px"
          style:width="{size.width}px"
          style:height="{size.height}px"
          style:transform="translate(-50%, -50%) rotate({turn}deg)"
        >
          {#if ready}
            {@render image('small')}
            {@render image('screen')}
          {/if}
          {#if closer}{@render image('full')}{/if}
          {#if shape && marked && !frame}
            {#each marked.lines as { line, place } (line)}
              {@render mark(place, line === marked.chosen ? 'line chosen' : 'line')}
            {/each}
          {/if}
          {#if shape && pointed && !frame}{@render mark(pointed, 'line chosen')}{/if}
          {#if shape && frame}{@render mark(frame, 'frame')}{/if}
        </div>
      {/key}
      {#if !shape && !problem}<p class="wait" role="status">Chargement…</p>{/if}
    {:else}
      <div class="nothing">
        <Icon name="document" />
        {#if unknown}
          <p>{gone ? 'Document supprimé' : 'Document inconnu'}</p>
        {:else if missing}
          <p>Fichier introuvable</p>
          <small>Il n’est plus à l’endroit que donne l’arbre. Rien d’autre n’est perdu.</small>
        {:else}
          <p>Ce document ne peut pas être affiché</p>
          <small>Son fichier est abîmé, trop grand, ou d’une forme que l’application ne lit pas.</small>
        {/if}
      </div>
    {/if}
  </div>

  {#if onstep && !bare && !paired && !frame}
    <button class="round step before" aria-label="Document précédent" onclick={() => onstep(-1)}><Icon name="left" /></button>
    <button class="round step after" aria-label="Document suivant" onclick={() => onstep(1)}><Icon name="right" /></button>
  {/if}

  {#if frame}
    <form
      aria-label="Découper un détail"
      onsubmit={(event) => {
        event.preventDefault()
        keepCut()
      }}
    >
      {#if refused}<p class="problem" role="alert">{refused}</p>{:else}<p>Placez le cadre sur le détail, et tirez ses bords.</p>{/if}
      <input aria-label="Nom du détail" placeholder="Nom : la signature…" maxlength="200" autocomplete="off" bind:value={called} />
      <button class="pill keep" aria-disabled={cutting}>Garder</button>
      <button class="pill" type="button" onclick={stopCut}>Annuler</button>
    </form>
  {/if}
  <div class={['below', { cutting: frame }]}>
    {#if (problem && !gone) || uncounted}
      <p class="problem" role="alert">
        {problem ?? 'Le nombre de pages n’est pas connu pour l’instant.'}
        {#if (!detail || uncounted || late) && !unknown}<button class="pill" onclick={retry}>Réessayer</button>{/if}
      </p>
    {/if}
    <div class="caption">
      <h2>{title}</h2>
      <p>{said}</p>
    </div>
    {#if readable}
      <div class="controls">
        {#if detail?.pages && detail.pages > 1}
          <div class="pill" role="group" aria-label="Pages">
            <button aria-label="Page précédente" disabled={page === 1} onclick={() => turnPage(-1)}><Icon name="left" /></button>
            <span class="value" role="status">
              <span class="unseen">Page</span> {page} / {detail.all_pages}
            </span>
            <button aria-label="Page suivante" disabled={page === detail.pages} onclick={() => turnPage(1)}><Icon name="right" /></button>
          </div>
        {/if}
        <div class="pill" role="group" aria-label="Zoom et rotation">
          <button aria-label="Réduire" onclick={() => zoomBy(1 / 1.4)}><Icon name="minus" /></button>
          <button class="value" aria-label="Voir tout le document" title="Tout voir" onclick={showWhole}>
            {Math.round(view.scale * 100)} %
          </button>
          <button aria-label="Agrandir" onclick={() => zoomBy(1.4)}><Icon name="plus" /></button>
          <button aria-label="Tourner d’un quart de tour" title="Tourner" disabled={!detail} onclick={rotate}><Icon name="turn" /></button>
        </div>
      </div>
      {#if detail?.all_pages && page === detail.pages && detail.all_pages > page}
        <p class="cut">Les {detail.pages} premières pages sont montrées.</p>
      {/if}
    {/if}
  </div>
</section>

<style>
  section {
    position: relative;
    min-width: 0;
    flex: 1;
    overflow: hidden;
  }

  .stage {
    position: absolute;
    inset: 0;
    overflow: hidden;
    touch-action: none;
    user-select: none;
    -webkit-user-select: none;
  }

  .stage:focus-visible {
    outline: 1px solid color-mix(in srgb, var(--ink-soft), transparent 25%);
    outline-offset: -4px;
  }

  .close .stage {
    cursor: grab;
  }

  .close .dragging {
    cursor: grabbing;
  }

  .document {
    position: absolute;
  }

  img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }

  .line {
    position: absolute;
    border-radius: 3px;
  }

  .line.chosen {
    outline: 2px solid var(--lit-edge);
    background: color-mix(in srgb, var(--lit), transparent 80%);
  }

  /* What is out of it is left behind: it is not kept. */
  .frame {
    position: absolute;
    outline: 2px solid var(--lit);
    box-shadow: 0 0 0 200vmax rgb(18 19 17 / 58%);
    cursor: move;
  }

  /* Its corners, to be held. */
  .frame::before {
    position: absolute;
    inset: -7px;
    background: conic-gradient(var(--lit) 0 0) 0 0, conic-gradient(var(--lit) 0 0) 100% 0, conic-gradient(var(--lit) 0 0) 0 100%,
      conic-gradient(var(--lit) 0 0) 100% 100%;
    background-repeat: no-repeat;
    background-size: 14px 14px;
    content: '';
  }

  form {
    position: absolute;
    z-index: 1;
    right: 10px;
    bottom: 12px;
    left: 10px;
    display: flex;
    max-width: 560px;
    margin: 0 auto;
    flex-wrap: wrap;
    align-items: center;
    justify-content: center;
    gap: 8px;
  }

  form p {
    width: 100%;
    margin: 0;
    padding: 6px 14px;
    border-radius: 14px;
    background: var(--surface);
    font-size: 14px;
    text-align: center;
  }

  form p.problem {
    justify-content: center;
  }

  form input {
    min-width: 0;
    height: 44px;
    padding: 0 16px;
    flex: 1 1 90px;
    border: 1px solid var(--line);
    border-radius: 999px;
    background: var(--surface);
    color: inherit;
    font: inherit;
    /* Smaller, a telephone zooms on it. */
    font-size: 16px;
  }

  form .pill {
    height: 44px;
  }

  form .keep {
    background: var(--ink);
    color: var(--surface);
  }

  section .cutting,
  section.short .cutting {
    display: none;
  }

  @media (hover: hover) {
    .line:hover:not(.chosen) {
      outline: 1.5px solid var(--lit-edge);
      cursor: pointer;
    }
  }

  .wait,
  .nothing {
    position: absolute;
    inset: 40% 24px auto;
    margin: 0;
    color: var(--ink-soft);
    text-align: center;
  }

  .nothing {
    display: grid;
    inset-block: 30% auto;
    justify-items: center;
    gap: 8px;
  }

  .nothing > :global(svg) {
    width: 44px;
    height: 44px;
    stroke-width: 1;
  }

  .nothing p {
    margin: 6px 0 0;
    color: var(--ink);
    font: 400 24px/1.2 var(--serif);
  }

  .nothing small {
    max-width: 340px;
    font-size: 14px;
  }

  .round {
    position: absolute;
  }

  .step {
    top: calc(50% - 40px);
  }

  .before {
    left: 14px;
  }

  .after {
    right: 14px;
  }

  .below {
    position: absolute;
    right: 0;
    bottom: 0;
    left: 0;
    display: grid;
    min-height: 118px;
    padding: 0 24px 22px;
    align-content: end;
    justify-items: center;
    gap: 12px;
    pointer-events: none;
  }

  .below > :global(*) {
    pointer-events: auto;
  }

  .caption {
    display: grid;
    width: min(100%, 640px);
    justify-items: center;
    text-align: center;
    pointer-events: none;
  }

  /* The document comes over it. */
  .close .caption {
    visibility: hidden;
  }

  h2 {
    display: -webkit-box;
    margin: 0;
    overflow: hidden;
    font: italic 400 22px/1.2 var(--serif);
    letter-spacing: -0.01em;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow-wrap: anywhere;
  }

  .caption p {
    max-width: 100%;
    margin: 4px 0 0;
    overflow: hidden;
    color: var(--ink-soft);
    font-size: 13px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .controls {
    display: flex;
    justify-content: center;
    gap: 8px;
  }

  .controls .pill {
    height: 44px;
    padding: 0 3px;
    gap: 0;
  }

  .controls button {
    display: grid;
    min-width: 40px;
    height: 40px;
    padding: 0;
    place-items: center;
    border: 0;
    border-radius: 999px;
    background: none;
  }

  .controls button:disabled {
    opacity: 0.35;
    cursor: default;
  }

  .value {
    min-width: 58px !important;
    font-variant-numeric: tabular-nums;
    text-align: center;
  }

  .cut {
    margin: 0;
    color: var(--ink-soft);
    font-size: 13px;
  }

  .problem {
    display: flex;
    margin: 0;
    align-items: center;
    gap: 14px;
    color: var(--alert);
  }

  .problem .pill {
    color: var(--ink);
  }

  .double.active h2 {
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, var(--ink), transparent 60%);
    text-decoration-thickness: 1px;
    text-underline-offset: 5px;
  }

  @media (min-width: 1100px) {
    section:not(.double) .below {
      padding-inline: 230px;
    }

    /* As in a museum: the title in the middle, the controls aside. */
    section:not(.double) .controls {
      position: absolute;
      right: 24px;
      bottom: 22px;
      align-items: end;
      flex-direction: column;
    }
  }

  @media (max-width: 700px) {
    .step {
      top: auto;
      bottom: 22px;
    }

    .below {
      min-height: 0;
    }

    /* Not under the buttons, even without any control between them. */
    .below:not(:has(.controls)) {
      padding-bottom: 78px;
    }

    section:not(.short) .controls {
      align-items: center;
      flex-direction: column;
    }
  }

  /* The title goes between the buttons above, on one line. */
  section.short .below {
    display: contents;
  }

  section.short .caption {
    position: absolute;
    top: 14px;
    right: 174px;
    left: 100px;
    width: auto;
    height: 44px;
    align-content: center;
  }

  @media (min-width: 900px) {
    section.short .caption {
      right: 376px;
    }
  }

  section.bare .caption {
    display: none;
  }

  /* The title is on one line above the buttons: those of the viewer are over the image. */
  section.paired .caption {
    top: auto;
    right: 14px;
    bottom: 57px;
    left: 14px;
    height: 42px;
  }

  section.bare .value,
  section.paired .value {
    min-width: 46px !important;
  }

  section.short h2 {
    font-size: 18px;
    -webkit-line-clamp: 1;
    line-clamp: 1;
  }

  section.short .caption p {
    margin: 0;
    font-size: 12px;
  }

  section.short .controls,
  section.short .step {
    top: auto;
    bottom: 11px;
  }

  section.short .controls {
    position: absolute;
    right: auto;
    left: 50%;
    flex-direction: row;
    transform: translateX(-50%);
  }

  section.short .problem,
  section.short .cut {
    position: absolute;
    right: 14px;
    bottom: 66px;
    left: 14px;
    justify-content: center;
    text-align: center;
  }
</style>

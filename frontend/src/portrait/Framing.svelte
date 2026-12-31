<script lang="ts">
  import { onMount } from 'svelte'
  import type { Attachment } from 'svelte/attachments'
  import { ApiError, checkImage, choosePortrait, imageAddress, loadDocument } from '../api'
  import { turnOf, turnTo } from '../gallery/turned.svelte'
  import Icon from '../Icon.svelte'
  import type { Corners, Titled } from '../person/known'
  import type { Box } from '../viewer/view'
  import {
    around,
    cornersOf,
    frameOf,
    hold,
    move,
    rotateTo,
    smallest,
    START,
    turnCorners,
    zoom,
    type Frame,
  } from './frame'

  /** A picture that moves under a circle, until the face is in it. */
  interface Props {
    person: string
    document: Titled
    /** Where the person is said to be already. */
    known: Corners | null
    /** The number of the new portrait, and its document. */
    onchoose: (portrait: number, photo: string) => void
  }
  let { person, document, known, onchoose }: Props = $props()

  /** What the circle takes of the screen, and a step of the arrows, of the circle. */
  const PART = 0.78
  const STEP = 0.06

  let screen = $state<Box>({ width: 0, height: 0 })
  let shape = $state.raw<Box | null>(null)
  let frame = $state.raw<Frame>(START)
  /** How the user turned the document; null until the server says it. */
  let kept = $state<number | null>(null)
  /** The turn that `shape` and `frame` match, and the finest image loaded for it. */
  let shownTurn = 0
  let sharpness = 0
  let turning: Promise<void> | null = null
  let problem = $state<string | null>(null)
  let lost = $state(false)
  let saving = $state(false)
  let dragging = $state(false)
  let stage: HTMLElement

  const turn = $derived(turnOf(document.id, kept ?? 0))
  const circle = $derived(Math.max(1, PART * Math.min(screen.width, screen.height)))
  const picture = $derived(shape && around(frame, shape, circle))
  /** The slider: from the whole picture to the closest, each step as much closer. */
  const closeness = $derived(shape && frame.size < 1 ? (100 * Math.log(frame.size)) / Math.log(smallest(shape)) : 0)

  const say = (error: unknown) => (error instanceof ApiError ? error.message : 'Cette page a un problème.')

  async function load() {
    problem = null
    lost = false
    try {
      kept = (await loadDocument(document.id)).turn
    } catch (error) {
      problem = say(error)
      lost = true
    }
  }
  onMount(load)

  /** The image says nothing of why it did not come: the server is asked. */
  async function why(event: Event) {
    if (lost || !(event.currentTarget as HTMLImageElement).isConnected) return
    lost = true
    try {
      await checkImage(imageAddress(document.id, 'screen', { turn }))
      problem = 'La photo n’est pas arrivée.'
    } catch (error) {
      problem = say(error)
    }
  }

  function loaded(event: Event) {
    const image = event.currentTarget as HTMLImageElement
    // That of the turn before still comes, once it is no longer in the page.
    if (!image.isConnected) return
    const { naturalWidth: width, naturalHeight: height } = image
    const first = shape === null
    if (first) {
      shape = { width, height }
      shownTurn = turn
      sharpness = Math.max(width, height)
      frame = known ? frameOf(turnCorners(known, turn), shape) : hold(START, shape)
      return
    }
    const pixels = Math.max(width, height)
    if (pixels <= sharpness) return
    sharpness = pixels
    shape = { width, height }
  }

  function syncTurn(to: number) {
    if (!shape || to === shownTurn) return
    ;({ frame, shape } = rotateTo(frame, shape, shownTurn, to))
    sharpness = 0
    shownTurn = to
  }

  function zoomBy(by: number, x = 0, y = 0) {
    if (shape && !lost) frame = zoom(frame, shape, circle, frame.size / by, x, y)
  }

  function slide(event: Event) {
    if (!shape || lost) return
    const at = Number((event.currentTarget as HTMLInputElement).value) / 100
    frame = zoom(frame, shape, circle, smallest(shape) ** at)
  }

  async function rotate() {
    if (!shape || lost || saving) return
    problem = null
    const pending = (turning = turnTo(document.id, (turn + 90) % 360))
    syncTurn(turn)
    try {
      await pending
    } catch (error) {
      syncTurn(turn)
      if (turning === pending) problem = say(error)
    } finally {
      if (turning === pending) turning = null
    }
  }

  async function save() {
    if (!shape || lost || saving) return
    saving = true
    problem = null
    try {
      if (turning) await turning
      if (!shape || lost) return
      // As the document is, whatever way the user turned it.
      // The user may be elsewhere when the answer comes.
      const photo = document.id
      onchoose(await choosePortrait(person, photo, turnCorners(cornersOf(frame, shape), 360 - turn)), photo)
    } catch (error) {
      if (!problem) problem = say(error)
      // The button had the focus, and lost it while it waited.
      stage?.focus()
    } finally {
      saving = false
    }
  }

  function key(event: KeyboardEvent) {
    if (event.ctrlKey || event.metaKey || event.altKey || !shape || lost) return
    // With Shift, for the last pixels.
    const step = circle * (event.shiftKey ? STEP / 6 : STEP)
    const go = (x: number, y: number) => () => shape && (frame = move(frame, shape, circle, x * step, y * step))
    const acts: Record<string, () => void> = {
      ArrowLeft: go(1, 0),
      ArrowRight: go(-1, 0),
      ArrowUp: go(0, 1),
      ArrowDown: go(0, -1),
      '+': () => zoomBy(1.15),
      '=': () => zoomBy(1.15),
      '-': () => zoomBy(1 / 1.15),
      '0': () => shape && (frame = zoom(frame, shape, circle, 1)),
      r: rotate,
      Enter: save,
    }
    const pressed = event.key.length === 1 ? event.key.toLowerCase() : event.key
    if (!Object.hasOwn(acts, pressed)) return
    event.preventDefault()
    acts[pressed]()
  }

  // One finger or the mouse moves, two fingers zoom.
  const fingers = new Map<number, { x: number; y: number }>()

  /** From the middle of the circle. */
  function at(event: { clientX: number; clientY: number }) {
    const box = stage.getBoundingClientRect()
    return { x: event.clientX - box.left - screen.width / 2, y: event.clientY - box.top - screen.height / 2 }
  }

  function hands() {
    const [a, b = a] = fingers.values()
    return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, apart: Math.hypot(a.x - b.x, a.y - b.y) }
  }

  function down(event: PointerEvent) {
    if (event.button) return
    stage.setPointerCapture(event.pointerId)
    fingers.set(event.pointerId, at(event))
  }

  function moved(event: PointerEvent) {
    if (!fingers.has(event.pointerId)) return
    const before = hands()
    fingers.set(event.pointerId, at(event))
    if (!shape) return
    const after = hands()
    dragging = true
    frame = move(frame, shape, circle, after.x - before.x, after.y - before.y)
    if (before.apart && after.apart) zoomBy(after.apart / before.apart, after.x, after.y)
  }

  function up(event: PointerEvent) {
    if (fingers.delete(event.pointerId) && !fingers.size) dragging = false
  }

  function wheel(event: WheelEvent) {
    event.preventDefault()
    const lines = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 30 : 1
    const by = Math.max(-150, Math.min(150, event.deltaY * lines))
    // A pinch on a touchpad comes as a wheel with Ctrl, in small steps.
    const { x, y } = at(event)
    zoomBy(Math.exp(-by * (event.ctrlKey ? 0.01 : 0.0016)), x, y)
  }

  const setUp: Attachment<HTMLElement> = (element) => {
    stage = element
    const resized = new ResizeObserver(() => {
      screen = { width: element.clientWidth, height: element.clientHeight }
    })
    resized.observe(element)
    // Svelte listens to the wheel without the right to stop the page.
    element.addEventListener('wheel', wheel, { passive: false })
    const still = (event: TouchEvent) => event.preventDefault()
    element.addEventListener('touchmove', still, { passive: false })
    element.focus()
    return () => {
      resized.disconnect()
      element.removeEventListener('wheel', wheel)
      element.removeEventListener('touchmove', still)
    }
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions, a11y_no_noninteractive_tabindex (it has its own keys) -->
<div
  class={['stage', dragging && 'dragging']}
  role="group"
  aria-label="Photo sous le cercle"
  aria-describedby="framing-keys"
  tabindex="0"
  {@attach setUp}
  onpointerdown={down}
  onpointermove={moved}
  onpointerup={up}
  onpointercancel={up}
  onkeydown={key}
>
  {#if kept !== null && !lost}
    <!-- The small one is there at once, the other one is worth the wait. -->
    {#each ['small', 'screen'] as const as size (`${size} ${turn}`)}
      <img
        src={imageAddress(document.id, size, { turn })}
        alt={size === 'small' ? document.title : ''}
        draggable="false"
        style:width="{picture?.width ?? 0}px"
        style:height="{picture?.height ?? 0}px"
        style:left="{screen.width / 2 - frame.x * (picture?.width ?? 0)}px"
        style:top="{screen.height / 2 - frame.y * (picture?.height ?? 0)}px"
        onload={loaded}
        onerror={(event) => size === 'screen' && why(event)}
      />
    {/each}
    <div class="circle" style:width="{circle}px" style:height="{circle}px"></div>
  {/if}
  {#if !shape && !problem}<p role="status">Chargement…</p>{/if}
</div>
<p id="framing-keys" class="unseen">
  Flèches pour déplacer le cercle, Majuscule et les flèches pour un petit pas, plus et moins pour la taille, zéro pour
  la photo entière, R pour tourner la photo, Entrée pour enregistrer.
</p>

{#if shape && !problem}
  <p class="hint">Enregistrez telle quelle, ou rapprochez le visage.</p>
{/if}
{#if problem}
  <p class="problem" role="alert">
    {problem} {#if lost}<button class="pill" onclick={() => ((shape = kept = null), load())}>Réessayer</button>{/if}
  </p>
{/if}

<div class="controls">
  <Icon name="minus" />
  <input
    type="range"
    aria-label="Zoom"
    min="0"
    max="100"
    step="any"
    value={closeness}
    disabled={!shape || lost}
    oninput={slide}
  />
  <Icon name="plus" />
  <button
    class="round"
    aria-label="Tourner la photo d’un quart de tour"
    title="Tourner"
    disabled={!shape || lost || saving}
    onclick={rotate}
  >
    <Icon name="turn" />
  </button>
  <button class="pill save" disabled={!shape || lost || saving} onclick={save}>
    <Icon name="check" /> {saving ? 'Enregistrement…' : 'Enregistrer'}
  </button>
</div>

<style>
  .stage {
    position: relative;
    display: grid;
    min-height: 160px;
    flex: 1 1 520px;
    overflow: hidden;
    place-items: center;
    border-radius: 20px;
    background: #121311;
    color: #ecece6;
    cursor: grab;
    touch-action: none;
    user-select: none;
    -webkit-user-select: none;
  }

  .dragging {
    cursor: grabbing;
  }

  img {
    position: absolute;
    max-width: none;
  }

  .circle {
    position: absolute;
    top: 50%;
    left: 50%;
    border-radius: 50%;
    box-shadow:
      0 0 0 2px rgb(236 236 230 / 90%),
      0 0 0 200vmax rgb(18 19 17 / 62%);
    transform: translate(-50%, -50%);
    pointer-events: none;
  }

  .hint {
    margin: 12px 0 0;
    color: var(--ink-soft);
    font-size: 14px;
    text-align: center;
  }

  .problem {
    display: flex;
    margin: 12px 0 0;
    align-items: center;
    justify-content: center;
    gap: 14px;
    color: var(--alert);
  }

  .controls {
    display: flex;
    padding-top: 16px;
    flex: none;
    align-items: center;
    gap: 10px;
  }

  input {
    min-width: 60px;
    height: 44px;
    margin: 0;
    flex: 1;
    accent-color: var(--ink);
    cursor: pointer;
  }

  .round {
    display: grid;
    width: 44px;
    height: 44px;
    margin-left: 8px;
    padding: 0;
    flex: none;
    place-items: center;
    border: 0;
    border-radius: 50%;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }

  .round:hover:not(:disabled) {
    background: var(--surface-active);
  }

  .save,
  .save:hover {
    height: 44px;
    background: var(--ink);
    box-shadow: none;
    color: var(--surface);
  }

  @media (width < 380px) {
    .controls {
      flex-wrap: wrap;
    }

    .save {
      flex: 1 0 100%;
      justify-content: center;
    }
  }

  button:disabled,
  input:disabled {
    opacity: 0.45;
    cursor: default;
  }
</style>

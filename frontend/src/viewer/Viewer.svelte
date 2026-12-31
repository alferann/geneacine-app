<script lang="ts">
  import { tick, untrack } from 'svelte'
  import { loadReadings } from '../api'
  import { draft, leave as askFirst } from '../editing/draft.svelte'
  import type { Detail } from '../gallery/library'
  import Icon from '../Icon.svelte'
  import type { Cut, Titled } from '../person/known'
  import About from './About.svelte'
  import Pane from './Pane.svelte'
  import type { Spot } from './reading'
  import Reading from './Reading.svelte'

  interface Props {
    id: string
    /** The document beside it, when there is room for two. */
    beside: string | null
    /** Where to open what was read on it. */
    spot: Spot | null
    /** Those among which one goes from one to the next. */
    list: Titled[]
    /** The list could not be loaded. */
    unlisted: boolean
    onlist: () => void
    onshow: (ids: { document?: string | null; beside?: string | null }) => void
    oncompare: () => void
    onperson: (id: string) => void
    /** The user corrected a document, or deleted a photo. */
    onchanged: () => void
    onclose: () => void
  }
  let { id, beside, spot, list, unlisted, onlist, onshow, oncompare, onperson, onchanged, onclose }: Props = $props()

  /** The width from which two documents are as at ease as one: below, they are smaller, one over the other when the
   * screen is upright. */
  const TWO = 900
  const WIDE = 1100

  let screen = $state(innerWidth)
  let height = $state(innerHeight)
  /** What the user has beside the document; undefined until they choose: then what it says, once it is read. */
  let sheet = $state<'about' | 'reading' | null | undefined>(untrack(() => (spot ? 'reading' : beside === null ? undefined : null)))
  /** For the document that it was opened on, and not for the next one. */
  const opened = untrack(() => ({ id, spot }))
  let reader = $state<Reading>()
  let about = $state<About>()
  /** All of what was read, and not one line, on a small screen. */
  let whole = $state(false)
  let active = $state(0)
  let details = $state.raw<(Detail | null)[]>([null, null])
  let problems = $state.raw<(string | null)[]>([null, null])
  let pages = $state.raw([1, 1])
  let panes = $state<(Pane | undefined)[]>([])

  const ids = $derived(beside !== null ? [id, beside] : [id])
  const paired = $derived(ids.length > 1 && screen < TWO)
  const stacked = $derived(paired && height > screen)
  const current = $derived(Math.min(active, ids.length - 1))
  const pane = $derived(panes[current])
  const place = $derived(list.findIndex((one) => one.id === ids[current]))
  const detail = $derived(details[current])
  const wide = $derived(screen >= WIDE)

  /** A photo has nothing to read, unless it was read when the tree said that it was something else. */
  let offered = $state(false)
  $effect.pre(() => {
    if (!detail) return
    const { id, kind } = detail
    if (kind !== 'photo') {
      // What is written on a detail is read with its document.
      offered = kind !== 'detail'
      return
    }
    offered = false
    loadReadings(id).then(
      ({ readings }) => detail?.id === id && (offered = readings.length > 0),
      () => {},
    )
  })
  const told = $derived((detail ?? list.find((one) => one.id === ids[current]))?.by)
  /** What there is beside it: the choice stays from one document to the next. */
  const shown = $derived.by(() => {
    const asked = sheet === undefined && told ? 'reading' : sheet
    // Before it is known, nothing says that it is a photo.
    return asked === undefined || (asked === 'reading' && detail && !offered) ? (wide ? 'about' : null) : asked
  })
  /** The image stays in view: it makes room for what is read, under it or beside it. */
  const docked = $derived(shown === 'reading' && !wide)
  const under = $derived(docked && (height > screen || screen < 560 || (ids.length > 1 && !paired)))

  $effect.pre(() => {
    void ids[current]
    whole = false
  })

  // What had the keys can be gone with the sheet.
  $effect(() => {
    void [shown, offered, ids[current]]
    if (document.activeElement === document.body) panes[current]?.focus()
  })

  // Two documents need all of the room, and one that just came is the one looked at.
  let before = untrack(() => beside)
  $effect(() => {
    const [now, was] = [beside, before]
    before = beside
    if (now !== null && was === null) {
      sheet = null
      panes[1]?.focus()
    }
  })

  function step(slot: number, by: 1 | -1) {
    const from = list.findIndex((one) => one.id === ids[slot])
    const next = list[(from + by + list.length) % list.length]
    if (next && next.id !== ids[slot]) onshow(slot ? { beside: next.id } : { document: next.id })
  }

  function stopComparing() {
    askFirst(() => {
      onshow({ beside: null })
      active = 0
      panes[0]?.focus()
    })
  }

  /** The one that has the keys and the information. It stays while something is typed about it. */
  function lookAt(slot: number) {
    if (!draft.typed) active = slot
  }

  /** One of them in the place of the one looked at, or beside it. */
  function put(here: boolean, one: string) {
    askFirst(() => {
      const first = here === (current === 0)
      if (!wide) sheet = null
      if (one === ids[first ? 0 : 1]) return
      onshow(first ? { document: one } : { beside: one })
    })
  }

  let fresh = $state<string | null>(null)
  const ways = $derived({
    beside: ids[1 - current] ?? null,
    fresh,
    onfresh: () => (fresh = null),
    oncompare: (one: string) => put(false, one),
    onopen: (one: string) => put(true, one),
    oncut: startCut,
  })

  /** Around the line where the user is, if any. */
  function startCut() {
    askFirst(async () => {
      const chosen = (shown === 'reading' && reader?.chosen()) || null
      if (!wide) sheet = null
      await tick()
      pane?.startCut(chosen)
    })
  }

  /** It shows at once among those of its document. */
  function kept(made: string) {
    fresh = made
    if (!wide || shown !== 'reading') sheet = 'about'
    onchanged()
  }

  async function goToOrigin(cut: Cut) {
    const there = ids.indexOf(cut.id)
    const slot = there < 0 ? current : there
    active = slot
    put(true, cut.id)
    await tick()
    panes[slot]?.point(cut.page, cut.part)
  }

  /** Its document takes its place, unless it is there already. */
  function removed(cut: Cut) {
    const other = ids[1 - current]
    if (other !== undefined) {
      onshow({ document: other, beside: null })
      active = 0
    } else onshow({ document: cut.id })
    onchanged()
  }

  /** One thing at a time. */
  function leave() {
    if (pane?.stopCut()) return
    if (shown === 'reading' && reader?.back()) return
    if (shown === 'about' && about?.back()) return
    if (shown && !wide) sheet = null
    else if (ids.length > 1) stopComparing()
    else onclose()
  }

  /** What the user corrected, or what was just read, shows everywhere. */
  async function changed() {
    onchanged()
    await pane?.load()
  }

  function turnTo(what: 'about' | 'reading') {
    askFirst(() => {
      sheet = shown === what ? null : what
      whole = false
    })
  }

  function key(event: KeyboardEvent) {
    if (event.ctrlKey || event.metaKey || event.altKey) return
    // They have their own keys.
    if ((event.target as HTMLElement).closest('select, form') && event.key !== 'Escape') return
    const inAbout = (event.target as HTMLElement).closest('aside') !== null
    if (!inAbout && pane?.cutKey(event)) return event.preventDefault()
    const close = pane?.isClose() && !inAbout
    const acts: Record<string, (() => void) | false | undefined> = {
      Escape: leave,
      ArrowLeft: close && event.shiftKey ? () => pane?.pan(1, 0) : list.length > 1 && (() => step(current, -1)),
      ArrowRight: close && event.shiftKey ? () => pane?.pan(-1, 0) : list.length > 1 && (() => step(current, 1)),
      ArrowUp: close && (() => pane?.pan(0, 1)),
      ArrowDown: close && (() => pane?.pan(0, -1)),
      PageUp: !inAbout && (() => pane?.turnPage(-1)),
      PageDown: !inAbout && (() => pane?.turnPage(1)),
      '+': () => pane?.zoomBy(1.4),
      '=': () => pane?.zoomBy(1.4),
      '-': () => pane?.zoomBy(1 / 1.4),
      '0': () => pane?.showWhole(),
      r: () => pane?.rotate(),
      i: () => turnTo('about'),
      l: offered && (() => turnTo('reading')),
      s: reader && (() => reader?.step(1)),
      p: reader && (() => reader?.step(-1)),
      d: reader && (() => reader?.nextDoubt()),
    }
    const pressed = event.key.length === 1 ? event.key.toLowerCase() : event.key
    const act = Object.hasOwn(acts, pressed) && acts[pressed]
    if (!act) return
    event.preventDefault()
    act()
  }
</script>

<svelte:window bind:innerWidth={screen} bind:innerHeight={height} />

<!-- svelte-ignore a11y_no_noninteractive_element_interactions (a dialog with its own keys) -->
<dialog
  aria-label="Visionneuse"
  class={['dark', { docked, under, stacked }]}
  {@attach (element) => {
    element.showModal()
    untrack(() => panes[0])?.focus()
  }}
  onkeydown={key}
  oncancel={(event) => {
    // The way back of a telephone.
    event.preventDefault()
    leave()
  }}
>
  <p id="viewer-keys" class="unseen">
    Flèches gauche et droite d’un document à l’autre, Page précédente et suivante dans un document, plus et moins pour
    le zoom, zéro pour tout voir, R pour tourner, I pour les informations, L pour la lecture. Dans une lecture, S et P pour
    la ligne suivante et la précédente, D pour le doute suivant. Dans une découpe, les flèches déplacent le
    cadre, Majuscule et les flèches l’étirent, Entrée le garde, Échap l’abandonne.
  </p>
  <header>
    {#if place >= 0}
      <p class="count" aria-live="polite">
        <span class="unseen">Document</span> {place + 1} <span aria-hidden="true">/</span><span class="unseen">sur</span>
        {list.length}
      </p>
    {:else if unlisted}
      <button class="pill" onclick={onlist}>Liste non chargée : réessayer</button>
    {/if}
    <span class="between"></span>
    {#if screen >= TWO || paired}
      <button
        class={screen >= TWO ? 'pill' : 'round'}
        aria-label="Comparer"
        title="Comparer"
        aria-pressed={beside !== null}
        onclick={beside === null ? oncompare : stopComparing}
      >
        <Icon name="compare" /> {screen >= TWO ? 'Comparer' : ''}
      </button>
    {/if}
    {#if offered}
      <button
        class={screen >= TWO ? 'pill' : 'round'}
        aria-label="Lecture"
        title="Lecture"
        aria-pressed={shown === 'reading'}
        onclick={() => turnTo('reading')}
      >
        <Icon name="reading" /> {screen >= TWO ? 'Lecture' : ''}
      </button>
    {/if}
    <button class="round" aria-label="Informations" aria-pressed={shown === 'about'} onclick={() => turnTo('about')}><Icon name="info" /></button>
    <button class="round" aria-label="Fermer la visionneuse" onclick={onclose}><Icon name="close" /></button>
  </header>
  <div class="panes">
    {#each ids as one, slot (slot)}
      <!-- svelte-ignore a11y_no_static_element_interactions (only notes where the user is) -->
      <div class={['pane', { aside: paired && docked && slot !== current }]} onpointerdowncapture={() => lookAt(slot)} onfocusincapture={() => lookAt(slot)}>
        <Pane
          bind:this={panes[slot]}
          id={one}
          known={list.find((other) => other.id === one)}
          double={ids.length > 1}
          active={current === slot}
          bare={docked}
          paired={paired ? (stacked && slot ? 'below' : 'above') : null}
          oncut={kept}
          marks={current === slot && shown === 'reading' ? (reader?.marks() ?? null) : null}
          onmark={(line) => reader?.touch(line)}
          bind:page={() => pages[slot], (page) => (pages = pages.with(slot, page))}
          bind:detail={() => details[slot], (detail) => (details = details.with(slot, detail))}
          bind:problem={() => problems[slot], (problem) => (problems = problems.with(slot, problem))}
          onstep={list.length > 1 ? (by) => step(slot, by) : null}
        />
      </div>
    {/each}
  </div>
  {#if shown === 'about'}
    <aside class={{ covering: !wide }} aria-label="Informations">
      <About
        id={ids[current]}
        {detail}
        failed={problems[current] !== null}
        {onperson}
        onchanged={changed}
        {ways}
        onorigin={goToOrigin}
        onremoved={removed}
        bind:this={about}
      />
    </aside>
  {:else if shown === 'reading'}
    <aside class={['read', { whole }]} aria-label="Lecture">
      {#if detail}
        {#key detail.id}
          <Reading
            bind:this={reader}
            document={detail.id}
            page={pages[current]}
            pages={detail.pages ?? 1}
            {detail}
            compact={!wide}
            covers={under}
            bind:whole
            onlook={() => pane?.look() ?? null}
            onplace={(page, place) => pane?.show(page, place)}
            spot={detail.id === opened.id ? opened.spot : null}
            onchanged={changed}
            {ways}
          />
        {/key}
      {:else}
        <p role="status">{problems[current] ? 'Aucune lecture pour l’instant.' : 'Chargement…'}</p>
      {/if}
    </aside>
  {/if}
</dialog>

<style>
  dialog {
    /* What a model read, on the image and in the text. */
    --lit: #e3b04b;
    --lit-edge: #b26d17;
    --shadow: none;
    --top: 72px;

    display: flex;
    width: 100vw;
    max-width: none;
    height: 100dvh;
    max-height: none;
    padding: 0;
    border: 0;
    overflow: hidden;
    background: var(--paper);
    color: var(--ink);
  }

  dialog::backdrop {
    background: var(--paper);
  }

  header {
    position: absolute;
    z-index: 2;
    top: 14px;
    right: 14px;
    left: 24px;
    display: flex;
    align-items: center;
    gap: 8px;
    pointer-events: none;
  }

  header > button {
    pointer-events: auto;
  }

  .between {
    margin-right: auto;
  }

  /* Over a light document too. */
  .count {
    margin: 0 0 0 -10px;
    padding: 7px 12px;
    border-radius: 999px;
    background: var(--surface);
    color: var(--ink);
    font-size: 13px;
    font-variant-numeric: tabular-nums;
    letter-spacing: 0.06em;
  }

  header .pill {
    min-width: 0;
    height: 44px;
  }

  dialog :global(.round) {
    display: grid;
    width: 44px;
    height: 44px;
    padding: 0;
    flex: none;
    place-items: center;
    border: 0;
    border-radius: 50%;
    background: var(--surface);
  }

  dialog :global(.round:hover),
  header > button[aria-pressed='true'] {
    background: var(--surface-active);
    color: var(--ink);
  }

  .panes {
    display: flex;
    min-width: 0;
    flex: 1;
  }

  .pane {
    display: flex;
    min-width: 0;
    flex: 1;
  }

  .pane + .pane {
    border-left: 1px solid var(--line);
  }

  .stacked .panes {
    flex-direction: column;
  }

  .stacked .pane {
    min-height: 0;
  }

  .stacked .pane + .pane {
    border-top: 1px solid var(--line);
    border-left: 0;
  }

  /* A small screen has no room for both and for what is said of one. */
  .pane.aside {
    display: none;
  }

  aside {
    width: 360px;
    margin: var(--top) 14px 14px 4px;
    padding: 22px 24px 30px;
    flex: none;
    overflow: hidden auto;
    border-radius: 24px;
    background: var(--surface);
    overscroll-behavior: contain;
    scrollbar-color: var(--surface-active) transparent;
    scrollbar-width: thin;
  }

  .read {
    width: 420px;
    padding: 0;
    overflow: hidden;
  }

  .read > p {
    margin: 22px 24px;
    color: var(--ink-soft);
  }

  /* On a small screen, always as high or as wide: the image does not move under the finger. */
  .docked {
    --beside: clamp(310px, 40vw, 380px);
    --under: clamp(270px, 46dvh, 420px);
  }

  .docked .read {
    position: absolute;
    z-index: 1;
    inset: var(--top) 8px 8px auto;
    width: calc(var(--beside) - 8px);
    margin: 0;
  }

  .docked .panes {
    margin-right: var(--beside);
  }

  .under .panes {
    margin: 0 0 var(--under);
  }

  .under .read {
    inset: auto 0 0;
    width: auto;
    height: var(--under);
    border-radius: 24px 24px 0 0;
  }

  .under .whole {
    top: var(--top);
    height: auto;
  }

  .covering {
    position: absolute;
    z-index: 1;
    inset: var(--top) 14px 14px auto;
    width: min(380px, 100vw - 28px);
    margin: 0;
    box-shadow: 0 8px 50px var(--shade);
  }
</style>

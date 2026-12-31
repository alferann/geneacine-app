<script module lang="ts">
  /** In the French of today, or as it is written: kept from one document to the next. */
  const language = $state({ french: true })
</script>

<script lang="ts">
  import { tick, untrack } from 'svelte'
  import { ApiError, askReading, loadDocumentForm, loadReadings, removeReading } from '../api'
  import { leave } from '../editing/draft.svelte'
  import type { Saved } from '../editing/forms'
  import SavedBar from '../editing/SavedBar.svelte'
  import type { Detail } from '../gallery/library'
  import Icon from '../Icon.svelte'
  import type { DocumentForm } from './filing'
  import FilingCaption from './FilingCaption.svelte'
  import LinkList, { type Ways } from './Links.svelte'
  import type { Marks } from './Pane.svelte'
  import {
    askedWhen,
    captionOf,
    factsOf,
    isWaiting,
    isWhole,
    landmarksOf,
    linesOf,
    nameOf,
    nextSpot,
    onPage,
    piecesOf,
    READERS,
    readingOf,
    sayDoubt,
    sayLine,
    sayNoted,
    sayOthers,
    sayOwn,
    sayPage,
    sayStatus,
    spotsOf,
    stateOf,
    type Line,
    type Reading,
    type Readings,
    type Spot,
    whoLeft,
  } from './reading'
  import type { Area } from './view'

  /** What a document says: its title, its summary and where to look, then what a model read there, line
   * by line. A part of it can be asked for again. */
  interface Props {
    document: string
    detail: Detail
    /** The page that is shown, among as many. */
    page: number
    pages: number
    /** The image is above it or beside it on a small screen: one line at a time. */
    compact: boolean
    /** All of the text, on a small screen. */
    whole: boolean
    /** It is then over the image. */
    covers: boolean
    /** What is on the screen of the upright image. */
    onlook: () => Area | null
    onplace: (page: number, place: Area) => void
    /** Where to be once it is there. */
    spot: Spot | null
    /** Its title or the facts on the fan changed. */
    onchanged: () => Promise<void>
    ways: Ways
  }
  let { document: id, detail, page, pages, compact, whole = $bindable(), covers, onlook, onplace, spot: wanted, onchanged, ways }: Props = $props()

  /** Between an answer and the next request, while one waits. */
  const EVERY = 15_000

  let found = $state.raw<Readings | null>(null)
  let problem = $state<string | null>(null)
  /** The one that the user chose; otherwise that of the page that is shown. */
  let held = $state<number | null>(null)
  /** Where the user is in it, and in which doubt of the line. */
  let at = $state<number | null>(null)
  let doubt = $state<number | null>(null)
  let working = $state(false)
  let removing = $state(false)
  let refused = $state<string | null>(null)
  let said = $state('')
  let root: HTMLElement
  let middle: HTMLElement
  let room = $state(0)
  let sought = untrack(() => wanted)
  let list = $state<HTMLElement>()
  /** The title and the summary, while the user corrects them. */
  let form = $state.raw<DocumentForm | null>(null)
  let fix = $state<HTMLElement>()
  let saved = $state.raw<Saved | null>(null)

  const read = $derived(found?.readings.filter((one) => one.state === 'lue') ?? [])
  const others = $derived(found?.readings.filter((one) => one.state !== 'lue') ?? [])
  const reading = $derived(read.find((one) => one.id === held) ?? readingOf(read, page) ?? null)
  const lines = $derived(reading ? linesOf(reading) : [])
  const spots = $derived(spotsOf(lines))
  const spot = $derived(doubt === null ? -1 : spots.findIndex((one) => one.line === at && one.doubt === doubt))
  /** One line under the image, and not all of them. */
  const alone = $derived(compact && !whole && lines.length > 0 && !form)
  const caption = $derived(found && captionOf(found.caption))
  const source = $derived(detail.sources[0] ? [detail.sources[0].title, detail.sources[0].page].filter(Boolean).join(', ') : '')
  const visible = $derived(onPage(reading, page))
  const marked = $derived(visible ? landmarksOf(visible) : [])
  const noted = $derived(visible?.facts ?? [])
  const left = $derived(visible?.left ?? [])
  /** There is something to choose between. */
  const translated = $derived(lines.some(({ text, translation }) => translation && translation !== text))
  /** The page that was read is not the one that is shown. */
  const elsewhere = $derived(reading !== null && reading.page !== page)
  /** The page that is shown is read, or waits to be. */
  const here = $derived(found?.readings.some((one) => one.page === page) ?? false)

  const say = (error: unknown) => (error instanceof ApiError ? error.message : 'Cette page a un problème.')

  async function load() {
    const waited = new Set(others.filter(isWaiting).map((one) => one.id))
    const before = found
    try {
      found = await loadReadings(id)
      problem = null
      if (sought) await reach(sought)
      const over = found.readings.find((one) => waited.has(one.id) && !isWaiting(one))
      if (over) said = over.state === 'lue' ? 'La lecture est arrivée.' : 'Une demande a été mise de côté.'
      if (before && (before.caption.title !== found.caption.title || factsOf(before.readings) !== factsOf(found.readings))) onchanged()
    } catch (error) {
      problem = say(error)
    }
  }

  /** Only once, and only when it was not read again since. */
  async function reach({ reading: number, line }: Spot) {
    sought = null
    const there = read.find((one) => one.id === number)
    if (!there) return
    held = number
    // Nobody is anywhere in it before.
    await tick()
    if (line !== null && lines[line]) choose(line)
    // Without a place on the image, its page.
    if (line === null || !lines[line]?.place) onplace(there.page, there.part)
  }

  // It follows what waits while somebody looks at it, and asks for nothing more once nothing does.
  const waits = $derived(others.some(isWaiting))
  $effect(() => {
    const some = waits
    let timer: ReturnType<typeof setTimeout> | undefined
    let over = false
    const follow = async (now: boolean) => {
      clearTimeout(timer)
      if (now && !document.hidden) await untrack(load)
      if (!over && some && !document.hidden) timer = setTimeout(() => follow(true), EVERY)
    }
    const seen = () => follow(some)
    follow(untrack(() => found === null))
    document.addEventListener('visibilitychange', seen)
    return () => {
      over = true
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', seen)
    }
  })

  // Another reading: the user is nowhere in it yet.
  $effect.pre(() => {
    void reading?.id
    untrack(() => {
      at = doubt = null
      removing = false
    })
  })

  // Another page is shown: what was chosen on the one before is left with it.
  $effect.pre(() => {
    void page
    untrack(() => {
      if (reading?.page !== page) held = null
    })
  })

  // What had the keys can be gone.
  $effect(() => {
    void [found, reading, alone, removing, elsewhere, at, form]
    if (document.activeElement === document.body) root.focus({ preventScroll: true })
  })

  /** What is shown on the image. */
  export function marks(): Marks | null {
    if (!reading?.same_file) return null
    const placed = lines.flatMap(({ place }, line) => (place ? [{ line, place }] : []))
    return { page: reading.page, lines: placed, chosen: at }
  }

  /** The line where the user is, on the page that is shown. */
  export function chosen(): Area | null {
    return (at !== null && visible && lines[at].place) || null
  }

  /** What is open over the rest closes first. */
  export function back(): boolean {
    if (form) leave(() => close())
    else if (removing) removing = false
    else if (compact && whole) whole = false
    else return false
    return true
  }

  export function step(by: 1 | -1) {
    if (!lines.length) return
    choose(at === null ? (by > 0 ? 0 : lines.length - 1) : Math.min(lines.length - 1, Math.max(0, at + by)))
  }

  export function nextDoubt() {
    const next = nextSpot(spots, at, doubt)
    if (next) choose(next.line, next.doubt)
  }

  /** From the image: it is on the screen already, and does not move under the finger. */
  export function touch(line: number) {
    choose(line, null, false)
  }

  /** `follow`: the list goes to the line. */
  function choose(line: number, one: number | null = null, move = true, follow = true) {
    held = reading.id
    saved = null
    at = line
    doubt = one
    const { place, doubts } = lines[line]
    said = one === null ? sayLine(lines[line], line, lines.length) : `${sayDoubt(doubts[one])}. ${sayLine({ ...lines[line], doubts: [] }, line, lines.length)}`
    if (move && place && reading.same_file) onplace(reading.page, place)
    // In the list, the keys follow the line.
    const inside = list?.contains(document.activeElement)
    tick().then(() => {
      const button = list?.querySelector<HTMLElement>('[aria-current]')
      if (follow) button?.scrollIntoView({ block: 'nearest' })
      // Under the image, a line starts from its top, and the doubt can be further down.
      if (alone) middle.scrollTop = 0
      if (follow) showDoubt()
      if (inside) button?.focus({ preventScroll: true })
    })
  }

  const showDoubt = () => middle.querySelector('.doubt.now')?.scrollIntoView({ block: 'nearest' })

  // The telephone was turned: there is more or less room for the line.
  $effect(() => {
    void room
    if (untrack(() => alone)) showDoubt()
  })

  function pick(line: number) {
    choose(line)
    // The button says it by itself.
    said = ''
    if (covers) whole = false
  }

  /** The landmarks stay under the hand, to go from one to the next. */
  function land(line: number) {
    choose(line, null, true, false)
    if (covers) whole = false
  }

  /** Back to what the document says, from one of its lines. */
  function tell() {
    at = doubt = null
    middle.scrollTop = 0
  }

  async function correct() {
    refused = null
    saved = null
    try {
      form = await loadDocumentForm(id)
      if (compact) whole = true
      await tick()
      middle.scrollTop = 0
    } catch (error) {
      refuse(say(error))
    }
  }

  async function close(done: Saved | null = null) {
    form = null
    if (compact) whole = false
    if (done) {
      saved = done
      await changed()
    }
    await tick()
    fix?.focus()
  }

  async function changed() {
    await Promise.all([load(), onchanged()])
  }

  /** One line, or all of them from the one where the user is. */
  async function unfold() {
    whole = !whole
    await tick()
    list?.querySelector('[aria-current]')?.scrollIntoView({ block: 'center' })
    if (alone) showDoubt()
  }

  /** Said above all the rest, whatever was touched. */
  async function refuse(why: string) {
    refused = why
    await tick()
    middle.scrollTop = 0
  }

  function showPage() {
    onplace(reading.page, reading.part)
    if (covers) whole = false
  }

  function roam(event: KeyboardEvent) {
    const by = ({ ArrowDown: 1, ArrowUp: -1 } as const)[event.key as 'ArrowDown']
    if (!by) return
    event.preventDefault()
    step(by)
    said = ''
  }

  /** `again`: the part of one that was already asked for; otherwise what is on the screen. */
  function send(again: Reading | null) {
    said = ''
    if (again && again.page > pages) {
      refuse(`Le fichier a changé et n’a plus de page ${again.page} : montrez ce que vous voulez faire lire.`)
      return
    }
    const part = again?.part ?? onlook()
    if (!part) {
      refuse('L’image n’est pas affichée : il n’y a rien à faire lire.')
      return
    }
    write(() => askReading(id, again?.page ?? page, part), 'Demande envoyée.')
  }

  async function write(work: () => Promise<void>, done: string) {
    if (working) return
    working = true
    refused = null
    said = ''
    try {
      await work()
      await load()
      said = done
    } catch (error) {
      await load()
      refuse(say(error))
    } finally {
      working = false
    }
  }

  const remove = (one: Reading, done: string) => write(() => removeReading(one.id), done)
</script>

<!-- One language in the list; both for the line where the user is, to compare it with the image. -->
{#snippet text(line: Line, chosen: boolean)}
  {const cut = $derived(piecesOf(line))}
  {const other = $derived(!!line.translation && line.translation !== line.text)}
  {const french = $derived(language.french && !chosen)}
  {#if other && french}<span class="french">{line.translation}</span>
  {:else}
    <span class={french ? 'french' : 'text'}>
      {#each cut.pieces as piece}
        {#if piece.doubt === null}{piece.text}{:else}<u class={{ now: chosen && piece.doubt === doubt }}>{piece.text}</u>{/if}
      {/each}
    </span>
    {#if other && chosen}<span class="translation">{line.translation}</span>{/if}
  {/if}
  {#each line.doubts as one, i}
    <span class={['doubt', { now: chosen && i === doubt }]}>{sayDoubt(one)}</span>
  {/each}
  {#if chosen && !line.place && reading.same_file}<span class="gone">Sa place sur l’image n’est pas connue.</span>{/if}
{/snippet}

{#snippet other()}
  {#if reading?.found === 'incomplete'}
    <p class="gone">Il manque une partie du texte{reading.missing ? ` : ${reading.missing}` : ''}.</p>
  {/if}
  {#if elsewhere}
    {#if found && !here}<p>{sayPage(found, page)}</p>{/if}
    <p>
      Lu sur la page {reading.page}.
      {#if reading.same_file}<button class="link" onclick={showPage}>La montrer</button>{/if}
    </p>
  {/if}
{/snippet}

{#snippet story()}
  {#if found && caption}
    {const name = $derived(caption.title || detail.original)}
    <header class="story">
      <h2>{name}</h2>
      {#if name !== detail.original}<p class="origin">Titre d’origine : {detail.original}</p>{/if}
      {#if source}<p class="origin">Source : {source}</p>{/if}
      {#if caption.summary}
        <p class="summary">{caption.summary}</p>
        {#if pages > 1 && found.caption.own.summary === null}<p class="origin">D’après la page {found.caption.page}, sur {pages}.</p>{/if}
      {/if}
      {#if visible?.summary && visible.id !== found.caption.reading}
        <p class="summary"><strong>{isWhole(visible) ? `Page ${visible.page}` : 'Cette partie'}</strong> {visible.summary}</p>
      {/if}
      {#if sayOwn(found.caption)}<p class="origin">{sayOwn(found.caption)}.</p>{/if}
      {#if found.caption.outdated}
        <p class="gone">Vous l’avez écrit pour une version précédente du fichier, qui a changé depuis : à relire.</p>
      {/if}
      {#if reading && lines.length && reading.title === undefined && !found.kept}
        <p>Cette lecture date d’avant les titres et les résumés : « Faire relire » les écrit.</p>
      {:else if reading && lines.length && !reading.facts && !found.kept}
        <p>Cette lecture date d’avant les faits marquants : « Faire relire » les cherche.</p>
      {/if}
    </header>
    {#if marked.length && !alone}
      <section class="landmarks" aria-label="Repères">
        <h3>{pages > 1 ? `Repères de la page ${reading.page}` : 'Repères'}</h3>
        {#each marked as { title, landmarks }}
          {#if reading.acts.length > 1}<h4>{title || 'Acte sans titre'}</h4>{/if}
          <ul>
            {#each landmarks as { name, line, text } (line)}
              <li>
                <button class="landmark" aria-pressed={line === at} onclick={() => land(line)}><span>{name}</span> <small>{text}</small></button>
              </li>
            {/each}
          </ul>
        {/each}
      </section>
    {/if}
    {#if noted.length || left.length}
      {#if alone}
        <button class="link" onclick={() => (whole = true)}>{sayNoted(noted, left)} : lire</button>
      {:else}
        <section class="landmarks" aria-label="Faits relevés">
          <h3>Faits relevés</h3>
          <ul>
            {#each noted as { title, who, year, context, status, line }}
              <li>
                <button class="landmark noted" aria-pressed={line === at} onclick={() => land(line)}>
                  <span>{title}</span> <small>{[who || 'Sans nom dans le texte', year].filter(Boolean).join(', ')}</small>
                </button>
                <p>{[context, sayStatus(status)].filter(Boolean).join(' ')}</p>
              </li>
            {/each}
          </ul>
          {#if left.length}
            <details>
              <summary>{sayNoted([], left)}</summary>
              <ul>
                {#each left as one}
                  <li><p><strong>{one.what || 'Un fait, sans dire lequel'}</strong> {whoLeft(one)}{one.why ? ` : ${one.why}` : ', sans dire pourquoi.'}</p></li>
                {/each}
              </ul>
            </details>
          {/if}
        </section>
      {/if}
    {:else if visible?.facts && lines.length && !alone}
      <p>Aucun fait marquant relevé sur cette page, et aucun écarté.</p>
    {/if}
    <button class="link fix" bind:this={fix} onclick={correct}>Corriger le titre ou le résumé</button>
  {/if}
{/snippet}

{#snippet links()}
  <LinkList {id} whole={!detail.missing && detail.pages !== 0} {...ways} />
{/snippet}

{#snippet ask()}
  <button class="pill main" aria-disabled={working} onclick={() => send(null)}><Icon name="reading" /> Faire lire ce que je vois</button>
{/snippet}

<div class={['reading', { alone, small: compact && lines.length > 0 }]} tabindex="-1" bind:this={root}>
  {#if reading && !form}
    <div class="top">
      <p class="warning">{lines.length ? 'Écrit' : 'Lu'} par {READERS[reading.model ?? 'codex']}, une IA, à vérifier sur l’image</p>
      {#if compact && lines.length}
        <button class="pill" aria-expanded={whole} onclick={unfold}>{whole ? 'Replier' : 'Tout le texte'}</button>
      {/if}
    </div>
  {/if}

  <div class="middle" bind:this={middle} bind:clientHeight={room}>
    {#if refused}<p class="problem" role="alert">{refused}</p>{/if}
    {#if problem}
      <p class="problem" role="alert">{problem} <button class="pill" onclick={load}>Réessayer</button></p>
    {/if}

    {#if form}
      <FilingCaption {form} original={detail.original} onsaved={close} onclose={() => close()} onstale={() => {}} />
    {:else if !found}
      {#if !problem}<p role="status">Chargement…</p>{/if}
    {:else if alone}
      {#if others.length}
        <button class="link" onclick={() => (whole = true)}>{sayOthers(others, found)}</button>
      {/if}
      {#if at === null}
        {@render story()}
        <p>{!elsewhere && marks()?.lines.length ? 'Touchez une ligne sur l’image, ou commencez par la première.' : 'Commencez par la première ligne.'}</p>
      {:else}
        <button class="link" onclick={tell}>Revoir le résumé</button>
        <p class="line">{@render text(lines[at], true)}</p>
      {/if}
      {#if !reading.same_file}<p class="gone">Le fichier a changé depuis : sa place sur l’image n’est plus sûre, elle n’est pas montrée.</p>{/if}
      {@render other()}
      {#if at === null}
        {#if found.kept}<p class="gone">{found.kept}</p>{/if}
        {@render links()}
      {/if}
    {:else}
      {@render story()}
      {#each others as one (one.id)}
        <div class="other">
          <p>
            <strong>{one.state === 'de_cote' ? 'Pas de lecture' : 'En attente'}</strong>
            <small>{pages > 1 ? `page ${one.page} · ` : ''}{askedWhen(one)}</small>
          </p>
          <p>{stateOf(one, found)}</p>
          <div class="actions">
            {#if one.state === 'de_cote'}<button class="pill" aria-disabled={working} onclick={() => send(one)}>Redemander</button>{/if}
            <button class="pill" aria-disabled={working} onclick={() => remove(one, 'Retirée.')}>Retirer</button>
          </div>
        </div>
      {/each}

      {#if reading}
        {#if read.length > 1}
          <select aria-label="Choisir une lecture" value={reading.id} onchange={(event) => (held = Number(event.currentTarget.value))}>
            {#each read as one (one.id)}<option value={one.id}>{nameOf(one, pages)}</option>{/each}
          </select>
        {/if}
        {#if !reading.same_file}
          <p class="gone">Le fichier a changé depuis cette lecture : le texte reste, mais la place des lignes sur l’image n’est plus montrée.</p>
        {/if}
        {@render other()}
        {#if !lines.length}
          <p>
            {reading.found === 'vide'
              ? 'Rien n’est écrit sur cette image.'
              : 'Il y a du texte, mais rien n’a pu être lu. Une partie plus petite, vue de plus près, se lit mieux.'}
          </p>
        {/if}
        {#if lines.length}
          <div class="all">
            <h3>Texte complet</h3>
            {#if translated}
              <div class="pill" role="group" aria-label="Langue du texte">
                <button aria-pressed={language.french} onclick={() => (language.french = true)}>En français</button>
                <button aria-pressed={!language.french} onclick={() => (language.french = false)}>Comme c’est écrit</button>
              </div>
            {/if}
          </div>
        {/if}
        <!-- svelte-ignore a11y_no_static_element_interactions (its buttons have the keys) -->
        <div bind:this={list} onkeydown={roam}>
          {#each reading.acts as act, i}
            {const first = $derived(reading.acts.slice(0, i).reduce((sum, one) => sum + one.lines.length, 0))}
            <h4>{act.title || 'Acte sans titre'}</h4>
            <ol>
              {#each act.lines as line, j}
                {const number = $derived(first + j)}
                <li>
                  <!-- One stop for all of them: the arrows go from one to the next. -->
                  <button
                    class="line"
                    aria-current={number === at ? 'true' : undefined}
                    tabindex={number === (at ?? 0) ? 0 : -1}
                    onclick={() => pick(number)}>{@render text(line, number === at)}</button
                  >
                </li>
              {/each}
            </ol>
          {/each}
        </div>
        {#if found.kept}<p class="gone">{found.kept}</p>{/if}
        <div class="actions end">
          {#if removing}
            <p>Supprimer cette lecture ? Pour la retrouver, il faudra la redemander.</p>
            <button class="pill main" aria-disabled={working} onclick={() => remove(reading, 'Lecture supprimée.')}>Supprimer</button>
            <button class="pill" onclick={() => (removing = false)}>Garder</button>
          {:else}
            {#if !found.kept}
              {@render ask()}
              <button class="pill" aria-disabled={working} onclick={() => send(reading)}>Faire relire</button>
            {/if}
            <button class="pill" onclick={() => (removing = true)}>Supprimer cette lecture</button>
          {/if}
        </div>
      {:else}
        {#if !others.length}
          <p>{sayPage(found, page)}</p>
        {/if}
        {#if !found.kept}
          <p>
            Pour l’avoir plus vite, ou de plus près, zoomez sur ce qui vous intéresse. Seule cette image part, chez OpenAI ou chez Anthropic.
          </p>
          {@render ask()}
        {/if}
      {/if}
      {@render links()}
    {/if}
    <SavedBar {saved} onundone={changed} ondrop={() => (form = null)} />
  </div>

  {#if alone && marked.length}
    <div class="row" role="group" aria-label="Repères">
      {#each marked as { title, landmarks }}
        {#if reading.acts.length > 1}<span>{title || 'Acte sans titre'}</span>{/if}
        {#each landmarks as { name, line } (line)}
          <button class="pill" aria-pressed={line === at} onclick={() => land(line)}><span>{name}</span></button>
        {/each}
      {/each}
    </div>
  {/if}
  {#if lines.length && !form}
    <div class="foot">
      <button class="round" aria-label="Ligne précédente" title="Ligne précédente" aria-disabled={at === 0} onclick={() => step(-1)}>
        <Icon name="up" />
      </button>
      <span class="where"><span class="unseen">Ligne</span> {at === null ? '–' : at + 1} / {lines.length}</span>
      <button class="round" aria-label="Ligne suivante" title="Ligne suivante" aria-disabled={at === lines.length - 1} onclick={() => step(1)}>
        <Icon name="down" />
      </button>
      {#if spots.length}
        <button class="pill" onclick={nextDoubt}>Doute suivant <small>{spot < 0 ? spots.length : `${spot + 1} / ${spots.length}`}</small></button>
      {/if}
    </div>
  {/if}
  <p class="unseen" role="status">{said}</p>
</div>

<style>
  .reading {
    display: flex;
    height: 100%;
    flex-direction: column;
    outline: none;
  }

  .top,
  .foot {
    display: flex;
    flex: none;
    flex-wrap: wrap;
    align-items: center;
    gap: 2px 12px;
    padding: 18px 22px 12px;
  }

  h2 {
    margin: 0 0 6px;
    font: 400 25px/1.18 var(--serif);
    letter-spacing: -0.015em;
    overflow-wrap: anywhere;
  }

  h3 {
    margin: 8px 0 4px;
    font: 400 20px/1.2 var(--serif);
  }

  h4 {
    margin: 14px 0 4px;
    color: var(--ink-soft);
    font: 500 14px/1.35 var(--sans);
    overflow-wrap: anywhere;
  }

  .origin {
    font-size: 13px;
    overflow-wrap: anywhere;
  }

  .summary {
    margin-top: 12px;
    color: var(--ink);
    font-size: 16px;
    line-height: 1.5;
    overflow-wrap: anywhere;
  }

  .summary + .origin {
    margin-top: 6px;
  }

  .landmarks ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  /* What to look for, then what is written there: a touch goes to it on the image. */
  .landmark {
    display: grid;
    width: calc(100% + 24px);
    min-height: 44px;
    margin-left: -12px;
    padding: 6px 12px;
    grid-template-columns: 112px minmax(0, 1fr);
    align-items: center;
    gap: 12px;
    border: 0;
    border-radius: 12px;
    background: none;
    text-align: left;
  }

  .landmark:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 55%);
  }

  .landmark[aria-pressed='true'] {
    background: var(--surface-active);
    box-shadow: inset 3px 0 var(--lit);
  }

  .landmark:focus-visible {
    outline-offset: -2px;
  }

  .landmark span {
    font-size: 15px;
    overflow-wrap: anywhere;
  }

  .landmark.noted {
    display: block;
  }

  .noted small {
    display: block;
  }

  .noted ~ p,
  details p {
    overflow-wrap: anywhere;
  }

  .noted ~ p {
    margin-bottom: 12px;
  }

  details li {
    padding: 6px 0;
  }

  summary {
    min-height: 44px;
    padding: 12px 0;
    color: var(--ink-soft);
    font-size: 14px;
    cursor: pointer;
  }

  .landmark span::first-letter,
  .row button span::first-letter {
    text-transform: uppercase;
  }

  .landmark small {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  /* On a small screen, by their names alone, always in sight. */
  .row {
    display: flex;
    padding: 4px 18px 8px;
    flex: none;
    align-items: center;
    gap: 6px;
    overflow: auto hidden;
    overscroll-behavior: contain;
    scrollbar-width: none;
  }

  .row > * {
    flex: none;
  }

  .row > span {
    max-width: min(170px, 34vw);
    overflow: hidden;
    color: var(--ink-soft);
    font-size: 13px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .row > button + span {
    margin-left: 12px;
  }

  .row button[aria-pressed='true'] {
    background: var(--ink);
    color: var(--surface);
  }

  .row button span {
    display: inline-block;
  }

  .all {
    display: flex;
    margin-top: 6px;
    padding-top: 14px;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px 12px;
    border-top: 1px solid var(--line);
  }

  .all .pill {
    padding: 0 3px;
    gap: 0;
  }

  .all button {
    height: 40px;
    padding: 0 12px;
    border: 0;
    border-radius: 999px;
    background: none;
    font-size: 14px;
  }

  .all button[aria-pressed='true'] {
    background: var(--ink);
    color: var(--surface);
  }

  p {
    margin: 0;
    color: var(--ink-soft);
    font-size: 14px;
  }

  .middle {
    display: flex;
    min-height: 0;
    padding: 0 22px 18px;
    flex: 1;
    flex-direction: column;
    align-items: stretch;
    gap: 12px;
    overflow: hidden auto;
    overscroll-behavior: contain;
    scrollbar-color: var(--surface-active) transparent;
    scrollbar-width: thin;
  }

  .middle:first-child {
    padding-top: 22px;
  }

  .middle > :global(*) {
    flex: none;
  }

  .middle > .pill {
    align-self: start;
  }

  .pill {
    height: 44px;
    padding: 0 16px;
    background: var(--surface-active);
  }

  .main {
    background: var(--ink);
    color: var(--surface);
  }

  button.main:hover {
    background: color-mix(in srgb, var(--ink), var(--surface) 15%);
  }

  [aria-disabled='true'] {
    opacity: 0.45;
    cursor: default;
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .end {
    margin-top: 10px;
    padding-top: 16px;
    border-top: 1px solid var(--line);
  }

  .other {
    display: grid;
    padding: 14px 16px;
    gap: 8px;
    border-radius: 16px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 45%);
  }

  strong {
    margin-right: 6px;
    color: var(--ink);
    font-weight: 500;
  }

  small {
    font-size: 13px;
    opacity: 0.8;
  }

  select {
    width: 100%;
    height: 44px;
    padding: 0 12px;
    border: 0;
    border-radius: 14px;
    background: var(--surface-active);
    color: var(--ink);
    font: inherit;
    font-size: 14px;
    text-overflow: ellipsis;
  }

  ol {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  button.line {
    display: block;
    width: calc(100% + 24px);
    min-height: 40px;
    margin-left: -12px;
    padding: 7px 12px 8px;
    border: 0;
    border-radius: 12px;
    background: none;
    text-align: left;
  }

  button.line:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 55%);
  }

  button.line[aria-current] {
    background: var(--surface-active);
    box-shadow: inset 3px 0 var(--lit);
  }

  button.line:focus-visible {
    outline-offset: -2px;
  }

  .text,
  .french,
  .translation,
  .doubt {
    display: block;
    overflow-wrap: anywhere;
  }

  .text {
    color: var(--ink);
    font: italic 400 18px/1.35 var(--serif);
  }

  .french {
    color: var(--ink);
    font: 400 17px/1.4 var(--serif);
  }

  .translation {
    color: var(--ink-soft);
    font-size: 14px;
  }

  .doubt {
    margin-top: 2px;
    color: var(--lit);
    font-size: 13px;
  }

  u {
    text-decoration: underline dotted 2px var(--lit);
    text-underline-offset: 4px;
  }

  .now {
    border-radius: 3px;
    background: color-mix(in srgb, var(--lit), transparent 72%);
  }

  .doubt.now {
    width: fit-content;
    padding: 0 6px;
    margin-left: -6px;
    color: var(--ink);
  }

  .gone,
  .problem {
    color: var(--alert);
  }

  span.gone {
    display: block;
    margin-top: 2px;
    font-size: 13px;
  }

  .problem .pill {
    color: var(--ink);
  }

  .link {
    min-height: 40px;
    padding: 0;
    align-self: start;
    border: 0;
    background: none;
    font-size: 14px;
    text-decoration: underline;
    text-underline-offset: 4px;
  }

  .foot {
    flex-wrap: nowrap;
    padding: 10px 16px;
    gap: 4px;
    border-top: 1px solid var(--line);
  }

  .foot .round {
    background: none;
  }

  .foot .pill {
    margin-left: auto;
  }

  .where {
    min-width: 54px;
    font-size: 14px;
    font-variant-numeric: tabular-nums;
    text-align: center;
  }

  /* Under the image or beside it: all the room is for the line. */
  .small .top {
    padding: 8px 8px 4px 18px;
    flex-wrap: nowrap;
    justify-content: space-between;
  }

  .small .warning {
    font-size: 13px;
    line-height: 1.3;
  }

  .alone .middle {
    padding: 4px 18px 10px;
    gap: 6px;
  }

  .alone h2 {
    font-size: 21px;
  }

  /* What it says and where to look come before where it is from: there is little room. */
  .alone .story {
    display: flex;
    flex-direction: column;
  }

  .alone .origin {
    margin-top: 4px;
    order: 1;
  }

  .alone .summary {
    margin-top: 6px;
    font-size: 15px;
    line-height: 1.45;
  }

  .alone .text {
    font-size: 21px;
  }

  .alone .translation {
    margin-top: 4px;
    font-size: 15px;
  }

  .alone .doubt {
    margin-top: 6px;
    font-size: 14px;
  }

  .small .foot {
    padding: 6px 8px;
  }

  .small .foot .pill {
    padding: 0 14px;
  }
</style>

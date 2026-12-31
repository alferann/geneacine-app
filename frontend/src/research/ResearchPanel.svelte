<script lang="ts">
  import { tick, untrack, type ComponentProps } from 'svelte'
  import { GAPS } from '../address'
  import { fullName } from '../ancestry'
  import { addSearch, ApiError, loadClimb, moveSearch, passPerson, removeSearch, runClimb, searchAgain, UNREACHABLE } from '../api'
  import Icon from '../Icon.svelte'
  import { count, dayOf } from '../news/words'
  import Linked from '../person/Linked.svelte'
  import AllRead from './AllRead.svelte'
  import type { Climbing } from './climb'
  import Climb from './Climb.svelte'
  import Gaps from './Gaps.svelte'
  import InstructionsForm from './InstructionsForm.svelte'
  import PaceForm from './PaceForm.svelte'
  import Question from './Question.svelte'
  import { detailOf, peersOf, restOf, stepOf, STEPS, titleOf, whyIdle, type Asked, type Line, type Research } from './words'

  /** What is looked for, what comes next, and what came of it. */
  interface Props {
    /** RESEARCH, or GAPS over it. */
    sheet: string
    /** Whose ancestors GAPS is about. */
    tree: Pick<ComponentProps<typeof Gaps>, 'people' | 'centre' | 'yours' | 'problem' | 'onreload'>
    research: Research | null
    problem: string | null
    /** Somebody is open over it: it stays as it is, for the way back. */
    away: boolean
    onopen: (id: string) => void
    ondocument: (id: string) => void
    ongaps: () => void
    /** From GAPS to the searches. */
    onback: () => void
    onclose: () => void
    /** All of it must be asked for again. */
    onreload: () => Promise<void>
    onreply: () => void
    /** How much of the page is under it, from the right edge. */
    hidden: number
  }
  let { sheet, tree, research, problem, away, onopen, ondocument, ongaps, onback, onclose, onreload, onreply, hidden = $bindable() }: Props = $props()

  /** Between an answer and the next request. */
  const EVERY = 15_000
  const MOST_ENDED = 5
  /** A report that is longer is unfolded. */
  const SHORT = 160

  let panel: HTMLElement
  let wide = $state(0)
  let screen = $state(0)
  $effect(() => {
    if (wide && screen && !away) hidden = screen - panel.offsetLeft
  })

  const running = $derived(research?.queue.filter((one) => one.state === 'en_cours' || one.state === 'a_relire') ?? [])
  const next = $derived(research?.queue.filter((one) => one.state === 'a_faire' || one.state === 'attend') ?? [])
  let whole = $state(false)
  const ended = $derived(research?.ended ?? [])
  const firstEnded = $derived(whole || ended.length <= MOST_ENDED + 1 ? ended.length : MOST_ENDED)

  const unknown = $derived(sheet === GAPS)

  let climbing = $state.raw<Climbing | null>(null)
  let climbProblem = $state<string | null>(null)
  let climb = $state<Climb>()
  let climbLoads = 0
  /** The user wants to see it: it takes the keys once it is there. */
  let toClimb = false
  async function follow() {
    const turn = ++climbLoads
    let found: Climbing | null = null
    let why: string | null = null
    try {
      if (research?.climb) found = await loadClimb()
    } catch (error) {
      why = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
    if (turn !== climbLoads) return
    climbProblem = why
    // What was known stays.
    if (!why) climbing = found
    if (!why && !found?.people.some(({ asked }) => asked?.id === picked?.id)) picked = null
    await tick()
    if (!toClimb || away || !climb) return
    toClimb = false
    climb.focus()
  }
  async function reload() {
    await onreload()
    await follow()
  }

  export function showClimb() {
    toClimb = true
  }

  /** One that the climb waits for, that the user chose to answer first. */
  let picked = $state.raw<Asked | null>(null)
  let question = $state<Question>()
  let pace = $state<PaceForm>()

  // It follows the searches while somebody looks at it: never two requests at once.
  $effect(() => {
    if (away || unknown) return
    let timer: ReturnType<typeof setTimeout> | undefined
    let asking = false
    let over = false
    const again = async () => {
      clearTimeout(timer)
      if (asking || document.hidden) return
      asking = true
      await untrack(reload)
      asking = false
      if (!over && !document.hidden) timer = setTimeout(again, EVERY)
    }
    again()
    document.addEventListener('visibilitychange', again)
    return () => {
      over = true
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', again)
    }
  })

  // A line that moves, or goes to another list, loses the keys.
  $effect.pre(() => {
    void [research, climbing]
    const at = untrack(() => panel)?.contains(document.activeElement) ? (document.activeElement as HTMLElement) : null
    if (at) tick().then(() => document.activeElement === document.body && !away && (at.isConnected ? at : panel)?.focus())
  })

  /** Where the user was when somebody opened over it. */
  let left: HTMLElement | null = null
  $effect.pre(() => {
    const gone = away
    untrack(() => {
      if (gone) left = panel?.contains(document.activeElement) ? (document.activeElement as HTMLElement) : null
      else if (panel) tick().then(focus)
    })
  })

  export function focus() {
    const to = left?.isConnected ? left : panel
    left = null
    to?.focus({ preventScroll: true })
  }

  let opener: HTMLElement
  /** Where the searches were, under GAPS. */
  let top = 0
  /** The search that was chosen there: its line has the keys, and is seen. */
  let chosen = $state<number | null>(null)
  const mark = ({ id }: Line) => ({
    'data-search': id,
    ...(chosen === id && { class: 'chosen', tabindex: -1, onblur: () => (chosen = null) }),
  })
  $effect.pre(() => {
    const over = unknown
    untrack(() => {
      if (!panel) return
      if (over) {
        top = panel.scrollTop
        said = ''
        refused = null
      }
      tick().then(() => (over ? startOver() : comeBack()))
    })
  })

  function startOver() {
    panel?.scrollTo(0, 0)
    panel?.focus()
  }

  async function comeBack() {
    panel?.scrollTo(0, top)
    if (away) return
    if (chosen === null) return opener?.focus({ preventScroll: true })
    whole = true
    await tick()
    const find = () => panel?.querySelector<HTMLElement>(`[data-search="${chosen}"]`)
    // It can have come since the list did.
    if (!find()) {
      await reload()
      await tick()
    }
    const line = find()
    line?.scrollIntoView({ block: 'center' })
    if (!line) {
      chosen = null
      if (!problem) refused = 'Cette recherche est terminée depuis longtemps : elle n’est plus dans la liste.'
    }
    ;(line ?? panel)?.focus({ preventScroll: true })
  }

  /** What the last button did, or could not do: always on the screen, wherever the list is. */
  let said = $state('')
  let refused = $state<string | null>(null)

  /** Whether it was written. */
  async function write(work: () => Promise<void>): Promise<boolean> {
    said = ''
    refused = null
    let why: string | null = null
    try {
      await work()
    } catch (error) {
      why = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
    // Refused, the list is not what it was either.
    await reload()
    await tick()
    refused = why
    return why === null
  }

  async function move(line: Line, up: boolean) {
    const peers = () => (research ? peersOf(line, research) : [])
    const at = peers().findIndex((one) => one.id === line.id)
    if (up ? at === 0 : at === peers().length - 1) return
    if (!(await write(() => moveSearch(line.id, up)))) return
    const place = peers().findIndex((one) => one.id === line.id) + 1
    if (place) said = `« ${titleOf(line)} » : ${place === 1 ? '1re' : `${place}e`} sur ${peers().length}.`
  }

  /** The line goes to the other list: the one that takes its place has the keys. */
  async function send(event: MouseEvent, work: () => Promise<void>, done: string) {
    const list = (event.currentTarget as HTMLElement).closest('ul')!
    const { away: button } = (event.currentTarget as HTMLElement).dataset
    const place = [...list.children].indexOf((event.currentTarget as HTMLElement).closest('li')!)
    if (!(await write(work))) return
    said = done
    const rest = list.isConnected ? [...list.children] : []
    const near = rest[Math.min(place, rest.length - 1)]?.querySelector<HTMLElement>(`[data-away="${button}"]`)
    ;(near ?? panel)?.focus()
  }

  let wanted = $state('')
  let adding = $state(false)
  let notAdded = $state<string | null>(null)

  // It answered since: only what it refused is still true.
  $effect(() => {
    void research
    untrack(() => {
      if (refused === UNREACHABLE) refused = null
      if (notAdded === UNREACHABLE) notAdded = null
    })
  })

  async function add(event: SubmitEvent) {
    event.preventDefault()
    if (adding) return
    adding = true
    notAdded = null
    said = ''
    try {
      await addSearch(wanted)
      wanted = ''
      // Once it is there to be seen.
      await reload()
      said = 'Ajoutée à la fin de la liste.'
    } catch (error) {
      notAdded = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    } finally {
      adding = false
    }
  }

  async function showAll(first: number) {
    whole = true
    await tick()
    ;(panel.querySelectorAll<HTMLElement>('.ended > li')[first]?.querySelector<HTMLElement>('button') ?? panel).focus()
  }
</script>

<svelte:window bind:innerWidth={screen} />

{#snippet about(line: Line)}
  {#if line.of_climb}<small class="climbs"><Icon name="up" /> Remontée</small>{/if}
  <strong>{titleOf(line)}</strong>
  {#if line.person && line.question}
    {const { person } = $derived(line as Line & { person: NonNullable<Line['person']> })}
    <p>Pour <button class="link" onclick={() => onopen(person.id)}>{fullName(person)}</button></p>
  {/if}
{/snippet}

{#snippet remover(line: Line)}
  <button
    class="small"
    aria-label="Retirer : {titleOf(line)}"
    title={line.of_climb ? 'Retirer, et passer cette personne' : 'Retirer'}
    data-away="remove"
    onclick={(event) =>
      send(
        event,
        () => removeSearch(line.id),
        line.of_climb ? 'Retirée : la remontée passe cette personne.' : 'Retirée. « Reprendre » la remet dans la liste.',
      )}
  >
    <Icon name="close" />
  </button>
{/snippet}

<div
  class={['panel', { away }]}
  role="dialog"
  aria-labelledby={unknown ? 'gaps-name' : 'research-name'}
  tabindex="-1"
  inert={away}
  bind:this={panel}
  bind:offsetWidth={wide}
  {@attach (element) => {
    if (!untrack(() => away)) element.focus()
  }}
>
  <div class="bar">
    {#if unknown}
      <button class="round back" aria-label="Revenir" title="Revenir" onclick={onback}><Icon name="back" /></button>
    {/if}
    <button class="round" aria-label="Fermer" onclick={onclose}><Icon name="close" /></button>
  </div>

  {#if unknown}
    <div class="content">
      <Gaps
        {...tree}
        {away}
        {onopen}
        onsearch={(id) => {
          chosen = id
          onback()
        }}
      />
    </div>
  {/if}
  <!-- Under it, what was being written stays. -->
  <div class="content" hidden={unknown}>
    {#if research}
      <PaceForm pace={research.pace} onchange={reload} bind:this={pace} />
      <InstructionsForm instructions={research.instructions} onchange={reload} />
    {:else}
      <h2 id="research-name">Recherches</h2>
    {/if}
    {#if problem}
      <p class="problem" role="alert">
        {problem}
        <button class="pill quiet" onclick={reload}>Réessayer</button>
      </p>
    {:else if !research}
      <p class="slow" role="status">Chargement…</p>
    {/if}

    <button class="unknown" bind:this={opener} onclick={ongaps}>Ce que nous ne savons pas encore <Icon name="right" /></button>

    {#if research}
      {#each research.resting as rest (rest.model)}
        <p class="rest"><Icon name="clock" /> <span>{restOf(rest)}</span></p>
      {/each}

      <Question
        asked={picked ?? research.asked}
        {onopen}
        onreply={(id) => {
          // Another one was being answered: the one that was chosen comes now.
          if (picked?.id === id) picked = null
          onreply()
          follow()
        }}
        bind:this={question}
      />

      {#if research.climb}
        <Climb
          {climbing}
          problem={problem ? null : climbProblem}
          pace={research.pace}
          {onopen}
          onask={(asked) => {
            picked = asked
            question?.focus()
          }}
          onrun={async (running) => void (await write(() => runClimb(running)))}
          onpass={async (person, passed) => {
            const done = await write(() => passPerson(person.id, passed))
            if (done) said = passed ? 'C’est noté : la remontée continue sans cette personne, avec ses parents.' : 'De nouveau dans la remontée.'
          }}
          onpace={(what) => pace?.show(what)}
          {ongaps}
          onretry={reload}
          bind:this={climb}
        />
      {/if}

      <section>
        <h3>En ce moment</h3>
        <ul>
          {#each running as line (line.id)}
            {const step = $derived(stepOf(line))}
            <li {...mark(line)}>
              <div>
                {@render about(line)}
                <span class="steps" aria-hidden="true">
                  {#each { length: STEPS } as _, i (i)}<i class={{ past: i + 1 < step.at, now: i + 1 === step.at }}></i>{/each}
                </span>
                <p class="detail">Étape {step.at} sur {STEPS} · {step.said}</p>
              </div>
              {@render remover(line)}
            </li>
          {:else}
            <li class="nothing">{whyIdle(research, new Date(), climbing ? climbing.next !== null : research.climb?.running)}</li>
          {/each}
        </ul>
      </section>

      <section>
        <h3>Ensuite {#if next.length}<small>{next.length}</small>{/if}</h3>
        <ul>
          {#each next as line (line.id)}
            {const peers = $derived(peersOf(line, research))}
            {const place = $derived(peers.indexOf(line))}
            {const detail = $derived(detailOf(line))}
            <li {...mark(line)}>
              <div>
                {@render about(line)}
                {#if detail}<p class="detail">{detail}</p>{/if}
              </div>
              {#if line.state === 'a_faire'}
                <!-- Never disabled for good: at the end of the list, the keys would be lost. -->
                <button class="small" aria-label="Monter : {titleOf(line)}" title="Monter" aria-disabled={place === 0} onclick={() => move(line, true)}>
                  <Icon name="up" />
                </button>
                <button
                  class="small"
                  aria-label="Descendre : {titleOf(line)}"
                  title="Descendre"
                  aria-disabled={place === peers.length - 1}
                  onclick={() => move(line, false)}
                >
                  <Icon name="down" />
                </button>
              {/if}
              {@render remover(line)}
            </li>
          {:else}
            <li class="nothing">Rien d’autre dans la liste.</li>
          {/each}
        </ul>
        <form onsubmit={add}>
          <input
            bind:value={wanted}
            aria-label="Que faut-il chercher ?"
            aria-invalid={notAdded !== null}
            aria-describedby={notAdded ? 'not-added' : undefined}
            placeholder="Que faut-il chercher ?"
            autocomplete="off"
          />
          <button class="pill quiet" aria-disabled={adding}>Ajouter</button>
        </form>
        {#if notAdded}<p class="problem" id="not-added" role="alert">{notAdded}</p>{/if}
      </section>

      {#if !unknown && !away}<AllRead {ondocument} />{/if}

      {#if ended.length}
        <section>
          <h3>Déjà faites</h3>
          <ul class="ended">
            {#each ended.slice(0, firstEnded) as line (line.id)}
              {const when = $derived([line.ended && dayOf(line.ended), line.state === 'de_cote' && 'mise de côté'].filter(Boolean).join(' · '))}
              <li {...mark(line)}>
                <div>
                  {@render about(line)}
                  {#if line.report.length > SHORT}
                    <details>
                      <summary>{when} · Voir le compte rendu</summary>
                      <p class="report"><Linked text={line.report} /></p>
                    </details>
                  {:else}
                    <p class="detail report">{when}{#if line.report}{' · '}<Linked text={line.report} />{/if}</p>
                  {/if}
                </div>
                <button
                  class="pill quiet"
                  aria-label="Reprendre : {titleOf(line)}"
                  title="Recommencer cette recherche depuis le début"
                  data-away="again"
                  onclick={(event) => send(event, () => searchAgain(line.id), 'De nouveau à la fin de la liste.')}
                >
                  Reprendre
                </button>
              </li>
            {/each}
          </ul>
          {#if firstEnded < ended.length}
            <button class="more" onclick={() => showAll(firstEnded)}>Voir {count(ended.length - firstEnded, 'autre', 'autres')}</button>
          {/if}
        </section>
      {/if}
    {/if}
  </div>

  <div class={['end', { some: said || refused }]}>
    <p role="status">{said}</p>
    {#if refused}<p class="problem" role="alert">{refused}</p>{/if}
  </div>
</div>

<style>
  /* In the same place as the panel of somebody, which opens over it. */
  .panel {
    position: fixed;
    z-index: 1;
    inset: 16px 16px 16px auto;
    display: flex;
    width: min(576px, 50vw);
    padding: 0 28px;
    flex-direction: column;
    overflow: hidden auto;
    border-radius: 28px;
    background: var(--surface);
    box-shadow: var(--shadow-panel);
    outline: none;
    overscroll-behavior: contain;
    /* What the keys reach is not under the bar. */
    scroll-padding: 76px 0 12px;
    scrollbar-color: var(--surface-active) transparent;
    scrollbar-width: thin;
    animation: appear 180ms ease-out;
  }

  .away {
    visibility: hidden;
  }

  @keyframes appear {
    from {
      opacity: 0;
      transform: translateX(12px);
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .panel {
      animation: none;
    }
  }

  .bar {
    position: sticky;
    z-index: 2;
    top: 0;
    display: flex;
    min-height: 68px;
    /* As wide as the cards that go under it. */
    margin: 0 -12px;
    padding: 0 2px;
    flex: none;
    align-items: center;
    justify-content: flex-end;
    background: var(--surface);
  }

  .round,
  .small {
    display: grid;
    width: 44px;
    height: 44px;
    padding: 0;
    flex: none;
    place-items: center;
    border: 0;
    border-radius: 50%;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }

  .back {
    margin-right: auto;
  }

  .small {
    width: 40px;
    background: none;
    color: var(--ink-soft);
  }

  .round:hover,
  .small:hover {
    background: var(--surface-active);
  }

  .small[aria-disabled='true'] {
    background: none;
    opacity: 0.35;
    cursor: default;
  }

  .panel :global(.quiet) {
    height: 44px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
    box-shadow: none;
  }

  .panel :global(.quiet:hover) {
    background: var(--surface-active);
  }

  .panel :global(.main) {
    height: 44px;
    background: var(--ink);
    box-shadow: none;
    color: var(--surface);
  }

  .panel :global(.main:hover) {
    background: color-mix(in srgb, var(--ink), var(--surface) 15%);
  }

  .panel :global(.pill[aria-disabled='true']) {
    opacity: 0.6;
    cursor: default;
  }

  .content {
    padding-bottom: 24px;
    flex: 1 0 auto;
  }

  h2 {
    margin: 0 0 6px;
    font: 400 34px/1.12 var(--serif);
    letter-spacing: -0.02em;
  }

  h3 {
    margin: 26px 0 4px;
    font: 400 22px/1.2 var(--serif);
    letter-spacing: -0.01em;
  }

  small,
  .detail,
  summary {
    color: var(--ink-soft);
    font: 400 13px/1.4 var(--sans);
  }

  p {
    margin: 2px 0;
    overflow-wrap: anywhere;
  }

  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    display: flex;
    padding: 8px 0;
    align-items: center;
  }

  li + li {
    border-top: 1px solid var(--surface-active);
  }

  li > div {
    min-width: 0;
    margin-right: 8px;
    flex: 1;
  }

  li strong {
    font-weight: 400;
    overflow-wrap: anywhere;
  }

  li p:not(.detail) {
    font-size: 14px;
  }

  .climbs {
    display: flex;
    align-items: center;
    gap: 4px;
  }

  .climbs :global(svg) {
    width: 14px;
    height: 14px;
  }

  .chosen {
    margin: 0 -8px;
    padding: 8px;
    border-radius: 14px;
    background: color-mix(in srgb, var(--surface), var(--grandparent-1) 28%);
    outline: none;
  }

  .unknown {
    display: flex;
    width: calc(100% + 24px);
    min-height: 52px;
    margin: 18px -12px 0;
    padding: 8px 18px;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    border: 0;
    border-radius: 20px;
    background: color-mix(in srgb, var(--surface), var(--grandparent-3) 30%);
    text-align: left;
  }

  .unknown:hover {
    background: color-mix(in srgb, var(--surface), var(--grandparent-3) 50%);
  }

  .nothing {
    color: var(--ink-soft);
  }

  .report {
    white-space: pre-line;
  }

  summary {
    padding: 6px 0;
    cursor: pointer;
  }

  .steps {
    display: grid;
    margin: 8px 0 6px;
    grid-template-columns: repeat(3, 1fr);
    gap: 6px;
  }

  .steps i {
    height: 5px;
    border-radius: 999px;
    background: var(--surface-active);
  }

  .steps .past {
    background: var(--pin);
  }

  .steps .now {
    background: linear-gradient(90deg, var(--pin) 50%, var(--surface-active) 50%);
  }

  .rest {
    display: flex;
    margin: 12px 0 0;
    padding: 10px 16px;
    align-items: center;
    gap: 10px;
    border-radius: 16px;
    background: color-mix(in srgb, var(--surface), var(--grandparent-1) 28%);
    font-size: 14px;
  }

  form {
    display: flex;
    margin-top: 10px;
    gap: 10px;
  }

  input {
    min-width: 0;
    height: 44px;
    padding: 0 18px;
    flex: 1;
    border: 1px solid var(--surface-active);
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--lift) 45%);
    color: inherit;
    /* Smaller, a phone would zoom on it. */
    font: 400 16px/1 var(--sans);
  }

  input::placeholder {
    color: var(--ink-soft);
  }

  .link {
    min-height: 32px;
    padding: 0;
    border: 0;
    background: none;
    text-align: left;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }

  .more {
    min-height: 44px;
    padding: 0 16px;
    border: 0;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
    font-size: 14px;
  }

  .more:hover {
    background: var(--surface-active);
  }

  .problem {
    color: var(--alert);
  }

  .problem .pill {
    color: var(--ink);
  }

  .slow {
    animation: appear 200ms 500ms backwards;
  }

  .end {
    position: sticky;
    z-index: 2;
    bottom: 0;
    flex: none;
  }

  .end.some {
    padding: 20px 0 max(16px, env(safe-area-inset-bottom));
    background: linear-gradient(transparent, var(--surface) 14px);
  }

  @media (max-width: 760px) {
    .panel {
      inset: 0;
      width: auto;
      padding: 0 18px;
      border-radius: 0;
    }

    .bar {
      min-height: 60px;
    }

    h2 {
      font-size: 28px;
    }
  }
</style>

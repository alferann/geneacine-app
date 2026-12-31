<script lang="ts">
  import { onDestroy, tick, untrack } from 'svelte'
  import { HISTORY, NEWS } from '../address'
  import { fullName } from '../ancestry'
  import { ApiError, loadNews, loadSeen, markSeen, settle } from '../api'
  import Icon from '../Icon.svelte'
  import Linked from '../person/Linked.svelte'
  import Question from '../research/Question.svelte'
  import type { Asked } from '../research/words'
  import Find from './Find.svelte'
  import Undo from './Undo.svelte'
  import { count, dayOf, detailOf, figures, GROUPS, hourOf, sinceWhen, taskName, titleOf, type News, type Seen, type Task } from './words'

  /** A sheet to read: what the searches did since the last visit. */
  interface Props {
    /** NEWS, HISTORY, or the number of a sheet that was seen. */
    sheet: string
    /** What is about to be cancelled or put back. */
    undo: string | null
    /** The current sheet, that the page already has. */
    current: News | null
    problem: string | null
    /** The only question to ask now. */
    asked: Asked | null
    /** Why nobody knows which one it is. */
    unasked: string | null
    /** Somebody is open over it: it stays as it is, for the way back. */
    away: boolean
    onopen: (id: string) => void
    ondocument: (id: string) => void
    onsheet: (sheet: string) => void
    /** `instead` of the step that is open. */
    onundo: (what: string, instead?: boolean) => void
    /** One step back; `written` is what was cancelled or put back, if anything was. */
    onback: (written: string | null) => void
    onseen: () => void
    onclose: () => void
    onreply: () => void
    onresearch: () => void
    /** The current sheet must be asked for again. */
    onreload: () => Promise<void>
    /** How much of the page is under it, from the right edge. */
    hidden: number
  }
  let {
    sheet,
    undo,
    current,
    problem,
    asked,
    unasked,
    away,
    onopen,
    ondocument,
    onsheet,
    onundo,
    onback,
    onseen,
    onclose,
    onreply,
    onresearch,
    onreload,
    hidden = $bindable(),
  }: Props = $props()

  let old = $state.raw<News | null>(null)
  let history = $state.raw<Seen[] | null>(null)
  let failed = $state<string | null>(null)
  /** What a button could not do: said beside « Vu », the only place that is always on the screen. */
  let refused = $state<string | null>(null)
  let seeing = $state(false)
  /** What is unfolded stays so on the way back from a step. */
  let unfolded = $state({ searched: false, sessions: false })
  /** The groups that are shown whole. */
  let whole = $state<string[]>([])
  let panel: HTMLElement
  let wide = $state(0)
  let screen = $state(0)
  $effect(() => {
    if (wide && screen && !away) hidden = screen - panel.offsetLeft
  })

  const news = $derived(sheet === NEWS ? current : old)
  const wrong = $derived(sheet === NEWS ? (failed ?? problem) : failed)
  const said = $derived(news ? figures({ ...news.counts, import: news.imports.length }) : '')
  const nothing = $derived(news !== null && !news.new)
  const groups = $derived(
    GROUPS.map((group) => {
      const lines = news?.lines.filter((one) => one.kind === group.kind) ?? []
      return { ...group, lines, count: Math.max(news?.counts[group.kind] ?? 0, lines.length) }
    })
      .filter((group) => group.lines.length)
      // Somebody who was replaced left the fan: before what was only added.
      .sort((one, other) => Number(replaces(other)) - Number(replaces(one))),
  )
  const replaces = (group: { lines: News['lines'] }) => group.lines.some((one) => one.replaces?.length && !one.cancelled)
  /** Of a sheet that was seen, all that it asked. Now, the questions come one at a time. */
  const tasks = $derived(news?.waiting.filter((one) => news.seen || one.kind !== 'question') ?? [])
  const questions = $derived((news?.waiting.length ?? 0) > tasks.length)
  const MOST_TASKS = 5
  const MOST_YOURS = 3
  const firstTasks = $derived(whole.includes('waiting') || tasks.length <= MOST_TASKS + 1 ? tasks.length : MOST_TASKS)

  const say = (error: unknown) => (error instanceof ApiError ? error.message : 'Cette page a un problème.')

  async function load(asked = sheet) {
    failed = null
    if (asked === NEWS) return
    try {
      const found = asked === HISTORY ? await loadSeen() : await loadNews(asked)
      if (asked !== sheet) return
      if (Array.isArray(found)) history = found
      else old = found
    } catch (error) {
      if (asked === sheet) failed = say(error)
    }
  }
  // The address changes with each step, and often for the same sheet.
  const one = $derived(sheet)
  $effect(() => {
    const asked = one
    untrack(() => {
      old = null
      whole = []
      refused = null
      unfolded = { searched: false, sessions: false }
      load(asked)
    })
  })

  // Another step starts at its beginning, and the way back where the user was.
  let before: { sheet: string; undo: string | null; top: number; line?: string } | null = null
  $effect.pre(() => {
    const [at, step] = [sheet, undo]
    untrack(() => {
      const last = before
      before = { sheet: at, undo: step, top: last?.sheet === at ? last.top : 0, line: last?.line }
      if (panel && last && last.undo === null && step !== null) {
        before.top = panel.scrollTop
        // Its button asks for something else once it is done: the line stays the same.
        before.line = panel.querySelector<HTMLElement>(`[data-undo="${CSS.escape(step)}"]`)?.dataset.line
      }
      if (!last || (last.sheet === at && last.undo === step)) return
      const closing = last.sheet === at && step === null
      tick().then(() => {
        panel?.scrollTo(0, closing ? (before?.top ?? 0) : 0)
        const from = closing && panel?.querySelector<HTMLElement>(`[data-line="${CSS.escape(before?.line ?? '')}"]`)
        ;(from || panel)?.focus({ preventScroll: true })
      })
    })
  })

  // Asked for again, what is cancelled goes lower: a line that moves loses the keys.
  $effect.pre(() => {
    void news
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

  async function see() {
    if (seeing || !news?.mark) return
    seeing = true
    refused = null
    try {
      await markSeen(news.mark)
      onseen()
    } catch (error) {
      refused = say(error)
    } finally {
      seeing = false
    }
  }

  let settled = $state<number[]>([])
  async function finish(task: Task) {
    const done = !settled.includes(task.id)
    refused = null
    try {
      await settle(task.id, done)
      settled = done ? [...settled, task.id] : settled.filter((one) => one !== task.id)
    } catch (error) {
      refused = say(error)
    }
  }

  let answered = false
  // What is done stays under the finger until the sheet closes.
  onDestroy(() => {
    if (settled.length || answered) onreload()
  })

  async function retry() {
    if (sheet === NEWS) {
      failed = null
      await onreload()
    } else await load()
    panel?.focus()
  }

  async function undone(written: string | null) {
    onback(written)
    if (written !== null && sheet !== NEWS) await load()
  }

  /** The button goes away: the first of the lines that come takes the focus. */
  async function showAll(kind: string, first: number) {
    whole = [...whole, kind]
    await tick()
    const lines = panel.querySelectorAll<HTMLElement>(`[data-group="${kind}"] > li`)
    ;(lines[first]?.querySelector<HTMLElement>('button') ?? panel).focus()
  }
</script>

<svelte:window bind:innerWidth={screen} />

{#snippet lines(some: News['lines'])}
  {#each some as line (line.id)}
    <li><Find {line} {onopen} {ondocument} {onundo} /></li>
  {/each}
{/snippet}

<div
  class={['panel', { away }]}
  role="dialog"
  aria-labelledby="news-name"
  tabindex="-1"
  inert={away}
  bind:this={panel}
  bind:offsetWidth={wide}
  {@attach (element) => {
    if (!untrack(() => away)) element.focus()
  }}
>
  <div class="bar">
    {#if undo !== null || sheet !== NEWS}
      <button class="round" aria-label="Revenir" title="Revenir" onclick={() => onback(null)}><Icon name="back" /></button>
    {/if}
    <span></span>
    {#if undo === null && sheet === NEWS && news?.sheets}
      <button class="pill quiet" onclick={() => onsheet(HISTORY)}><Icon name="clock" /> Historique</button>
    {/if}
    {#if undo === null && sheet === NEWS}
      <button class="round" aria-label="Recherches" title="Recherches" onclick={onresearch}><Icon name="research" /></button>
    {/if}
    <button class="round" aria-label="Fermer" onclick={onclose}><Icon name="close" /></button>
  </div>

  <div class="content">
    {#if undo !== null}
      <Undo what={undo} again={news?.yours.some((one) => one.cancelled?.id === undo) ?? false} {onopen} {ondocument} {onundo} onleave={undone} />
    {:else if sheet === HISTORY}
      <h2 id="news-name">Fiches déjà vues</h2>
      {#if wrong}
        <p class="problem" role="alert">{wrong} <button class="pill" onclick={retry}>Réessayer</button></p>
      {:else if history}
        <ul class="sheets">
          {#each history as { id, since, seen, counts } (id)}
            <li>
              <button onclick={() => onsheet(`${id}`)}>
                {since ? `Du ${dayOf(since)} au ${dayOf(seen)}` : `Jusqu’au ${dayOf(seen)}`}
                <small>{figures(counts) || 'des détails'}</small>
              </button>
            </li>
          {:else}
            <li class="nothing">Aucune pour l’instant.</li>
          {/each}
        </ul>
      {:else}
        <p class="slow" role="status">Chargement…</p>
      {/if}
    {:else}
      <h2 id="news-name">Quoi de neuf</h2>
      {#if news}
        <p class="lead">
          {#if nothing}
            Rien de neuf {sinceWhen(news.since).replace(/^D/, 'd')}.
          {:else if news.seen}
            {news.since ? `Du ${dayOf(news.since)} au ${dayOf(news.seen)}` : `Jusqu’au ${dayOf(news.seen)}`} : {said || 'des détails'}
          {:else}
            {sinceWhen(news.since)} : <strong>{said || (news.lines.length ? 'des ajouts, tous annulés' : tasks.length || asked || unasked ? 'quelque chose vous attend' : 'une question, remise à plus tard')}</strong>
          {/if}
        </p>
      {/if}
      {#if wrong}
        <p class="problem" role="alert">{wrong} <button class="pill" onclick={retry}>Réessayer</button></p>
      {:else if !news}
        <p class="slow" role="status">Chargement…</p>
      {/if}
      {#if sheet === NEWS}
        <Question
          {asked}
          {onopen}
          onreply={() => {
            answered = true
            onreply()
          }}
        />
        {#if unasked && questions}
          <p class="problem" role="alert">
            Une question vous attend, mais elle n’a pas pu être lue. <button class="pill" onclick={retry}>Réessayer</button>
          </p>
        {/if}
      {/if}
      {#if news}
        {#if tasks.length}
          <section class="waiting">
            <h3>{news.seen ? 'Vous attendait' : 'Vous attend'}</h3>
            <ul data-group="waiting">
              {#each tasks.slice(0, firstTasks) as task (task.id)}
                {const done = $derived(news.seen ? !!task.done : settled.includes(task.id) !== !!task.done)}
                <li class={{ done }}>
                  <div>
                    <strong>{taskName(task)}</strong>
                    <p><Linked text={task.said} /></p>
                    {#if task.address}<p class="address"><Linked text={task.address} /></p>{/if}
                    {#if task.person}
                      {const { person } = $derived(task as Task & { person: NonNullable<Task['person']> })}
                      <p>Pour <button class="link" onclick={() => onopen(person.id)}>{fullName(person)}</button></p>
                    {/if}
                  </div>
                  {#if !news.seen}
                    <button
                      class="pill quiet"
                      aria-label="C’est réglé : {taskName(task)}, {task.said}"
                      aria-pressed={done}
                      onclick={() => finish(task)}
                    >
                      <Icon name="check" /> {done ? 'Réglé' : 'C’est réglé'}
                    </button>
                  {/if}
                </li>
              {/each}
            </ul>
            {#if firstTasks < tasks.length}
              <button class="more" onclick={() => showAll('waiting', firstTasks)}>
                Voir {count(tasks.length - firstTasks, 'autre', 'autres')}
              </button>
            {:else if news.unsaid}
              <p class="nothing">et {count(news.unsaid, 'autre', 'autres')}.</p>
            {/if}
          </section>
        {/if}

        {#each groups as { kind, name, most, lines: some, count: all } (kind)}
          {const first = $derived(whole.includes(kind) || some.length <= most + 1 ? some.length : most)}
          <section>
            <h3>{name} <small>{all}</small></h3>
            <ul data-group={kind}>{@render lines(some.slice(0, first))}</ul>
            {#if first < some.length}
              <button class="more" onclick={() => showAll(kind, first)}>
                {first ? `Voir ${count(some.length - first, 'autre', 'autres')}` : `Voir ${count(some.length, 'ligne', 'lignes')}`}
              </button>
            {:else if all > some.length}
              <p class="nothing">et {count(all - some.length, 'autre', 'autres')}.</p>
            {/if}
          </section>
        {/each}

        {#if news.yours.length}
          {const first = $derived(whole.includes('yours') || news.yours.length <= MOST_YOURS + 1 ? news.yours.length : MOST_YOURS)}
          <section>
            <h3>Vos modifications</h3>
            <ul data-group="yours">
              {#each news.yours.slice(0, first) as { id, at, lines: some, cancelled } (id)}
                <li class="yours">
                  <div class="session">
                    <small>{dayOf(at)}, {hourOf(at)}</small>
                    <button
                      class="pill quiet"
                      aria-label="{cancelled ? 'Rétablir' : 'Annuler'} : {some.map((one) => `${titleOf(one)}, ${detailOf(one)}`).join(' ; ')}"
                      data-line={id}
                      data-undo={cancelled?.id ?? id}
                      onclick={() => onundo(cancelled?.id ?? id)}
                    >
                      {cancelled ? 'Rétablir' : 'Annuler'}
                    </button>
                  </div>
                  {#each some as line (line.id)}<Find line={{ ...line, cancelled }} {onopen} {ondocument} />{/each}
                </li>
              {/each}
            </ul>
            {#if first < news.yours.length}
              <button class="more" onclick={() => showAll('yours', first)}>Voir {count(news.yours.length - first, 'autre', 'autres')}</button>
            {/if}
          </section>
        {/if}

        {#if news.imports.length}
          <section>
            <h3>Imports</h3>
            <ul>
              {#each news.imports as one}
                <li class="plain">
                  Import du {dayOf(one.at)} : {[
                    one.people && count(one.people, 'personne ajoutée', 'personnes ajoutées'),
                    one.documents && count(one.documents, 'document ajouté', 'documents ajoutés'),
                  ]
                    .filter(Boolean)
                    .join(', ') || 'des fiches mises à jour'}
                </li>
              {/each}
            </ul>
          </section>
        {/if}

        {#if news.searched.length}
          {const allSearched = $derived((news.counts.searched ?? 0) + (news.counts.unanswered ?? 0))}
          <details open={unfolded.searched} ontoggle={(event) => (unfolded.searched = event.currentTarget.open)}>
            <summary>
              {news.counts.searched ? 'Recherches sans résultat' : 'Recherches à refaire'}
              <small>
                {[news.counts.searched, news.counts.unanswered && (news.counts.searched ? `${news.counts.unanswered} sans réponse` : news.counts.unanswered)]
                  .filter(Boolean)
                  .join(' · ')}
              </small>
            </summary>
            <ul>
              {#each news.searched as one (one.id)}
                <li class="plain">
                  <strong>{one.place}</strong> : {one.sought}{one.person ? `, pour ${fullName(one.person)}` : ''}.
                  {#if !one.answered}<em>Le site n’a pas répondu : à refaire.</em>{/if}
                </li>
              {/each}
            </ul>
            {#if allSearched > news.searched.length}
              <p class="nothing">et {count(allSearched - news.searched.length, 'autre', 'autres')}.</p>
            {/if}
          </details>
        {/if}

        {#if news.sessions.length}
          <details open={unfolded.sessions} ontoggle={(event) => (unfolded.sessions = event.currentTarget.open)}>
            <summary>Annuler toute une recherche</summary>
            <ul>
              {#each news.sessions as one (one.id)}
                <li class="session">
                  <span>
                    {dayOf(one.at)}, {hourOf(one.at)}
                    <small>{one.over ? 'tout est annulé' : figures(one.counts)}</small>
                  </span>
                  <button
                    class="pill quiet"
                    aria-label="{one.cancelled ? 'Rétablir' : 'Tout annuler'} : recherche du {dayOf(one.at)}, {hourOf(one.at)}"
                    data-line={one.id}
                    data-undo={one.cancelled ?? one.id}
                    onclick={() => onundo(one.cancelled ?? one.id)}
                  >
                    {one.cancelled ? 'Rétablir' : 'Tout annuler'}
                  </button>
                </li>
              {/each}
            </ul>
          </details>
        {/if}
      {/if}
    {/if}
  </div>

  {#if undo === null && sheet === NEWS && news}
    <div class="end">
      {#if refused}<p class="problem" role="alert">{refused}</p>{/if}
      {#if news.new && news.mark}
        <button class="pill main" aria-disabled={seeing} onclick={see}><Icon name="check" /> Vu</button>
        <button class="pill quiet" onclick={onclose}>Plus tard</button>
      {:else}
        <button class="pill quiet" onclick={onclose}>Fermer</button>
      {/if}
    </div>
  {/if}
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
    gap: 10px;
    background: var(--surface);
  }

  .bar span {
    flex: 1;
  }

  .round {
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

  .round:hover {
    background: var(--surface-active);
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
    height: 48px;
    background: var(--ink);
    box-shadow: none;
    color: var(--surface);
  }

  .panel :global(.main:hover) {
    background: color-mix(in srgb, var(--ink), var(--surface) 15%);
  }

  .panel :global(.main[aria-disabled='true']) {
    opacity: 0.6;
    cursor: default;
  }

  .content {
    padding-bottom: 24px;
    flex: 1 0 auto;
  }

  .content :global(h2) {
    margin: 0 0 6px;
    font: 400 34px/1.12 var(--serif);
    letter-spacing: -0.02em;
  }

  .content :global(h3),
  summary {
    margin: 26px 0 4px;
    font: 400 22px/1.2 var(--serif);
    letter-spacing: -0.01em;
  }

  summary {
    padding: 6px 0;
    cursor: pointer;
  }

  details {
    margin-top: 14px;
    border-top: 1px solid var(--surface-active);
  }

  details summary {
    margin-top: 10px;
  }

  .content :global(p) {
    margin: 2px 0;
    overflow-wrap: anywhere;
  }

  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  small {
    color: var(--ink-soft);
    font: 400 13px/1.4 var(--sans);
  }

  .lead {
    font-size: 16px;
  }

  .lead strong {
    font-weight: 500;
  }

  .nothing {
    color: var(--ink-soft);
  }

  .plain {
    padding: 5px 0;
    overflow-wrap: anywhere;
  }

  .plain strong {
    font-weight: 500;
  }

  em {
    color: color-mix(in srgb, var(--ink), var(--alert) 70%);
    font-style: normal;
  }

  .waiting {
    margin: 18px -12px 0;
    padding: 14px 16px;
    border-radius: 20px;
    background: color-mix(in srgb, var(--surface), var(--grandparent-1) 28%);
  }

  .waiting h3 {
    margin: 0 0 4px;
  }

  .waiting li {
    display: flex;
    padding: 6px 0;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 14px;
  }

  .waiting li > div {
    min-width: 0;
    flex: 1 1 200px;
    font-size: 14px;
  }

  .waiting strong {
    font-weight: 600;
  }

  .waiting li > .pill {
    background: var(--surface);
  }

  .waiting .done > div {
    opacity: 0.6;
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

  .content :global(.more) {
    min-height: 44px;
    padding: 0 16px;
    border: 0;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
    font-size: 14px;
  }

  .content :global(.more:hover) {
    background: var(--surface-active);
  }

  .session {
    display: flex;
    padding: 6px 0;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
  }

  .yours + .yours {
    border-top: 1px solid var(--surface-active);
  }

  .session small,
  .sheets small {
    display: block;
  }

  .session .pill {
    flex: none;
  }

  .sheets {
    margin: 10px -12px 0;
  }

  .sheets button {
    width: 100%;
    padding: 10px 12px;
    border: 0;
    border-radius: 16px;
    background: none;
    text-align: left;
  }

  .sheets button:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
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

  .end,
  .panel :global(.actions) {
    position: sticky;
    z-index: 2;
    bottom: 0;
    display: flex;
    padding: 12px 0 max(18px, env(safe-area-inset-bottom));
    flex: none;
    flex-wrap: wrap;
    gap: 10px;
    background: linear-gradient(transparent, var(--surface) 14px);
  }

  .panel :global(.actions) {
    margin-top: 18px;
  }

  .end .problem {
    flex: 1 0 100%;
    margin: 4px 0 0;
  }

  .end .pill {
    padding: 0 26px;
  }

  .end .pill {
    height: 48px;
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

    .content :global(h2) {
      font-size: 28px;
    }

    .end .pill {
      flex: 1;
      justify-content: center;
    }
  }
</style>

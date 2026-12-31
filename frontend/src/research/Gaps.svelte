<script lang="ts">
  import { tick, untrack } from 'svelte'
  import { fullName, of, usualName, type Person } from '../ancestry'
  import { ApiError, loadGaps } from '../api'
  import { count } from '../news/words'
  import { presumedName } from '../person/known'
  import { branchesOf, isAbout, KINDS, sayAll, sayGaps, sayTried, type AllGaps, type Kind, type Lacking } from './gaps'
  import Lines from './Lines.svelte'
  import Traces from './Traces.svelte'

  /** What nobody knows yet of each ancestor, by grandparent. */
  interface Props {
    /** The fan: what comes from the server has no name. Null until it is there. */
    people: Person[] | null
    /** Who is at its centre. */
    centre: Person | null
    /** Whether that is the user. */
    yours: boolean
    /** Why the fan did not come. */
    problem: string | null
    /** Somebody is open over it. */
    away: boolean
    onopen: (id: string) => void
    /** To see one of the searches. */
    onsearch: (id: number) => void
    /** The fan must be asked for again. */
    onreload: () => void
  }
  let { people, centre, yours, problem, away, onopen, onsearch, onreload }: Props = $props()

  const MOST = 30
  /** A phone could not lay out thousands at once. */
  const MORE = 200

  let answer = $state.raw<{ key: string | null; gaps: AllGaps } | null>(null)
  let refused = $state<string | null>(null)
  const key = $derived(centre?.id ?? null)
  const ready = $derived(people !== null)
  const found = $derived(answer?.key === key ? answer.gaps : null)
  const names = $derived(new Map(people?.map((one) => [one.id, one])))

  let loads = 0
  async function load() {
    refused = null
    const asked = key
    const turn = ++loads
    try {
      const gaps = await loadGaps(asked)
      if (turn !== loads) return
      answer = { key: asked, gaps }
      // Somebody came in the tree since.
      if (gaps.people.some((one) => !names.has(one.id))) onreload()
    } catch (error) {
      if (turn === loads) refused = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  // Again on the way back from somebody: a search may have been asked for there.
  $effect(() => {
    void key
    if (ready && !away) untrack(load)
  })

  let kind = $state<Kind | null>(null)
  let unnoted = $state(false)
  /** The branches that are open: the lines of the others are not even there. */
  let unfolded = $state<Record<number, boolean>>({})
  const lines = $derived(found?.people.filter((one) => names.has(one.id)) ?? [])
  const chosen = $derived(lines.filter((one) => (!kind || isAbout(one, kind)) && !(unnoted && one.noted)))
  /** Without the one at the centre. */
  const ancestors = (some: Lacking[]) => some.filter((one) => one.generation > 1).length
  const own = $derived(chosen.find((one) => one.generation === 1))
  const branches = $derived(people && centre ? branchesOf(chosen, people, centre) : [])
  const several = $derived(chosen.filter((one) => one.branches.length > 1).length)
  const { nobody } = $derived(found ?? { nobody: null })
  // Without its fan, the list could be the one of somebody else.
  const wrong = $derived(refused ?? problem)

  let title: HTMLElement
  async function retry() {
    if (problem || !ready) onreload()
    if (!ready) return
    load()
    await tick()
    // The button went away with the keys.
    if (document.activeElement === document.body) title?.focus({ preventScroll: true })
  }
</script>

{#snippet row(line: Lacking)}
  {const person = $derived(names.get(line.id)!)}
  <button class="row" onclick={() => onopen(line.id)}>
    <span>{fullName(person)} <small>{person.years}</small></span>
    <span class="lacks">{sayGaps(line.gaps, line.counts.facts).join(', ')}</span>
    <small>
      {sayTried(line)}{#if line.living}{' · '}{presumedName(person.sex, { living: true, conflict: false }).toLowerCase()}{/if}
    </small>
  </button>
{/snippet}

<h2 id="gaps-name" tabindex="-1" bind:this={title}>Ce que nous ne savons pas encore</h2>
{#if wrong}
  <p class="problem" role="alert">{wrong} <button class="pill quiet" onclick={retry}>Réessayer</button></p>
{/if}
{#if found}
  {#if centre}
    <p>{sayAll(ancestors(lines), found.ancestors, yours ? null : of(usualName(centre) || 'cette personne'))}</p>
  {:else}
    <p>Personne n’est au centre de l’éventail : c’est de là que part cette liste.</p>
  {/if}

  {#if lines.length}
    <div class="filters">
      <div class="kinds" role="group" aria-label="Montrer">
        <button aria-pressed={kind === null} onclick={() => (kind = null)}>Tout</button>
        {#each Object.entries(KINDS) as [one, name] (one)}
          <button aria-pressed={kind === one} onclick={() => (kind = one as Kind)}>{name}</button>
        {/each}
      </div>
      <label title="Seulement là où aucune recherche n’est notée"><input type="checkbox" bind:checked={unnoted} /> Rien de noté</label>
    </div>
    <p class="chosen" role="status">
      {#if !chosen.length}
        Personne avec ce filtre.
      {:else if kind || unnoted}
        {count(ancestors(chosen), 'ancêtre', 'ancêtres')} avec ce filtre.
      {/if}
      {#if several}
        {several > 1 ? `${several.toLocaleString('fr-FR')}\u00a0sont dans plusieurs branches, et ne comptent qu’une fois.` : 'L’un d’eux est dans plusieurs branches, et ne compte qu’une fois.'}
      {/if}
    </p>
  {/if}

  {#if own}<div class="own">{@render row(own)}</div>{/if}

  {#each branches as { at, person, kin, lines, figures } (at)}
    <details class="branch" style:--tint="var(--grandparent-{at + 1})" bind:open={unfolded[at]}>
      <summary>
        <strong>{person ? fullName(person) : 'Nom inconnu'}</strong>
        <small>{kin} · {count(lines.length, 'ancêtre', 'ancêtres')} à compléter</small>
        {#if !kind}
          <small class="figures">
            {#each Object.entries(KINDS) as [one, name] (one)}
              {#if figures[one as Kind]}<span>{name} <b>{figures[one as Kind].toLocaleString('fr-FR')}</b></span>{/if}
            {/each}
          </small>
        {/if}
      </summary>
      {#if unfolded[at]}<Lines {lines} {row} most={MOST} more={MORE} />{/if}
    </details>
  {/each}

  {#if nobody && (nobody.noted || nobody.searches.length)}
    <details class="branch">
      <summary>
        <strong>Sans personne associée</strong>
        <small>Des recherches qui ne disent pas de qui elles parlent.</small>
      </summary>
      <Traces traces={nobody} {onsearch} />
    </details>
  {/if}
{:else if !wrong}
  <p class="slow" role="status">Chargement…</p>
{/if}

<style>
  h2 {
    margin: 0 0 6px;
    font: 400 34px/1.12 var(--serif);
    letter-spacing: -0.02em;
  }

  p {
    margin: 2px 0;
    overflow-wrap: anywhere;
  }

  /* Wherever the list is, under the bar. */
  .problem {
    position: sticky;
    z-index: 1;
    top: 68px;
    background: var(--surface);
  }

  small {
    color: var(--ink-soft);
    font-size: 13px;
  }

  .filters {
    display: flex;
    margin: 18px 0 0;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 18px;
  }

  .kinds {
    display: flex;
    padding: 4px;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 65%);
  }

  .kinds button {
    height: 36px;
    padding: 0 14px;
    border: 0;
    border-radius: 999px;
    background: none;
    color: var(--ink-soft);
    font-size: 14px;
    white-space: nowrap;
  }

  .kinds button[aria-pressed='true'] {
    background: var(--tab);
    box-shadow: var(--shadow-tab);
    color: var(--ink);
  }

  label {
    display: flex;
    min-height: 44px;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    cursor: pointer;
  }

  input {
    width: 18px;
    height: 18px;
    margin: 0;
    accent-color: var(--ink);
  }

  .chosen {
    min-height: 1.5em;
    margin: 6px 0 12px;
    color: var(--ink-soft);
    font-size: 13px;
  }

  .branch,
  .own {
    margin: 0 -12px 12px;
  }

  summary {
    position: relative;
    display: block;
    padding: 14px 44px 14px 18px;
    border-radius: 20px;
    background: color-mix(in srgb, var(--surface), var(--tint, var(--surface-active)) 45%);
    cursor: pointer;
    overflow-wrap: anywhere;
  }

  summary:hover {
    background: color-mix(in srgb, var(--surface), var(--tint, var(--surface-active)) 65%);
  }

  /* As the chevron of the other icons. */
  summary::after {
    position: absolute;
    top: 24px;
    right: 22px;
    width: 8px;
    height: 8px;
    border: solid var(--ink-soft);
    border-width: 0 1.6px 1.6px 0;
    transform: rotate(45deg);
    content: '';
  }

  [open] > summary::after {
    top: 28px;
    transform: rotate(225deg);
  }

  summary strong {
    display: block;
    font: 400 21px/1.25 var(--serif);
    letter-spacing: -0.01em;
  }

  summary small {
    display: block;
    color: color-mix(in srgb, var(--ink), var(--ink-soft) 60%);
  }

  .figures {
    display: flex;
    margin-top: 4px;
    flex-wrap: wrap;
    gap: 0 14px;
  }

  b {
    font-weight: 600;
  }

  .branch > :global(:not(summary)) {
    margin-right: 12px;
    margin-left: 12px;
  }

  .row {
    display: grid;
    width: calc(100% + 24px);
    min-height: 44px;
    margin: 0 -12px;
    padding: 6px 12px;
    gap: 1px;
    border: 0;
    border-radius: 14px;
    background: none;
    text-align: left;
    overflow-wrap: anywhere;
  }

  .own .row {
    width: 100%;
    margin: 0;
  }

  .row:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }

  .lacks {
    font-size: 14px;
  }

  .lacks::first-letter {
    text-transform: uppercase;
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

  @keyframes appear {
    from {
      opacity: 0;
    }
  }

  @media (max-width: 760px) {
    h2 {
      font-size: 28px;
    }
  }

  @media (max-width: 380px) {
    .kinds button {
      padding: 0 8px;
      font-size: 13px;
    }
  }
</style>

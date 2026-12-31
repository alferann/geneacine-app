<script lang="ts">
  import { tick } from 'svelte'
  import { fullName } from '../ancestry'
  import { cssOf } from '../colours'
  import Icon from '../Icon.svelte'
  import { countTrips, ofBranch, sayBranch, sayFurthest, tintOf, type Line, type Migrations } from './migrations'
  import { many } from './places'

  /** What the lines of the map say, and which branch is in colour. */
  interface Props {
    /** Null until they come. */
    found: Migrations | null
    problem: string | null
    /** Those of the chosen years. */
    lines: Line[]
    branch: number | null
    /** How many trips the map hides under a badge. */
    folded: number
    /** How many lines are too many for the map. */
    undrawn: number
    /** "au XVIIIe siècle"; nothing when all years are. */
    years: string
    /** Whether the panel of all the trips is open. */
    open: boolean
    onretry: () => Promise<void>
    onbranch: (id: string | null) => void
    onopen: () => void
  }
  let { found, problem, lines, branch, folded, undrawn, years, open, onretry, onbranch, onopen }: Props = $props()

  let details = $state<HTMLButtonElement>()
  let retry = $state<HTMLButtonElement>()
  export function focus() {
    ;(details ?? retry)?.focus()
  }

  async function again() {
    await onretry()
    await tick()
    // What was pressed is gone.
    if (document.activeElement === document.body) focus()
  }

  const own = $derived(countTrips(ofBranch(lines, branch)))
  const chosen = $derived(found?.branches.find(({ at }) => at === branch))
</script>

<div class="trips">
  {#if found}
    <div class="first">
      <p role="status"><strong>{own ? many(own, 'trajet') : 'Aucun trajet connu'}</strong> {years}</p>
      <button class="all" aria-expanded={open} bind:this={details} onclick={onopen}>Détails <Icon name="right" /></button>
    </div>
    {#if found.branches.length}
      <div class="branches" role="group" aria-label="Branche">
        <button aria-pressed={branch === null} onclick={() => onbranch(null)}>Toutes</button>
        {#each found.branches as { at, person } (at)}
          {const one = $derived(found.people[person])}
          <button aria-pressed={branch === at} onclick={() => onbranch(branch === at ? null : one.id)}>
            <i style:background={cssOf(tintOf(at))}></i><span>{fullName(one)}</span>
          </button>
        {/each}
      </div>
    {/if}
    {#if undrawn}<p>Trop de lignes pour la carte : {undrawn} parmi les moins suivies n’y sont pas.</p>{/if}
    {#if folded}<p>{folded > 1 ? `${folded} sont cachés` : 'Un est caché'} sous une pastille : agrandissez la carte.</p>{/if}
    {#if chosen}<p>{sayBranch(chosen)} <span class="furthest">{sayFurthest(chosen, found)}</span></p>{/if}
    <ul aria-label="Légende">
      <li><i class="line"></i> d’une génération à l’autre</li>
      <li><i class="line life"></i> dans une vie</li>
      <li><i class="cut">?</i> trace perdue</li>
    </ul>
  {:else if problem}
    <p role="alert">Trajets : {problem} <button bind:this={retry} onclick={again}>Réessayer</button></p>
  {:else}
    <p role="status">Chargement des trajets…</p>
  {/if}
</div>

<style>
  .trips {
    display: grid;
    min-width: 0;
    flex: 1 1 100%;
    gap: 4px;
    white-space: normal;
  }

  .first {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
  }

  p {
    margin: 0;
    overflow-wrap: anywhere;
  }

  strong {
    color: var(--ink);
    font-weight: 500;
  }

  button {
    display: inline-flex;
    height: 36px;
    padding: 0 12px;
    flex: none;
    align-items: center;
    gap: 7px;
    border: 0;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 45%);
    color: var(--ink);
  }

  button:hover {
    background: var(--surface-active);
  }

  .all {
    padding-right: 7px;
    gap: 2px;
  }

  .branches,
  ul {
    display: flex;
    margin: 0;
    padding: 0;
    flex-wrap: wrap;
    gap: 4px 6px;
    list-style: none;
  }

  .branches button {
    max-width: 210px;
    white-space: nowrap;
  }

  .branches span {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .branches button[aria-pressed='true'] {
    background: var(--ink);
    color: var(--surface);
  }

  .branches i {
    width: 11px;
    height: 11px;
    flex: none;
    border-radius: 50%;
    box-shadow: 0 0 0 1.5px var(--surface);
  }

  ul {
    gap: 2px 16px;
  }

  li {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .line {
    width: 22px;
    border-top: 2.5px solid var(--pin);
  }

  .life {
    border-top-style: dotted;
  }

  /* As on the badges of the map. */
  .cut {
    display: grid;
    width: 16px;
    height: 16px;
    place-items: center;
    border: 1.5px dashed var(--alert);
    border-radius: 50%;
    color: var(--alert);
    font-size: 10px;
    font-style: normal;
    font-weight: 600;
  }

  /* One line that a finger moves: the map needs the room. */
  :global(.tight) .branches {
    margin: 0 -14px;
    padding: 2px 14px;
    flex-wrap: nowrap;
    overflow-x: auto;
    scrollbar-width: none;
  }

  :global(.tight) ul {
    margin-right: -14px;
    flex-wrap: nowrap;
    gap: 12px;
    overflow-x: auto;
    scrollbar-width: none;
    white-space: nowrap;
  }

  /* The panel says it too. */
  :global(.narrow) .furthest {
    display: none;
  }

  /* A phone lying down: only what can be pressed. */
  @media (max-height: 520px) {
    .branches {
      flex-wrap: nowrap;
      overflow-x: auto;
      scrollbar-width: none;
    }

    ul,
    .first ~ p {
      display: none;
    }
  }
</style>

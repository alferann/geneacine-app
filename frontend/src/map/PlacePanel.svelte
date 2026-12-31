<script lang="ts">
  import { tick, untrack } from 'svelte'
  import type { Route } from '../address'
  import { fullName } from '../ancestry'
  import type { Document } from '../gallery/library'
  import Icon from '../Icon.svelte'
  import { periodName } from '../period'
  import Documents from '../person/Documents.svelte'
  import { eventName } from '../person/known'
  import Linked from '../person/Linked.svelte'
  import PersonRow from '../person/PersonRow.svelte'
  import ProofTag from '../person/ProofTag.svelte'
  import {
    chosen,
    groupsOf,
    isLocated,
    many,
    neighbours,
    otherNames,
    shortName,
    today,
    whatTheyDid,
    whereabouts,
    whoWasThere,
    type Atlas,
    type Happening,
    type Spot,
  } from './places'

  interface Props {
    id: string
    atlas: Atlas
    /** Every place, with what is known of it in the chosen years. */
    spots: Spot[]
    route: Route
    /** Its own, of the chosen years: null until they are there, or when `unlisted`. */
    documents: Document[] | null
    /** How many of them the years leave out for want of a date. */
    undated: number
    unlisted: boolean
    /** Under the panel of a person: it waits there. */
    behind: boolean
    /** Whether the map can be shown. */
    drawable: boolean
    onretry: () => void
    onopen: (id: string) => void
    onperson: (id: string) => void
    ondocument: (id: string) => void
    onchange: (route: Partial<Route>) => void
    /** Where it is on the map, from the list. */
    onmap: () => void
    onclose: () => void
    /** How much of the page is under it, from the right edge. */
    hidden: number
  }
  let {
    id, atlas, spots, route, documents, undated, unlisted, behind, drawable,
    onretry, onopen, onperson, ondocument, onchange, onmap, onclose, hidden = $bindable(),
  }: Props = $props()

  let tab = $state(0)
  /** Once the name is out of sight, the bar says it. */
  let scrolled = $state(false)
  let panel: HTMLElement
  let wide = $state(0)
  let screen = $state(0)
  $effect(() => {
    // Measured where the style puts it, whenever one of the two changes.
    if (wide && screen) hidden = screen - panel.offsetLeft
  })
  $effect(() => {
    void id
    panel.scrollTo(0, 0)
    scrolled = false
    if (!untrack(() => behind)) focus()
  })

  export function focus() {
    panel.focus({ preventScroll: true })
  }

  const spot = $derived(spots.find(({ place }) => place.id === id))
  const people = $derived(spot ? whoWasThere(atlas, spot.events) : [])
  const leads = $derived(spot ? whoWasThere(atlas, spot.leads) : [])
  const names = $derived(spot ? otherNames(spot.place) : [])
  const active = $derived(chosen(spots, route))
  const near = $derived(spot ? neighbours(active.includes(spot) ? active : [...active, spot], id) : [])
  const period = $derived(periodName(route))
  const tabs = $derived([
    ['Personnes', people.length],
    ['Événements', spot?.events.length ?? 0],
    ['Documents', documents?.length ?? null],
  ] as const)

  function turn(event: KeyboardEvent) {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    if (!by) return
    event.preventDefault()
    tab = (tab + by + tabs.length) % tabs.length
    ;(event.currentTarget as HTMLElement).querySelectorAll('button')[tab].focus()
  }

  function chooseTab(index: number) {
    tab = index
    // The new tab starts at its beginning.
    if (scrolled) tick().then(() => panel.querySelector('.tabs + *')?.scrollIntoView())
  }

  async function allYears() {
    onchange({ since: null, until: null })
    // This button goes away.
    await tick()
    focus()
  }
</script>

{#snippet rows(some: typeof people)}
  <ul class="rows">
    {#each some as one (one.person.id)}
      <li><PersonRow person={one.person} detail={whatTheyDid(one)} onopen={onperson} /></li>
    {/each}
  </ul>
{/snippet}

{#snippet events(some: Happening[])}
  <ol>
    {#each some as event (event.id)}
      <li>
        <p class="when">{event.date || 'Date inconnue'}</p>
        <h4>{eventName(event.type)} <ProofTag proof={event.proof} /></h4>
        {#if event.description}<p><Linked text={event.description} /></p>{/if}
        {#each groupsOf(atlas, event) as [label, some]}
          <p>
            {label}{#each some as one, i}{i ? ', ' : ''}<button onclick={() => onperson(one.id)}>{fullName(one)}</button
              >{/each}
          </p>
        {/each}
      </li>
    {/each}
  </ol>
{/snippet}

<svelte:window bind:innerWidth={screen} />

<div
  class="panel"
  role="dialog"
  aria-labelledby="place-name"
  tabindex="-1"
  inert={behind}
  bind:this={panel}
  bind:offsetWidth={wide}
  onscroll={() => (scrolled = panel.scrollTop > 80)}
>
  <div class="bar">
    {#if spot && scrolled}<span class="name" aria-hidden="true">{shortName(spot.place)}</span>{/if}
    <button class="round" aria-label="Fermer" onclick={onclose}><Icon name="close" /></button>
  </div>

  {#if !spot}
    <h2 id="place-name">Ce lieu n’est pas dans l’arbre.</h2>
  {:else}
    <h2 id="place-name">{shortName(spot.place)}</h2>
    {#if whereabouts(spot.place)}<p class="soft">{whereabouts(spot.place)}</p>{/if}
    {#if today(spot.place)}<p class="soft">Aujourd’hui : {today(spot.place)}</p>{/if}
    {#if names.length}<p class="soft">Aussi nommé : {names.join(', ')}</p>{/if}
    {#if !isLocated(spot)}
      <p class="vague">Pas sur la carte : l’arbre ne dit pas où c’est.</p>
    {:else if spot.place.approximate}
      <p class="vague">
        Emplacement approximatif{spot.place.wide ? ' : c’est toute une région ou un pays, montré par un seul point' : ''}.
      </p>
    {/if}
    {#if near.length}
      <p class="soft near">
        Au même endroit :
        {#each near as { place }, i (place.id)}{i ? ', ' : ''}<button onclick={() => onopen(place.id)}>{shortName(place)}</button>{/each}
      </p>
    {/if}
    {#if period}
      <p class="period">
        <span>
          Seulement {period}{#if spot.undated}, sans compter {many(spot.undated, 'événement')} sans date précise{/if}.
        </span>
        <button onclick={allYears}>Toutes les années</button>
      </p>
    {/if}
    {#if route.view === 'list' && drawable && isLocated(spot)}
      <button class="show" onclick={onmap}><Icon name="place" /> Voir sur la carte</button>
    {/if}

    <!-- svelte-ignore a11y_interactive_supports_focus (its tabs have it) -->
    <div class="tabs" role="tablist" onkeydown={turn}>
      {#each tabs as [name, count], i (name)}
        <button
          role="tab"
          id="place-tab-{i}"
          aria-selected={tab === i}
          aria-controls="place-content"
          tabindex={tab === i ? 0 : -1}
          onclick={() => chooseTab(i)}>{name}{#if count !== null}&nbsp;<small>{count}</small>{/if}</button
        >
      {/each}
    </div>

    <div class="content" id="place-content" role="tabpanel" aria-labelledby="place-tab-{tab}">
      {#if tab === 0}
        {#if people.length}{@render rows(people)}{:else}<p class="soft">Personne n’y est rattaché{period && ' sur ces années'}.</p>{/if}
      {:else if tab === 1}
        {#if spot.events.length}{@render events(spot.events)}{:else}<p class="soft">Aucun événement{period && ' sur ces années'}.</p>{/if}
      {:else if documents}
        {#if undated}<p class="soft">Sans compter {many(undated, 'document')} sans date précise.</p>{/if}
        {#if documents.length}
          <Documents {documents} {ondocument} />
          <button class="show" onclick={() => onchange({ view: 'gallery', place: id })}>
            <Icon name="document" /> Les voir dans la galerie
          </button>
        {:else}<p class="soft">Aucun document{period && ' sur ces années'}.</p>{/if}
      {:else if unlisted}
        <p>Les documents n’ont pas pu être lus.</p>
        <button class="show" onclick={onretry}>Réessayer</button>
      {:else}<p class="soft" role="status">Chargement…</p>{/if}

      {#if tab < 2 && spot.leads.length}
        <section aria-labelledby="place-leads">
          <h3 id="place-leads">Pistes</h3>
          <p class="soft">Rien ne dit encore que c’est vrai : elles ne sont pas comptées.</p>
          {#if tab === 0}{@render rows(leads)}{:else}{@render events(spot.leads)}{/if}
        </section>
      {/if}
    </div>
  {/if}
</div>

<style>
  /* Where the panel of a person opens too. */
  .panel {
    position: fixed;
    z-index: 1;
    inset: 16px 16px 16px auto;
    width: min(576px, 50vw);
    padding: 0 28px 28px;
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

  @keyframes appear {
    from {
      opacity: 0;
      transform: translateX(12px);
    }
  }

  .bar {
    position: sticky;
    z-index: 3;
    top: 0;
    display: flex;
    height: 64px;
    margin-right: -10px;
    align-items: center;
    gap: 12px;
    background: var(--surface);
  }

  .name {
    overflow: hidden;
    font: 400 21px/1.3 var(--serif);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .round {
    display: grid;
    width: 40px;
    height: 40px;
    margin-left: auto;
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

  h2 {
    margin: 0 0 6px;
    font: 400 36px/1.12 var(--serif);
    letter-spacing: -0.02em;
    overflow-wrap: anywhere;
  }

  p {
    margin: 2px 0;
    overflow-wrap: anywhere;
  }

  .soft,
  .when {
    color: var(--ink-soft);
    font-size: 14px;
  }

  .vague {
    width: fit-content;
    margin: 10px 0 0;
    padding: 5px 14px;
    border: 1px dashed color-mix(in srgb, var(--ink-soft), transparent 40%);
    border-radius: 16px;
    color: var(--ink-soft);
    font-size: 13px;
  }

  .period {
    display: flex;
    flex-wrap: wrap;
    margin: 12px 0 0;
    padding: 8px 8px 8px 16px;
    align-items: center;
    justify-content: space-between;
    gap: 8px 12px;
    border-radius: 20px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 45%);
    font-size: 13.5px;
  }

  .period button {
    min-height: 36px;
    padding: 0 14px;
    flex: none;
    border: 0;
    border-radius: 999px;
    background: var(--surface);
  }

  .show {
    display: flex;
    width: 100%;
    height: 44px;
    margin-top: 16px;
    align-items: center;
    justify-content: center;
    gap: 10px;
    border: 0;
    border-radius: 999px;
    background: var(--ink);
    color: var(--surface);
    font-size: 14px;
  }

  .tabs {
    position: sticky;
    z-index: 2;
    top: 64px;
    display: grid;
    margin-top: 20px;
    padding: 4px;
    grid-template-columns: repeat(3, minmax(0, auto));
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 65%);
    /* What scrolls does not show between the bar and the tabs. */
    box-shadow: 0 -8px 0 8px var(--surface);
  }

  .tabs button {
    min-width: 0;
    height: 36px;
    padding: 0 6px;
    overflow: hidden;
    border: 0;
    border-radius: 999px;
    background: none;
    color: var(--ink-soft);
    font-size: 14px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .tabs button[aria-selected='true'] {
    background: var(--tab);
    box-shadow: var(--shadow-tab);
    color: var(--ink);
  }

  .tabs small {
    font-size: 12px;
    font-variant-numeric: tabular-nums;
  }

  .content {
    padding-top: 18px;
    scroll-margin-top: 108px;
  }

  h3 {
    margin: 28px 0 4px;
    font: 400 23px/1.2 var(--serif);
  }

  h4 {
    margin: 2px 0;
    font-size: 15px;
    font-weight: 600;
  }

  h4 > :global(span) {
    margin-left: 4px;
  }

  ul,
  ol,
  .content > :global(ul) {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .rows {
    margin: 0 -10px;
  }

  li {
    /* Out of the panel, it costs nothing: a parish can have thousands. */
    content-visibility: auto;
    contain-intrinsic-height: auto 64px;
  }

  ol li {
    padding: 12px 0;
    border-top: 1px solid color-mix(in srgb, var(--surface), var(--ink) 9%);
  }

  ol li:first-child {
    border-top: 0;
  }

  /* High enough for a finger. */
  p:not(.period) > button {
    min-height: 32px;
    padding: 0;
    border: 0;
    background: none;
    text-align: left;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }

  @media (prefers-reduced-motion: reduce) {
    .panel {
      animation: none;
    }
  }

  /* As the panel of a person. */
  @media (max-width: 760px) {
    .panel {
      inset: 0;
      width: auto;
      padding: 0 18px max(28px, env(safe-area-inset-bottom));
      border-radius: 0;
    }

    .bar {
      height: 60px;
    }

    .tabs {
      top: 60px;
    }

    h2 {
      font-size: 29px;
    }
  }

  @media (max-width: 400px) {
    .tabs button {
      padding: 0 2px;
      font-size: 13px;
    }

    .tabs small {
      font-size: 11px;
    }
  }
</style>

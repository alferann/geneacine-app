<script lang="ts">
  import { tick, untrack } from 'svelte'
  import { TRIPS } from '../address'
  import { fullName, type Person } from '../ancestry'
  import { cssOf } from '../colours'
  import Icon from '../Icon.svelte'
  import { periodName, type Period } from '../period'
  import { eventName } from '../person/known'
  import PersonRow from '../person/PersonRow.svelte'
  import ProofTag from '../person/ProofTag.svelte'
  import {
    countTrips,
    countVague,
    doubtsOf,
    gatherLines,
    isOf,
    ofBranch,
    sayBranch,
    sayCut,
    sayFurthest,
    sayInterval,
    tintOf,
    type Branch,
    type Line,
    type Migrations,
  } from './migrations'
  import { many, shortName, whereabouts } from './places'

  interface Props {
    /** The key of a line, or TRIPS. */
    trip: string
    found: Migrations
    /** Those of the chosen years. */
    lines: Line[]
    branch: number | null
    period: Period
    /** Under the panel of a person: it waits there. */
    behind: boolean
    /** Whether the map can be shown. */
    drawable: boolean
    ontrip: (key: string) => void
    onperson: (id: string) => void
    onbranch: (id: string | null) => void
    onallyears: () => void
    /** Where it is on the map, when the panel is over all of it. */
    onmap: () => void
    onclose: () => void
    /** How much of the page is under it, from the right edge. */
    hidden: number
  }
  let {
    trip, found, lines, branch, period, behind, drawable,
    ontrip, onperson, onbranch, onallyears, onmap, onclose, hidden = $bindable(),
  }: Props = $props()

  /** At once: a large tree has thousands. */
  const MOST = 60

  let panel: HTMLElement
  let wide = $state(0)
  let screen = $state(0)
  let most = $state(MOST)
  $effect(() => {
    // Measured where the style puts it, whenever one of the two changes.
    if (wide && screen) hidden = screen - panel.offsetLeft
  })
  $effect(() => {
    void trip
    most = MOST
    panel.scrollTo(0, 0)
    if (!untrack(() => behind)) focus()
  })

  export function focus() {
    panel.focus({ preventScroll: true })
  }

  const all = $derived(gatherLines(found, { since: null, until: null }))
  const line = $derived(all.find(({ key }) => key === trip))
  /** Of the line that is open, in the chosen years. */
  const trips = $derived(lines.find(({ key }) => key === trip)?.trips ?? [])
  const own = $derived(ofBranch(lines, branch))
  const vague = $derived(countVague(found, period, branch))
  const years = $derived(periodName(period))
  const shown = $derived(found.branches.filter(({ at }) => branch === null || at === branch))
  /** Each person once, though a hole has several sides. */
  const cuts = $derived.by(() => {
    const once = new Map(found.cuts.filter((cut) => isOf(cut, branch)).reverse().map((cut) => [cut.person, cut]))
    return branch === null ? [] : [...once.values()].sort((a, b) => a.generation - b.generation || Number(a.before) - Number(b.before))
  })

  /** The button may go away: the keys go on where the list did. */
  async function more(event: MouseEvent) {
    const list = (event.currentTarget as HTMLElement).previousElementSibling!
    const at = list.children.length
    most += 5 * MOST
    await tick()
    list.children[at]?.querySelector('button')?.focus()
  }

  async function without(change: () => void) {
    change()
    // What was pressed may be gone.
    await tick()
    if (document.activeElement === document.body) focus()
  }

  const nameOf = (at: number) => found.people[at]
  const title = ({ from, to }: Line) => `${shortName(from)} → ${shortName(to)}`
</script>

{#snippet person(one: Person)}<button class="link" onclick={() => onperson(one.id)}>{fullName(one)}</button>{/snippet}

{#snippet rest(length: number)}
  {#if length > most}<button class="more" onclick={more}>Voir {many(length - most, 'autre')}</button>{/if}
{/snippet}

{#snippet dot({ at }: Branch)}<i class="dot" style:background={cssOf(tintOf(at))}></i>{/snippet}

<svelte:window bind:innerWidth={screen} />

<div class="panel" role="dialog" aria-labelledby="trips-name" tabindex="-1" inert={behind} bind:this={panel} bind:offsetWidth={wide}>
  <div class="bar">
    {#if trip !== TRIPS}
      <button class="back" onclick={() => ontrip(TRIPS)}><Icon name="back" /> Tous les trajets</button>
    {/if}
    <button class="round" aria-label="Fermer" onclick={onclose}><Icon name="close" /></button>
  </div>

  {#if trip === TRIPS}
    <h2 id="trips-name">Trajets</h2>
    <p class="soft">Une ligne relie deux lieux connus à deux dates. Elle ne dit ni la route, ni pourquoi.</p>
  {:else if line}
    <h2 id="trips-name">{title(line)}</h2>
    <p class="soft">
      {line.life ? 'Dans une vie : deux événements de la même personne.' : 'D’une génération à l’autre : de la naissance d’un parent à celle de son enfant.'}
    </p>
    {#each [['De', line.from], ['À', line.to]] as const as [word, place]}
      <p class="soft">{word} : {place.label}{place.approximate ? ' (emplacement approximatif)' : ''}</p>
    {/each}
  {:else}
    <h2 id="trips-name">Ce trajet n’est pas dans l’arbre.</h2>
  {/if}

  {#if years && (line || trip === TRIPS)}
    <p class="period">
      <span>
        Seulement {years}{#if trip === TRIPS && vague}, sans compter {many(vague, 'trajet')} sans date précise{/if}.
      </span>
      <button onclick={() => without(onallyears)}>Toutes les années</button>
    </p>
  {/if}

  {#if line}
    {#if drawable && hidden >= screen}
      <button class="show" onclick={onmap}><Icon name="place" /> Voir sur la carte</button>
    {/if}
    {#if trips.length}
      <ol>
        {#each trips.slice(0, most) as one (one)}
          {const [start, end] = $derived([found.events[one.start], found.events[one.end]])}
          {const [child, parent] = $derived([nameOf(one.person), one.parent === undefined ? null : nameOf(one.parent)])}
          <li>
            <h3>{sayInterval(one)}</h3>
            {#each [[start, parent ?? child], [end, child]] as const as [event, who]}
              <p>
                {eventName(event.type)} : {@render person(who)}, {event.date || 'date inconnue'}, {shortName(found.places[event.place])}
                <ProofTag proof={event.proof} />
              </p>
            {/each}
            {#if parent && one.proof}
              <p>Lien enfant-parent{one.adopted ? ', par adoption' : ''} : <ProofTag proof={one.proof} /></p>
            {/if}
            {#each doubtsOf(found, one) as doubt}<p class="doubt">{doubt}</p>{/each}
            {#if found.branches.length}
              <p class="soft">
                {#each found.branches.filter(({ at }) => one.branches.includes(at)) as branch, i (branch.at)}
                  {i ? ' · ' : ''}{@render dot(branch)} Branche {fullName(nameOf(branch.person))}
                {:else}En dehors des quatre branches{/each}
              </p>
            {/if}
          </li>
        {/each}
      </ol>
      {@render rest(trips.length)}
    {:else}<p class="soft none">Aucun trajet sur ces années.</p>{/if}
  {:else if trip === TRIPS}
    <section aria-labelledby="trips-lines">
      <h3 id="trips-lines">{countTrips(own) ? many(countTrips(own), 'trajet') : 'Aucun trajet connu'}</h3>
      {#if own.length}
        <ul class="lines">
          {#each own.slice(0, most) as one (one.key)}
            <li>
              <button onclick={() => ontrip(one.key)}>
                <i class={['line', { life: one.life }]}></i>
                <span>
                  {title(one)}
                  <small>{many(one.trips.length, 'trajet')} · {one.life ? 'dans une vie' : 'd’une génération à l’autre'}</small>
                </span>
              </button>
            </li>
          {/each}
        </ul>
        {@render rest(own.length)}
      {:else if !years}
        <p class="soft">Il faut deux naissances dont le lieu est sur la carte, à deux endroits.</p>
      {/if}
    </section>

    {#if shown.length}
      <section aria-labelledby="trips-branches">
        <h3 id="trips-branches">Où la trace se perd</h3>
        <p class="soft">Sur toutes les années. Une naissance sans lieu sur la carte coupe la lignée : aucune ligne ne passe par-dessus.</p>
        {#each shown as one (one.at)}
          <div class="branch">
            <h4>{@render dot(one)} {fullName(nameOf(one.person))}</h4>
            <p>{sayBranch(one)}</p>
            {#if one.unplaced}<p>{one.unplaced} personne{one.unplaced > 1 ? 's' : ''} sur {one.people} sans lieu utilisable.</p>{/if}
            <p>{sayFurthest(one, found)}</p>
            <button class="quiet" onclick={() => without(() => onbranch(branch === null ? nameOf(one.person).id : null))}>
              {branch === null ? 'Voir cette branche' : 'Voir toutes les branches'}
            </button>
          </div>
        {/each}
        {#if cuts.length}
          <ul class="cuts">
            {#each cuts.slice(0, most) as cut (cut)}
              <li><PersonRow person={nameOf(cut.person)} detail={sayCut(cut, found)} onopen={onperson} /></li>
            {/each}
          </ul>
          {@render rest(cuts.length)}
        {/if}
      </section>
    {/if}
  {/if}
</div>

<style>
  /* Where the panel of a place opens too. */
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
    /* What the keys reach is not under the bar. */
    scroll-padding: 76px 0 12px;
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
    z-index: 2;
    top: 0;
    display: flex;
    height: 64px;
    margin: 0 -10px;
    align-items: center;
    justify-content: space-between;
    background: var(--surface);
  }

  .round {
    display: grid;
    width: 40px;
    height: 40px;
    margin-left: auto;
    padding: 0;
    place-items: center;
    border: 0;
    border-radius: 50%;
  }

  .back,
  .quiet,
  .more {
    display: inline-flex;
    height: 40px;
    padding: 0 16px;
    align-items: center;
    gap: 8px;
    border: 0;
    border-radius: 999px;
    font-size: 14px;
  }

  .round,
  .back,
  .quiet,
  .more {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }

  .round:hover,
  .back:hover,
  .quiet:hover,
  .more:hover {
    background: var(--surface-active);
  }

  h2 {
    margin: 0 0 6px;
    font: 400 32px/1.15 var(--serif);
    letter-spacing: -0.02em;
    overflow-wrap: anywhere;
  }

  h3 {
    margin: 0 0 4px;
    font: 400 22px/1.2 var(--serif);
  }

  h4 {
    margin: 0 0 2px;
    font-size: 15px;
    font-weight: 600;
  }

  p {
    margin: 3px 0;
    overflow-wrap: anywhere;
  }

  .soft,
  small {
    color: var(--ink-soft);
    font-size: 14px;
  }

  small {
    display: block;
    font-size: 13px;
  }

  .none {
    margin-top: 20px;
  }

  .doubt {
    width: fit-content;
    margin: 6px 0;
    padding: 4px 13px;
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

  section {
    margin-top: 28px;
  }

  ul,
  ol {
    margin: 12px 0;
    padding: 0;
    list-style: none;
  }

  .lines,
  .cuts {
    margin: 4px -10px;
  }

  li {
    /* Out of the panel, it costs nothing. */
    content-visibility: auto;
    contain-intrinsic-height: auto 64px;
  }

  ol li {
    padding: 14px 0;
    border-top: 1px solid color-mix(in srgb, var(--surface), var(--ink) 9%);
  }

  .lines button {
    display: flex;
    width: 100%;
    min-height: 54px;
    padding: 6px 10px;
    align-items: center;
    gap: 14px;
    border: 0;
    border-radius: 18px;
    background: none;
    text-align: left;
    overflow-wrap: anywhere;
  }

  .lines button:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }

  li button:focus-visible,
  .cuts :global(button:focus-visible) {
    outline-offset: -2px;
  }

  /* As on the map. */
  .line {
    width: 24px;
    flex: none;
    border-top: 2.5px solid var(--pin);
  }

  .life {
    border-top-style: dotted;
  }

  .dot {
    display: inline-block;
    width: 11px;
    height: 11px;
    border-radius: 50%;
  }

  .branch {
    margin: 12px 0;
    padding: 14px 18px;
    border-radius: 20px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 25%);
    font-size: 14px;
  }

  .branch .quiet {
    margin-top: 8px;
  }

  /* High enough for a finger. */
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

    h2 {
      font-size: 27px;
    }
  }
</style>

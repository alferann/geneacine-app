<script lang="ts">
  import { tick } from 'svelte'
  import { fullName } from '../ancestry'
  import { ApiError, loadPersonOrigins } from '../api'
  import { cssOf } from '../colours'
  import Lines from '../research/Lines.svelte'
  import {
    either,
    percent,
    sayCultures,
    sayGround,
    sayMissing,
    sayWay,
    tintsOf,
    UNKNOWN,
    weakness,
    type End,
    type KnownEnd,
    type PersonOrigins,
    type UnknownEnd,
  } from './origins'

  /** The ring of somebody, and why on touch. It lives as long as what is known of them. */
  interface Props {
    id: string
    onopen: (id: string) => void
  }
  let { id, onopen }: Props = $props()

  /** Beyond, the smallest shares are asked for. */
  const MOST = 5
  /** The ends of lines at first, then each time. */
  const FIRST = 3
  const MORE = 20

  let origins = $state.raw<PersonOrigins | null>(null)
  let problem = $state<string | null>(null)
  let chosen = $state<number | null>(null)
  let all = $state(false)
  const uid = $props.id()

  async function load() {
    problem = null
    try {
      origins = await loadPersonOrigins(id)
    } catch (error) {
      problem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  load()

  /** The shares, then what is unknown: each with where it starts on the ring, what is solid
   * first, then the rest, paler. */
  const parts = $derived.by(() => {
    if (!origins) return []
    const { shares, unknown } = origins
    const tints = tintsOf(shares).map(cssOf)
    const known = shares.map((one, i) => ({ ...one, colour: tints[i], known: one as typeof one | null }))
    const rest = { name: 'inconnu', share: unknown.share, solid: 0, colour: cssOf(UNKNOWN), known: null }
    let start = 0
    return [...known, ...(unknown.share ? [rest] : [])].map((one) => {
      const arcs = one.known
        ? [
            { kind: 'solid', from: start, long: one.solid },
            { kind: 'weak', from: start + one.solid, long: one.share - one.solid },
          ]
        : [{ kind: 'unknown', from: start, long: one.share }]
      const part = { ...one, start, arcs: arcs.filter(({ long }) => long > 1e-9) }
      start += one.share
      return part
    })
  })
  /** Said once when it is true of all of them. */
  const weak = $derived(!!origins?.shares.length && origins.shares.every((one) => weakness(one) === 'fragile'))
  const shown = $derived(all || parts.length <= MOST + 1 ? parts : parts.filter((one, i) => i < MOST || !one.known))
  const reason = $derived(chosen === null ? null : parts[chosen])
  const sources = $derived(new Set(reason?.known?.ends.flatMap((one) => one.sources)))

  const choose = (at: number) => (chosen = chosen === at ? null : at)

  let list = $state.raw<HTMLElement>()
  /** The button goes away: the first of the shares that come takes the keys. */
  async function showAll() {
    all = true
    await tick()
    list!.children[MOST].querySelector('button')!.focus()
  }
</script>

{#snippet end(one: End, said: string)}
  {const person = $derived(origins!.people[one.person])}
  {const way = $derived(sayWay(origins!.people, one))}
  <div class="end">
    <button onclick={() => onopen(person.id)}>{fullName(person)}</button>
    <span>{percent(one.share)}</span>
  </div>
  {#if one.place || one.date}<small>{[one.place, one.date].filter(Boolean).join(' · ')}</small>{/if}
  <p>{said}</p>
  {#if way}<small>{way}</small>{/if}
{/snippet}
{#snippet knownEnd(one: KnownEnd)}{@render end(one, sayGround(origins!.people, one))}{/snippet}
{#snippet unknownEnd(one: UnknownEnd)}{@render end(one, sayMissing(one))}{/snippet}

<section aria-label="Origines">
  {#if origins}
    <div class="shares">
      <!-- Each part has its button beside, for the keys and for those who do not see it. -->
      <svg viewBox="0 0 40 40" aria-hidden="true">
        {#each parts as { arcs, colour }, i}
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
          <g class={{ chosen: chosen === i }} style:--own={colour} onclick={() => choose(i)}>
            {#each arcs as { kind, from, long }}
              <circle class={kind} cx="20" cy="20" r="15" pathLength="1" stroke-dasharray="{long} 1" stroke-dashoffset={-from} />
            {/each}
          </g>
        {/each}
        {#if parts.length > 1}
          {#each parts as { start }}
            <line x1="20" y1="8.5" x2="20" y2="1.5" transform="rotate({start * 360} 20 20)" />
          {/each}
        {/if}
      </svg>
      <ul bind:this={list}>
        {#each shown as part}
          {const at = $derived(parts.indexOf(part))}
          {const more = $derived([part.known && either(part.known.possible), !weak && part.known && weakness(part)].filter(Boolean).join(' · '))}
          <li>
            <button class="share" aria-expanded={chosen === at} aria-controls="{uid}-why" onclick={() => choose(at)}>
              <i class={{ unknown: !part.known }} style:--own={part.colour}></i>
              <span>{part.name} <strong>{percent(part.share)}</strong>{#if more}{' '}<small>{more}</small>{/if}</span>
            </button>
          </li>
        {/each}
        {#if shown.length < parts.length}
          <li><button class="share" onclick={showAll}>{parts.length - shown.length} autres</button></li>
        {/if}
      </ul>
    </div>
    <div id="{uid}-why">
      {#if reason}
        <div class="why">
          <h4>
            {reason.known ? reason.name : 'Inconnu'}{reason.known && !reason.known.vague && reason.known.country !== reason.name ? ` (${reason.known.country})` : ''},
            {percent(reason.share)}
          </h4>
          {#if reason.known}
            {#if reason.known.vague}<p>Seul le pays est connu, pas la région.</p>{/if}
            {#each sayCultures(reason.known) as said}<p>{said}</p>{/each}
            <p class="soft">Les lignées s’arrêtent à ces naissances :</p>
            {#key reason}<Lines lines={reason.known.ends} row={knownEnd} most={FIRST} more={MORE} />{/key}
          {:else}
            <p class="soft">Les lignées s’arrêtent ici, et voici ce qui manque :</p>
            {#key reason}<Lines lines={origins.unknown.ends} row={unknownEnd} most={FIRST} more={MORE} />{/key}
          {/if}
          {#if sources.size}<p class="soft">Sources : {[...sources].join(' ; ')}.</p>{/if}
        </div>
      {/if}
    </div>
    {#if origins.moved && origins.born}
      <p class="note">Naissance ailleurs que dans ces régions : {origins.born.name}.</p>
    {/if}
    <p class="note">
      Origines estimées{weak ? ', encore fragiles,' : ''} d’après les lieux de naissance : des cultures, pas de la génétique.
      {#if origins.adopted}Une adoption y est suivie.{/if}
      {#if !origins.named}Les noms des régions manquent sur le serveur : elles sont écrites comme les lieux les disent.{/if}
    </p>
  {:else if problem}
    <p class="problem" role="alert">Origines : {problem} <button onclick={load}>Réessayer</button></p>
  {:else}
    <p class="slow" role="status">Chargement des origines…</p>
  {/if}
</section>

<style>
  /* As high as it most often is, so that what follows does not jump. */
  section {
    min-height: 124px;
    margin-bottom: 22px;
  }

  .shares {
    display: flex;
    align-items: center;
    gap: 18px;
  }

  svg {
    width: 84px;
    flex: none;
    fill: none;
  }

  g {
    stroke: var(--own);
    cursor: pointer;
  }

  circle {
    stroke: inherit;
    stroke-width: 5;
    transform: rotate(-90deg);
    transform-origin: center;
  }

  .chosen circle {
    stroke-width: 7;
  }

  .weak {
    opacity: 0.6;
  }

  .unknown {
    stroke: var(--surface-active);
    stroke-width: 2.5;
  }

  line {
    stroke: var(--surface);
    stroke-width: 0.8;
    pointer-events: none;
  }

  ul {
    display: flex;
    min-width: 0;
    flex-wrap: wrap;
    gap: 2px 4px;
  }

  button {
    border: 0;
    background: none;
  }

  .share {
    display: flex;
    min-height: 36px;
    padding: 4px 12px 4px 10px;
    align-items: center;
    gap: 9px;
    border-radius: 18px;
    font-size: 14px;
    line-height: 1.3;
    text-align: left;
    overflow-wrap: anywhere;
  }

  .share:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }

  .share[aria-expanded='true'] {
    background: var(--surface-active);
  }

  .share strong {
    font-weight: 500;
    white-space: nowrap;
  }

  i {
    width: 11px;
    height: 11px;
    flex: none;
    border-radius: 50%;
    background: var(--own);
  }

  i.unknown {
    border: 1.5px dashed var(--ink-soft);
  }

  /* The dark colours are made to be under a text: alone on the panel, they need more light. */
  :global([data-theme='dark']) :is(g, i) {
    --alone: oklch(from var(--own) calc(l + 0.22) c h);
    stroke: var(--alone);
    background: var(--alone);
  }

  small,
  .soft,
  .note {
    color: var(--ink-soft);
    font-size: 13px;
  }

  .share[aria-expanded='true'] small {
    color: var(--ink);
  }

  .why {
    margin-top: 12px;
    padding: 14px 18px;
    border-radius: 18px;
    background: color-mix(in srgb, var(--surface), var(--lift) 45%);
    font-size: 14px;
  }

  h4 {
    margin: 0 0 4px;
    font: 400 18px/1.25 var(--serif);
  }

  .end {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
  }

  .end span {
    flex: none;
    font-variant-numeric: tabular-nums;
  }

  .end button,
  .problem button {
    min-height: 32px;
    padding: 0;
    text-align: left;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
    overflow-wrap: anywhere;
  }

  .end ~ small {
    display: block;
  }

  .note {
    margin-top: 8px;
  }

  .problem {
    color: var(--alert);
  }

  .problem button {
    min-height: 44px;
    padding: 0 8px;
    color: var(--ink);
  }

  .slow {
    color: var(--ink-soft);
    animation: appear 200ms 500ms backwards;
  }

  @keyframes appear {
    from {
      opacity: 0;
    }
  }

  @media (max-width: 760px) {
    .shares {
      gap: 12px;
    }

    svg {
      width: 72px;
    }

    .end button {
      min-height: 44px;
    }
  }
</style>

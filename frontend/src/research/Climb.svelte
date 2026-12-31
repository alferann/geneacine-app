<script lang="ts">
  import { tick } from 'svelte'
  import { fullName, type Person } from '../ancestry'
  import Icon from '../Icon.svelte'
  import { count } from '../news/words'
  import {
    durationOf,
    generationName,
    kindName,
    MARKS,
    progressOf,
    sortMet,
    STATES,
    turnIn,
    whyStill,
    type Climbing,
    type Met,
  } from './climb'
  import Lines from './Lines.svelte'
  import type { Asked, Pace } from './words'

  /** Going up from somebody, at a glance, then who was met on the way. */
  interface Props {
    /** Null until it comes, or when it did not. */
    climbing: Climbing | null
    problem: string | null
    pace: Pace
    onopen: (id: string) => void
    /** To answer this question. */
    onask: (asked: Asked) => void
    /** They are over once it is written and shown, or refused. */
    onrun: (running: boolean) => Promise<void>
    onpass: (person: Person, passed: boolean) => Promise<void>
    /** To where the searches are switched on, or to how many there are in a night. */
    onpace: (what: 'switch' | 'most') => void
    ongaps: () => void
    onretry: () => void
  }
  let { climbing, problem, pace, onopen, onask, onrun, onpass, onpace, ongaps, onretry }: Props = $props()

  const MOST = 4
  const MORE = 30

  let card: HTMLElement
  let unfolded = $state(false)
  const turn = $derived(climbing && turnIn(climbing))
  const still = $derived(climbing && whyStill(climbing))
  const { blocked, floors } = $derived(sortMet(climbing?.people ?? []))

  export function focus() {
    card.scrollIntoView({ block: 'start' })
    card.focus({ preventScroll: true })
  }

  let busy = $state(false)
  async function act(work: () => Promise<void>) {
    if (busy) return
    busy = true
    await work()
    busy = false
    await tick()
    // The button went away with the line that had it.
    if (!document.activeElement?.closest('button, input, select, summary')) card?.focus({ preventScroll: true })
  }
</script>

{#snippet name(person: Person)}
  <button class="link" onclick={() => onopen(person.id)}>{fullName(person)}</button>
{/snippet}

{#snippet row({ person, generation, state, kinds, asked }: Met)}
  {const passed = $derived(state === 'passee')}
  <div class="met">
    <div>
      {@render name(person)} <small>{person.years}</small>
      <p class="soft">{#if asked || state === 'confidentielle'}{generationName(generation)}{' · '}{/if}{STATES[state]}</p>
    </div>
    {#if asked}
      <button class="pill main" aria-label="Répondre : {fullName(person)}" onclick={() => onask({ ...asked, at: '', person })}>Répondre</button>
    {/if}
    {#if state !== 'finie'}
      <!-- The same button for both: the keys stay on it. -->
      <button
        class="pill quiet"
        aria-label="{passed ? 'Ne plus passer' : 'Passer cette personne'} : {fullName(person)}"
        title={passed ? 'La chercher de nouveau' : 'La laisser de côté, et continuer avec ses parents'}
        aria-disabled={busy}
        onclick={() => act(() => onpass(person, !passed))}>{passed ? 'Ne plus passer' : 'Passer'}</button
      >
    {/if}
  </div>
  {#if !passed && state !== 'confidentielle'}
    <ul class="marks" aria-label="Ce qui a été cherché">
      {#each Object.entries(kinds) as [kind, mark] (kind)}
        <li class={mark}><Icon name={MARKS[mark].icon} /> {kindName(kind)}<span class="unseen">{' : '}{MARKS[mark].said}</span></li>
      {/each}
    </ul>
  {/if}
{/snippet}

<section aria-labelledby="climb-name" tabindex="-1" bind:this={card}>
  {#if climbing}
    {const { climb } = $derived(climbing)}
    <div class="top">
      <h3 id="climb-name">Remontée {#if climb.person}depuis {@render name(climb.person)}{/if}</h3>
      {#if climb.person}
        <button
          class="pill quiet"
          aria-label={climb.running ? 'Arrêter la remontée' : 'Reprendre la remontée'}
          aria-disabled={busy}
          onclick={() => act(() => onrun(!climb.running))}
        >
          <Icon name={climb.running ? 'pause' : 'play'} /> {climb.running ? 'Arrêter' : 'Reprendre'}
        </button>
      {/if}
    </div>

    <p role="status">{still ?? ''}</p>
    {#if climb.running && climbing.why === 'finie'}
      <p class="soft">
        Pour aller plus loin : « Reprendre », dans « Déjà faites », relance une recherche dont un site n’a pas répondu.
        <button class="link" onclick={ongaps}>Voir ce qui manque encore</button>
      </p>
    {/if}
    {#if turn}
      <p>{turn.now ? 'En ce moment' : 'Ensuite'} : {@render name(turn.met.person)} <span class="soft">· {generationName(turn.met.generation)}</span></p>
    {/if}
    {#if climb.person}
      {#if climbing.ancestors}
        <span class="track" aria-hidden="true"><i style:width="{(100 * climbing.finished) / (climbing.ancestors + 1)}%"></i></span>
      {/if}
      <p class="soft">{progressOf(climbing)}</p>
      {#if climb.running && !pace.running}
        <p class="off">
          Les recherches sont à l’arrêt : rien n’avance.
          <button class="link" onclick={() => onpace('switch')}>Les allumer</button>
        </p>
      {/if}
      {#if climb.running && climbing.left}
        <p class="soft">
          À {count(pace.most, 'recherche', 'recherches')} par nuit au plus, comptez {durationOf(climbing.left, pace.most)}, et davantage à chaque parent trouvé.
          <button class="link" aria-label="Changer le nombre de recherches par nuit" onclick={() => onpace('most')}>Changer</button>
        </p>
      {/if}

      {#if blocked.length}
        <h4>Ce qui la bloque</h4>
        <Lines lines={blocked} most={2} more={MORE} {row} />
      {/if}
      {#if floors.length}
        <details bind:open={unfolded}>
          <summary>Voir chaque personne, acte par acte</summary>
          {#if unfolded}
            <ul class="marks legend" aria-label="Légende">
              {#each Object.entries(MARKS) as [mark, { icon, said }] (mark)}<li class={mark}><Icon name={icon} /> {said}</li>{/each}
            </ul>
            {#each floors as floor (floor[0].generation)}
              <h4>{generationName(floor[0].generation)}</h4>
              <Lines lines={floor} most={MOST} more={MORE} {row} />
            {/each}
            {#if climbing.people.length < climbing.met}
              <p class="soft">Les {climbing.people.length} premières sur {climbing.met.toLocaleString('fr-FR')} : d’abord ce qui reste à faire.</p>
            {/if}
          {/if}
        </details>
      {/if}
    {/if}
  {:else}
    <h3 id="climb-name">Remontée</h3>
    {#if !problem}<p class="slow" role="status">Chargement…</p>{/if}
  {/if}
  {#if problem}
    <p class="problem" role="alert">{problem} <button class="pill quiet" onclick={onretry}>Réessayer</button></p>
  {/if}
</section>

<style>
  section {
    margin: 18px -12px 0;
    padding: 16px 18px 12px;
    border-radius: 20px;
    background: color-mix(in srgb, var(--surface), var(--grandparent-2) 25%);
    scroll-margin-top: 76px;
  }

  .top,
  .met {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }

  /* The buttons go under a name that would have no room left. */
  h3,
  .met > div {
    min-width: 0;
    flex: 1 1 150px;
  }

  /* Over the tint of the card, whatever the panel around it says. */
  section .quiet.quiet {
    background: var(--surface);
  }

  section h3 {
    margin: 0;
    font: 400 22px/1.2 var(--serif);
    letter-spacing: -0.01em;
    overflow-wrap: anywhere;
  }

  h4 {
    margin: 14px 0 0;
    font-size: 14px;
    font-weight: 600;
  }

  h4::first-letter {
    text-transform: uppercase;
  }

  p {
    margin: 4px 0;
    overflow-wrap: anywhere;
  }

  .soft,
  small {
    color: var(--ink-soft);
    font-size: 13px;
  }

  .met .soft {
    margin: 0;
  }

  .met .pill {
    padding: 0 14px;
    font-size: 13px;
  }

  .track {
    display: block;
    height: 5px;
    margin: 10px 0 0;
    border-radius: 999px;
    background: var(--surface-active);
  }

  .track i {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: var(--pin);
  }

  .marks {
    display: flex;
    margin: 4px 0 0;
    padding: 0;
    flex-wrap: wrap;
    gap: 2px 12px;
    list-style: none;
    font-size: 13px;
  }

  .marks li {
    position: relative;
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }

  .marks :global(svg) {
    width: 14px;
    height: 14px;
  }

  .legend {
    margin-top: 6px;
    padding: 8px 12px;
    border-radius: 14px;
    background: var(--surface);
  }

  .rien,
  .a_chercher {
    color: var(--ink-soft);
  }

  .a_refaire {
    color: color-mix(in srgb, var(--ink), var(--alert) 70%);
  }

  .problem {
    color: var(--alert);
  }

  .problem .pill {
    color: var(--ink);
  }

  .off {
    font-weight: 500;
  }

  summary {
    padding: 10px 0;
    font-size: 14px;
    cursor: pointer;
  }

  .link {
    min-height: 32px;
    padding: 0;
    border: 0;
    background: none;
    font: inherit;
    letter-spacing: inherit;
    text-align: left;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
    overflow-wrap: anywhere;
  }

  .slow {
    animation: appear 200ms 500ms backwards;
  }

  @keyframes appear {
    from {
      opacity: 0;
    }
  }
</style>

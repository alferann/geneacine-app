<script lang="ts">
  import { tick } from 'svelte'
  import { fullName } from '../ancestry'
  import Icon from '../Icon.svelte'
  import { count } from '../news/words'
  import FactCard from './FactCard.svelte'
  import Seek from '../research/Seek.svelte'
  import type { Research } from '../research/words'
  import { sayStatus, whoLeft, type Spot } from '../viewer/reading'
  import { sayKin, sayPath, sayPieces, saySorting, worthOf, type FunFact, type FunFacts, type Mark, type Tied, type Unsaid } from './facts'
  import Shelf from './Shelf.svelte'

  /** All the remarkable facts, over the controls of the fan: the list says what the bubbles do. */
  interface Props {
    found: FunFacts | null
    problem: string | null
    /** In the order of the bubbles, the hidden ones too. */
    facts: Tied[]
    /** The facts whose cell is in sight. */
    sighted: string[]
    /** No room around the fan: one bubble at a time, here. */
    single: boolean
    /** Whose fact is being said or shown here. */
    pointed: number[]
    /** Null as long as the searches are not known. */
    research: Research | null
    onsearch: () => void
    onresearch: () => void
    /** Moves the fan to them, clear of what hides its bottom: on which side of it they then are. */
    onshow: (fact: Tied, below: number) => Promise<'left' | 'right' | null>
    onmark: (id: string, state: Mark | null) => Promise<string | null>
    onretry: () => void
    onperson: (id: string) => void
    ondocument: (id: string, at?: Spot) => void
  }
  let { found, problem, facts, sighted, single, pointed = $bindable(), research, onsearch, onresearch, onshow, onmark, onretry, onperson, ondocument }: Props = $props()

  let open = $state(false)
  /** The one that is said in full: the list, without it. */
  let told = $state<string | null>(null)
  let fromList = $state(false)
  let onleft = $state(false)
  let shelf = $state<Shelf>()
  /** The bubble at the bottom, on a phone. */
  let at = $state<string | null>(null)

  const visible = $derived(facts.filter(({ state }) => state !== 'cachee'))
  const inView = $derived(new Set(sighted))
  const here = $derived(visible.filter(({ id }) => inView.has(id)))
  const place = $derived(Math.max(0, here.findIndex(({ id }) => id === at)))
  const shown = $derived(single ? here[place] : undefined)
  /** Gone from the tree: the list takes its place. */
  const fact = $derived(open ? (found?.facts.find(({ id }) => id === told) ?? null) : null)
  const [ordered, hidden] = $derived.by(() => {
    const known = new Map(found?.facts.map((one) => [one.id, one]))
    const all = facts.map(({ id }) => known.get(id)!)
    return [all.filter(({ state }) => state !== 'cachee'), all.filter(({ state }) => state === 'cachee')]
  })
  $effect(() => {
    pointed = (fact ? facts.find(({ id }) => id === fact.id) : shown)?.people ?? []
  })

  /** In full, beside its cell. `list` when it was chosen there. */
  export async function tell(id: string, list = false) {
    told = id
    fromList = list
    open = true
    at = id
    const tied = facts.find((one) => one.id === id)
    if (!tied) return
    await tick()
    shelf?.focus()
    // The card has just taken the place of the list: it is measured now.
    onleft = (await onshow(tied, single && shelf ? shelf.measure() + 48 : 0)) === 'right'
  }

  /** The bubble is on the fan, or here. */
  const back = () => (told && !fromList ? document.querySelector<HTMLElement>(`[data-fact="${CSS.escape(told)}"]`) : null)

  function toggle() {
    open = !open
    told = null
  }

  function turn(by: number) {
    at = here[(place + by + here.length) % here.length].id
  }

  function goTo(work: () => void) {
    open = false
    work()
  }

  async function toList() {
    const left = told
    told = null
    await tick()
    document.querySelector<HTMLElement>(`[data-line="${CSS.escape(left ?? '')}"]`)?.focus()
  }

  const nameOf = (one: FunFact) => fullName(found!.people[one.person])
</script>

{#if shown}
  <!-- Said again when another takes its place. -->
  <div class="one" aria-live="polite">
    <button class="turn" aria-label="Fait précédent" disabled={here.length < 2} onclick={() => turn(-1)}><Icon name="left" /></button>
    <button class="bubble" data-fact={shown.id} onclick={() => tell(shown.id)}>
      <span>{shown.title}</span>
      <small>{[shown.name, shown.worth, shown.state === 'gardee' && 'gardé'].filter(Boolean).join(' · ')}</small>
    </button>
    <button class="turn" aria-label="Fait suivant" disabled={here.length < 2} onclick={() => turn(1)}><Icon name="right" /></button>
  </div>
{/if}
<div class="line">
  {#if problem}
    <p role="alert" class="problem">{problem}</p>
    <button class="retry" onclick={onretry}>Réessayer</button>
  {:else}
    <p>
      <span role="status">
        {#if !found}
          Chargement…
        {:else if visible.length}
          <strong>{count(visible.length, 'fait marquant', 'faits marquants')}</strong>
        {:else}
          Aucun fait marquant {hidden.length ? 'à montrer' : 'pour l’instant : il faut des dates et des liens probables ou prouvés'}
        {/if}
      </span>{#if visible.length && here.length < visible.length}, {here.length || 'aucun'} dans cette partie{/if}
    </p>
  {/if}
  {#if facts.length || found?.aside.length || found?.questions.length || found?.kin?.lost || found?.kin?.searched || found?.sorting?.waiting || found?.sorting?.failed || found?.sorting?.common.length || found?.sorting?.silent.length}
    <Shelf
      bind:this={shelf}
      label="Tout lire"
      title={fact ? sayPieces(fact.title) : 'Les faits marquants'}
      why={fact ? undefined : 'Ce qui est rare parmi ces ancêtres, d’après l’arbre et les documents lus. Toucher un fait le montre dans l’éventail.'}
      bind:open
      ontoggle={toggle}
      {back}
      beside={fact !== null}
      onleft={fact !== null && onleft && !single}
    >
      {#if fact && found}
        {#key fact.id}
          <FactCard
            {fact}
            {found}
            onlist={toList}
            onmark={(state) => onmark(fact.id, state)}
            onperson={(id) => goTo(() => onperson(id))}
            ondocument={(id, at) => goTo(() => ondocument(id, at))}
          />
        {/key}
      {:else if found}
        {#snippet lines(some: FunFact[])}
          <ol>
            {#each some as one (one.id)}
              <li>
                <button class="link" data-line={one.id} onclick={() => tell(one.id, true)}>
                  {sayPieces(one.title)}
                  <small>{[nameOf(one), worthOf(one, found), one.state === 'gardee' && 'gardé'].filter(Boolean).join(' · ')}</small>
                </button>
                <p>{[...one.said.map(sayPieces), one.read && sayStatus(one.read.status), one.path && sayPath(one.path, found.people)].filter(Boolean).join(' ')}</p>
              </li>
            {/each}
          </ol>
        {/snippet}
        {#snippet unsaid(some: Unsaid[])}
          <ol>
            {#each some as { title, people, others }}
              <li>
                <p><strong>{sayPieces(title)}</strong></p>
                {#each people as at (at)}
                  {const { id } = $derived(found.people[at])}
                  <button class="source" onclick={() => goTo(() => onperson(id))}>{fullName(found.people[at])}</button>{' '}
                {/each}
                {#if others}<small>et {count(others, 'autre ancêtre', 'autres ancêtres')}</small>{/if}
              </li>
            {/each}
          </ol>
        {/snippet}
        {@render lines(ordered)}
        {#if sayKin(found)}<p class="kin">{sayKin(found)}</p>{/if}
        {#if saySorting(found)}<p class="kin">{saySorting(found)}</p>{/if}
        {#if found.questions.length}
          <details>
            <summary>{count(found.questions.length, 'question à poser', 'questions à poser')} aux recherches</summary>
            <p>Rien ne le dit encore, et rien n’est cherché sans vous.</p>
            <ol>
              {#each found.questions as { person, title, why, question } (`${person} ${question}`)}
                {const { id } = $derived(found.people[person])}
                {const name = $derived(fullName(found.people[person]))}
                <li class="question">
                  <div>
                    <button class="link" onclick={() => goTo(() => onperson(id))}>{name}</button>
                    <p><strong>{title}</strong> {sayPieces(why)}</p>
                  </div>
                  <Seek {question} person={id} name="{title} {name}" {research} {onsearch} onresearch={() => goTo(onresearch)} />
                </li>
              {/each}
            </ol>
          </details>
        {/if}
        {#if hidden.length}
          <details>
            <summary>{count(hidden.length, 'fait caché', 'faits cachés')}</summary>
            {@render lines(hidden)}
          </details>
        {/if}
        {#if found.sorting?.common.length}
          <details>
            <summary>{count(found.sorting.common.length, 'texte jugé courant par l’IA', 'textes jugés courants par l’IA')}, sans bulle</summary>
            {@render unsaid(found.sorting.common)}
          </details>
        {/if}
        {#if found.sorting?.silent.length}
          <details>
            <summary>{count(found.sorting.silent.length, 'texte que l’IA ne triera pas', 'textes que l’IA ne triera pas')}, sans bulle</summary>
            <p>Un texte qui peut parler d’une personne confidentielle ou en vie n’est jamais envoyé. Ceux-ci n’ont pas été triés, et la liste de mots n’y a rien vu de marquant : elle peut se tromper.</p>
            {@render unsaid(found.sorting.silent)}
          </details>
        {/if}
        {#if found.aside.length}
          <details>
            <summary>{count(found.aside.length, 'fait des documents sans bulle', 'faits des documents sans bulle')}, et pourquoi</summary>
            <ol>
              {#each found.aside as one}
                {const { id, title } = $derived(found.documents[one.document])}
                <li>
                  <p><strong>{one.what || 'Un fait, sans dire lequel'}</strong></p>
                  <p>{whoLeft(one)}{one.why ? ` : ${one.why}` : ', sans dire pourquoi.'}</p>
                  <button class="source" onclick={() => goTo(() => ondocument(id, one))}>{title}, page {one.page}</button>
                </li>
              {/each}
            </ol>
          </details>
        {/if}
      {/if}
    </Shelf>
  {/if}
</div>

<style>
  button {
    border: 0;
    background: none;
  }

  .line {
    display: contents;
  }

  /* The button at the end of the line. */
  :global(.tight) .line p {
    flex: 1;
  }

  p {
    margin: 0;
  }

  strong {
    color: var(--ink);
    font-weight: 500;
  }

  small {
    color: var(--ink-soft);
    font-size: 13px;
  }

  small {
    display: block;
  }

  .problem {
    color: var(--alert);
  }

  .retry {
    min-height: 36px;
    padding: 0 14px;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 70%);
    color: var(--ink);
  }

  .one {
    display: flex;
    flex: 1 1 100%;
    align-items: center;
    gap: 4px;
    color: var(--ink);
    white-space: normal;
  }

  .turn {
    display: grid;
    width: 44px;
    height: 44px;
    margin: 0 -8px;
    padding: 0;
    flex: none;
    place-items: center;
    border-radius: 50%;
  }

  .turn:disabled {
    visibility: hidden;
  }

  .bubble {
    min-width: 0;
    /* Three lines and the name: the fan does not move from one fact to the next. */
    min-height: 92px;
    flex: 1;
    border-radius: 14px;
    text-align: center;
    overflow-wrap: anywhere;
  }

  /* All of it is said where it opens. */
  .bubble span {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 3;
    line-clamp: 3;
    font: 400 18px/22px var(--serif);
  }

  /* On a phone lying down, all of it on one line. */
  @media (max-height: 500px) {
    .one {
      flex-basis: 200px;
    }

    .bubble {
      min-height: 72px;
    }

    .bubble span {
      -webkit-line-clamp: 2;
      line-clamp: 2;
    }
  }

  ol {
    margin: 6px 0 0;
    padding: 0;
    list-style: none;
  }

  li {
    padding: 8px 0;
  }

  li + li {
    border-top: 1px solid var(--surface-active);
  }

  .link {
    display: block;
    width: calc(100% + 20px);
    min-height: 44px;
    margin: 0 -10px;
    padding: 4px 10px;
    border-radius: 14px;
    font: 400 18px/1.25 var(--serif);
    text-align: left;
    overflow-wrap: anywhere;
  }

  .link small {
    font-family: var(--sans);
  }

  .link:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 55%);
  }

  li p {
    overflow-wrap: anywhere;
  }

  .kin {
    padding: 10px 0;
    border-top: 1px solid var(--surface-active);
  }

  .question {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0 10px;
  }

  .question div {
    flex: 1 0 0;
  }

  :global(.tight) .question div {
    flex-basis: 100%;
  }

  .source {
    min-height: 44px;
    margin-right: 10px;
    padding: 0;
    color: var(--ink-soft);
    text-align: left;
    text-decoration: underline;
    text-underline-offset: 4px;
    overflow-wrap: anywhere;
  }

  summary {
    min-height: 44px;
    padding: 10px 0;
    color: var(--ink-soft);
    cursor: pointer;
  }
</style>

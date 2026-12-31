<script lang="ts">
  import { fullName } from '../ancestry'
  import Icon from '../Icon.svelte'
  import { eventName } from '../person/known'
  import Linked from '../person/Linked.svelte'
  import ProofTag from '../person/ProofTag.svelte'
  import Evidence from '../time/Evidence.svelte'
  import { glue } from '../time/chronology'
  import Pieces from '../time/Pieces.svelte'
  import { READERS, sayDoubt, sayStatus, type Spot } from '../viewer/reading'
  import type { FunFact, FunFacts, Mark } from './facts'

  /** A remarkable fact, in two sentences, and all that it rests on. */
  interface Props {
    fact: FunFact
    found: FunFacts
    onlist: () => void
    /** Why it could not be written, or null. */
    onmark: (state: Mark | null) => Promise<string | null>
    onperson: (id: string) => void
    ondocument: (id: string, at?: Spot) => void
  }
  let { fact, found, onlist, onmark, onperson, ondocument }: Props = $props()

  const named = $derived({ people: found.people, places: [] })
  const doubt = $derived(fact.doubt === null ? null : found.doubts[fact.doubt])
  const nameOf = (one: number) => fullName(found.people[one])
  const MOST = 12

  let writing = false
  let answer = $state<{ said: string; refused: boolean }>({ said: '', refused: false })
  async function mark(state: Mark, said: string) {
    if (writing) return
    writing = true
    const undone = fact.state === state
    const problem = await onmark(undone ? null : state)
    answer = problem ? { said: problem, refused: true } : { said: undone ? '' : said, refused: false }
    writing = false
  }
</script>

{#each fact.said as pieces, i (i)}
  <p class="told"><Pieces {pieces} found={named} {onperson} onplace={() => {}} /></p>
{/each}

{#if fact.read}
  {#if sayStatus(fact.read.status)}<p class="told">{sayStatus(fact.read.status)}</p>{/if}
  <p class="worth">Lu par {READERS[fact.read.model]}, une IA, à vérifier sur l’image. Ce n’est pas une preuve, et l’arbre n’en est pas changé.</p>
{/if}
{#if fact.proof}
  <p class="worth"><ProofTag proof={fact.proof} /> {fact.path || fact.events.length + fact.links.length > 1 ? 'Ce que vaut le plus faible de ses appuis.' : ''}</p>
{/if}
{#if doubt}<p class="doubt"><Pieces pieces={doubt.pieces} found={named} {onperson} onplace={() => {}} /></p>{/if}

<div class="actions">
  <button aria-pressed={fact.state === 'gardee'} onclick={() => mark('gardee', 'Gardé : sa bulle passe avant les autres.')}>
    <Icon name="check" /> Garder
  </button>
  <button aria-pressed={fact.state === 'cachee'} onclick={() => mark('cachee', 'Caché : il reste dans « Tout lire ».')}>
    <Icon name="close" /> Cacher
  </button>
  <button onclick={onlist}><Icon name="list" /> Tous les faits</button>
</div>
<p class={['answer', { refused: answer.refused }]} role="status">{answer.said}</p>

{#if fact.path}
  {const { steps, known, published } = $derived(fact.path)}
  {#snippet source({ title, page, address, passage }: typeof known.source)}
    <p class="evidence">{title}, {page}{glue(` : « ${passage} »`)} <Linked text={address} /></p>
  {/snippet}
  <h3>Le chemin, maillon par maillon</h3>
  <ol>
    {#each steps as step, i (i)}
      <li>
        <p>
          {#if step.as}{step.as === 'parent' ? 'son parent' : 'son enfant'} :{/if}
          {#if step.person !== null}
            {const { id } = $derived(found.people[step.person])}
            <button class="link" onclick={() => onperson(id)}>{nameOf(step.person)}</button>
          {:else}
            <strong>{step.name}</strong>, hors de l’arbre
          {/if}
          {#if step.as}<ProofTag proof={step.proof} />{/if}
        </p>
        {#if step.source}{@render source(step.source)}{/if}
      </li>
    {/each}
  </ol>
  <h3>Qui est {known.name}</h3>
  <p>{known.for} <ProofTag proof={known.proof} /></p>
  {@render source(known.source)}
  {#if published}<p class="worth">D’après une généalogie publiée, et non d’après les actes : probable au mieux.</p>{/if}
{:else}
  <h3>D’où cela vient</h3>
{/if}
<ul>
  {#if fact.read}
    {const { document, page, reading, line, doubts } = $derived(fact.read)}
    {const { id, title } = $derived(found.documents[document])}
    <li>
      <p><strong>{title}</strong>, page {page}</p>
      {#each doubts as doubt}<p class="doubt">Lecture incertaine : {sayDoubt(doubt)}.</p>{/each}
      <div class="actions"><button onclick={() => ondocument(id, { reading, line })}><Icon name="reading" /> Voir la ligne sur l’image</button></div>
    </li>
  {/if}
  {#each fact.events as at (at)}
    {const event = $derived(found.events[at])}
    <li>
      <p>
        <strong>{eventName(event.type)}</strong>{#if event.people.length}{' : '}{event.people.map(nameOf).join(', ')}{/if}{#if event.date}, {event.date}{/if}{#if event.place}, {event.place}{/if}
        <ProofTag proof={event.proof} />
      </p>
      <div class="evidence"><Evidence {event} {found} {ondocument} /></div>
    </li>
  {/each}
  {#each fact.links.slice(0, MOST) as { child, parent, proof } (`${child} ${parent}`)}
    <li><p>Le lien entre l’enfant, {nameOf(child)}, et le parent, {nameOf(parent)} <ProofTag {proof} /></p></li>
  {/each}
  {#if fact.links.length > MOST}
    <li>Et {fact.links.length - MOST} autres liens entre parents et enfants, {fact.proof === 'probable' ? 'au moins probables' : fact.proof === 'connu' ? 'prouvés ou connus de vous' : 'prouvés'}.</li>
  {/if}
</ul>

<style>
  p {
    margin: 0;
    overflow-wrap: anywhere;
  }

  .told {
    font: 400 17px/1.5 var(--serif);
  }

  .told + .told {
    margin-top: 4px;
  }

  .link,
  .told :global(.link),
  .doubt :global(.link) {
    display: inline;
    padding: 0;
    border: 0;
    background: none;
    text-align: left;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, var(--ink-soft), transparent 50%);
    text-underline-offset: 3px;
  }

  .worth {
    margin-top: 10px;
  }

  .worth,
  .doubt,
  .evidence,
  .answer {
    color: var(--ink-soft);
    font-size: 13px;
  }

  .doubt {
    margin-top: 6px;
  }

  .evidence :global(ul) {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  h3 {
    margin: 14px 0 0;
    font: 500 14px/1.4 var(--sans);
  }

  ul,
  ol {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    padding: 7px 0;
  }

  li + li {
    border-top: 1px solid var(--surface-active);
  }

  strong {
    font-weight: 500;
  }

  .actions {
    display: flex;
    margin-top: 10px;
    flex-wrap: wrap;
    gap: 8px;
  }

  .actions button {
    display: inline-flex;
    min-height: 44px;
    padding: 0 14px;
    align-items: center;
    gap: 8px;
    border: 0;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 70%);
    color: var(--ink);
  }

  .actions button:hover {
    background: var(--surface-active);
  }

  .actions button[aria-pressed='true'] {
    background: var(--ink);
    color: var(--surface);
  }

  .answer:not(:empty) {
    margin: 8px 0 4px;
  }

  .refused {
    color: var(--alert);
  }
</style>

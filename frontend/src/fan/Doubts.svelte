<script lang="ts">
  import type { Person } from '../ancestry'
  import Seek from '../research/Seek.svelte'
  import type { Research } from '../research/words'
  import { doubtName, questionOf, weightOf, type Doubt } from './doubts'
  import Shelf from './Shelf.svelte'

  /** The links to prove first, over the controls of the fan. */
  interface Props {
    people: Person[]
    /** The heaviest first. */
    doubts: Doubt[]
    /** Whom they cut from their ancestors, null for the user. */
    centre: string | null
    /** Null as long as the searches are not known. */
    research: Research | null
    onshow: (doubt: Doubt) => void
    /** Something was added to the searches. */
    onsearch: () => void
    /** To see them. */
    onresearch: () => void
  }
  let { people, doubts, centre, research, onshow, onsearch, onresearch }: Props = $props()

  let open = $state(false)

  const rows = $derived(
    doubts.map((doubt) => ({ doubt, id: people[doubt.child].id, question: questionOf(people, doubt), name: doubtName(people, doubt) })),
  )

  /** Before the list goes: what comes next takes the keys. */
  function goTo(work: () => void) {
    open = false
    work()
  }
</script>

<Shelf
  label="Où chercher d’abord ?"
  title="Où chercher d’abord ?"
  why="{doubts.length > 1 ? 'Les liens douteux' : 'Le lien douteux'} qui {centre === null ? 'vous ' : ''}{doubts.length > 1 ? 'coupent' : 'coupe'} {centre ?? ''} du plus d’ancêtres. Toucher un lien le montre dans l’éventail."
  bind:open
  ontoggle={() => (open = !open)}
>
  <ol>
    {#each rows as row (`${row.id} ${row.question}`)}
      <li>
        <button class="link" onclick={() => goTo(() => onshow(row.doubt))}>
          {row.name}
          <small>{weightOf(row.doubt)}</small>
        </button>
        <Seek question={row.question} person={row.id} other={people[row.doubt.person].id} name={row.name} {research} {onsearch} onresearch={() => goTo(onresearch)} />
      </li>
    {/each}
  </ol>
</Shelf>

<style>
  button {
    border: 0;
    background: none;
  }

  ol {
    margin: 6px 0 0;
    padding: 0;
    list-style: none;
  }

  li {
    display: flex;
    padding: 6px 0;
    flex-wrap: wrap;
    align-items: center;
    gap: 0 10px;
  }

  li + li {
    border-top: 1px solid var(--surface-active);
  }

  .link {
    min-height: 44px;
    margin-left: -10px;
    padding: 6px 10px;
    flex: 1 0 0;
    border-radius: 14px;
    text-align: left;
    overflow-wrap: anywhere;
  }

  .link:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 55%);
  }

  small {
    display: block;
    color: var(--ink-soft);
    font-size: 13px;
  }

  /* No room beside the names. */
  :global(.tight) .link {
    flex-basis: 100%;
  }
</style>

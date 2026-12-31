<script lang="ts">
  import type { Snippet } from 'svelte'
  import { eventName } from '../person/known'
  import { glue, type Piece } from './chronology'

  interface Props {
    pieces: Piece[]
    found: Record<'people' | 'places', { id: string }[]>
    onperson: (id: string) => void
    onplace: (id: string) => void
    /** What stays beside the last word. */
    children?: Snippet
  }
  let { pieces: given, found, onperson, onplace, children }: Props = $props()
  const pieces = $derived(given.map((one) => (typeof one === 'string' ? glue(one) : one)))

  /** The last word, or the last name and its full stop. */
  const [start, end] = $derived.by((): [Piece[], Piece[]] => {
    const last = pieces.at(-1)
    if (typeof last !== 'string') return [pieces, []]
    const cut = last.lastIndexOf(' ') + 1
    if (!cut) return [pieces.slice(0, -2), pieces.slice(-2)]
    return [[...pieces.slice(0, -1), last.slice(0, cut)], [last.slice(cut)]]
  })
</script>

<!-- On one line: a space would be read in the sentence. -->
{#snippet written(some: Piece[])}{#each some as piece}{#if typeof piece === 'string'}{piece}{:else if 'person' in piece}<button
        class="link"
        onclick={() => onperson(found.people[piece.person].id)}>{piece.text}</button
      >{:else if 'place' in piece}<button class="link" onclick={() => onplace(found.places[piece.place].id)}>{piece.text}</button
      >{:else}<bdi>{'said' in piece ? piece.said : eventName(piece.type)}</bdi>{/if}{/each}{/snippet}

{@render written(start)}<span class="end">{@render written(end)}{@render children?.()}</span>

<style>
  .end {
    white-space: nowrap;
  }

  .end > :global(:is(button, bdi)) {
    max-width: 100%;
    white-space: normal;
  }
</style>

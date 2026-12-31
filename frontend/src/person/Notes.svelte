<script lang="ts">
  import { aboutWhat, NOTE_TYPES, say, type About, type Note } from './known'
  import Linked from './Linked.svelte'

  interface Props {
    /** What each is about, unless they are all about the same thing. */
    notes: (Omit<Note, 'about'> & { about?: About[] })[]
    heading?: 'h3' | 'h4'
  }
  let { notes, heading = 'h3' }: Props = $props()

  /** A note longer than this starts folded. */
  const LONG = 700
  let unfolded = $state<number[]>([])
</script>

{#each notes as note, i}
  {const folded = $derived(note.text.length > LONG && !unfolded.includes(i))}
  <section>
    <svelte:element this={heading}>{say(NOTE_TYPES, note.type, 'Note')}</svelte:element>
    {#if note.about || note.private}
      <p class="for">
        {[note.about && `Sur : ${aboutWhat(note.about)}`, note.private && 'confidentielle'].filter(Boolean).join(' · ')}
      </p>
    {/if}
    <div class={['text', note.preformatted && 'laid', folded && 'folded']}><Linked text={note.text} /></div>
    {#if folded}
      <button class="more" onclick={() => unfolded.push(i)}>Lire la suite</button>
    {/if}
  </section>
{:else}
  <p class="nothing">Aucune note.</p>
{/each}

<style>
  section {
    padding-bottom: 20px;
    border-bottom: 1px solid var(--surface-active);
  }

  section:last-child {
    border: 0;
  }

  .for {
    color: var(--ink-soft);
    font-size: 14px;
  }

  .text {
    margin-top: 10px;
    white-space: pre-line;
    overflow-wrap: anywhere;
  }

  .laid {
    white-space: pre-wrap;
  }

  .folded {
    max-height: 15em;
    overflow: hidden;
    mask-image: linear-gradient(#000 70%, transparent);
  }

  .more {
    margin-top: 8px;
    padding: 8px 16px;
    border: 0;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 60%);
    font-size: 14px;
  }
</style>

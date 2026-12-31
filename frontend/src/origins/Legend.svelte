<script lang="ts">
  import { cssOf, type Entry } from '../colours'

  /** What the colours of the ancestors say. */
  interface Props {
    /** Null until they come. */
    entries: Entry[] | null
    label: string
    note: string
    /** Whether some ribbons are those of parents that nobody knows. */
    unknown?: boolean
    problem: string | null
    onretry: () => void
  }
  let { entries, label, note, unknown = false, problem, onretry }: Props = $props()

  let box: HTMLElement

  /** The others are said by the bubble of each ancestor. */
  const MOST = 7
  const first = $derived(entries && (entries.length <= MOST + 1 ? entries : entries.slice(0, MOST)))
</script>

<div tabindex="-1" bind:this={box}>
  {#if entries && first}
    <ul aria-label={label}>
      {#each first as { name, tint }}<li><i style:background={cssOf(tint)}></i>{name}</li>{/each}
      {#if first.length < entries.length}<li>et {entries.length - first.length} autres</li>{/if}
      {#if unknown}<li><i class="unknown"></i>parent inconnu</li>{/if}
    </ul>
    <p>{note}</p>
  {:else if problem}
    <p role="alert">Couleurs : {problem} <button onclick={() => {
      // It goes away at once.
      box.focus()
      onretry()
    }}>Réessayer</button></p>
  {:else}
    <p role="status">Chargement des couleurs…</p>
  {/if}
</div>

<style>
  div {
    min-width: 0;
    flex: 1 1 100%;
    white-space: normal;
  }

  ul {
    display: flex;
    margin: 0;
    padding: 0;
    flex-wrap: wrap;
    gap: 2px 14px;
    color: var(--ink);
    list-style: none;
  }

  li {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  i {
    width: 12px;
    height: 12px;
    flex: none;
    border: 1px solid color-mix(in srgb, var(--ink-soft), transparent 55%);
    border-radius: 50%;
  }

  /* As Flow.svelte draws them. */
  .unknown {
    background: repeating-linear-gradient(
      45deg,
      color-mix(in srgb, var(--origin-mixed), var(--ink) 14%) 0 1.5px,
      var(--origin-mixed) 1.5px 5px
    );
  }

  p {
    margin: 0;
  }

  /* Always as high, whatever the colours: the ribbons of the flow never move. */
  :global(.still) div {
    height: 44px;
  }

  :global(.still) ul {
    flex-wrap: nowrap;
    overflow-x: auto;
    scrollbar-width: none;
    white-space: nowrap;
  }

  :global(.still) p {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  /* All of it, with its button. */
  :global(.still) p[role='alert'] {
    overflow: visible;
    line-height: 1.2;
    white-space: normal;
  }

  /* One line, that a finger moves: the fan needs the room. */
  :global(.tight) ul {
    margin-right: -14px;
    padding-right: 14px;
    flex-wrap: nowrap;
    overflow-x: auto;
    scrollbar-width: none;
    white-space: nowrap;
  }

  button {
    min-height: 44px;
    padding: 0 8px;
    border: 0;
    background: none;
    text-decoration: underline;
    text-underline-offset: 3px;
  }
</style>

<script lang="ts" generics="T">
  import { tick, type Snippet } from 'svelte'
  import { count } from '../news/words'

  /** The first lines of a list, and a button for the others. */
  interface Props {
    lines: T[]
    row: Snippet<[T]>
    /** How many at first, then how many more each time. */
    most: number
    more?: number
    /** How many there are, when the last ones did not come. */
    all?: number
  }
  let { lines, row, most, more = Infinity, all = lines.length }: Props = $props()

  let added = $state(0)
  // One more line rather than a button that shows only one.
  const first = $derived(lines.length <= most + added + 1 ? lines.length : most + added)
  let list: HTMLElement

  /** The button goes away or moves: the first of the lines that come takes the keys. */
  async function showMore() {
    const at = first
    added += more
    await tick()
    const line = list.children[at] as HTMLElement
    ;(line.querySelector<HTMLElement>('button') ?? line).focus()
  }
</script>

<ul bind:this={list}>
  {#each lines.slice(0, first) as line}<li tabindex="-1">{@render row(line)}</li>{/each}
</ul>
{#if first < lines.length}
  <button class="more" onclick={showMore}>
    Voir {count(Math.min(more, lines.length - first), 'autre', 'autres')}{#if lines.length - first > more}{' '}sur {(lines.length - first).toLocaleString('fr-FR')}{/if}
  </button>
{:else if all > lines.length}
  <p>et {count(all - lines.length, 'autre', 'autres')}.</p>
{/if}

<style>
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    padding: 7px 0;
    overflow-wrap: anywhere;
  }

  p {
    color: var(--ink-soft);
  }

  .more {
    min-height: 44px;
    margin-top: 6px;
    padding: 0 16px;
    border: 0;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
    font-size: 14px;
  }

  .more:hover {
    background: var(--surface-active);
  }
</style>

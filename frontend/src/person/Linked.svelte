<script lang="ts">
  import { findLinks } from './known'

  /** A text of the tree: never read as HTML, only its web addresses become links. */
  let { text }: { text: string } = $props()
</script>

{#each findLinks(text) as piece}{#if piece.href}<a href={piece.href} target="_blank" rel="noreferrer">{piece.text}</a
    >{:else}{piece.text}{/if}{/each}

<style>
  a {
    color: inherit;
    /* Letters written from right to left beside it do not change how it reads. */
    unicode-bidi: isolate;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 50%);
    text-underline-offset: 3px;
    overflow-wrap: anywhere;
  }
</style>

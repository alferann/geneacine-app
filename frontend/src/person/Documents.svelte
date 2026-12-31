<script lang="ts">
  import Picture from '../gallery/Picture.svelte'
  import type { Titled } from './known'

  let { documents, ondocument }: { documents: Titled[]; ondocument: (id: string) => void } = $props()
</script>

<ul aria-label="Documents">
  {#each documents as document (document.id)}
    <li>
      <button data-document={document.id} onclick={() => ondocument(document.id)}>
        <span class="picture"><Picture {document} /></span>
        <span>{document.title}{#if document.missing}<small>fichier introuvable</small>{/if}</span>
      </button>
    </li>
  {/each}
</ul>

<style>
  button {
    display: flex;
    width: calc(100% + 12px);
    min-height: 56px;
    margin-left: -6px;
    padding: 4px 6px;
    align-items: center;
    gap: 14px;
    border: 0;
    border-radius: 14px;
    background: none;
    font-size: 14px;
    text-align: left;
    overflow-wrap: anywhere;
  }

  button:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }

  .picture {
    display: grid;
    width: 48px;
    height: 48px;
    flex: none;
    place-items: center;
  }

  .picture > :global(img) {
    max-height: 48px;
    border-radius: 3px;
  }

  small {
    display: block;
    color: var(--ink-soft);
    font-size: 13px;
  }
</style>

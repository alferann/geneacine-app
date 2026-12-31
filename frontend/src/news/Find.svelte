<script lang="ts">
  import Picture from '../gallery/Picture.svelte'
  import Icon from '../Icon.svelte'
  import ProofTag from '../person/ProofTag.svelte'
  import Face from '../portrait/Face.svelte'
  import { changesOf, dayOf, detailOf, proofBefore, titleOf, type Line } from './words'

  interface Props {
    line: Line
    onopen: (id: string) => void
    ondocument: (id: string) => void
    /** Without it, the line is only read. */
    onundo?: (what: string) => void
  }
  let { line, onopen, ondocument, onundo }: Props = $props()

  const title = $derived(titleOf(line))
  const before = $derived(proofBefore(line))
  /** Somebody who was cancelled has no panel any more. */
  const gone = $derived(line.cancelled !== null && line.what === 'person')
</script>

<div class={['find', { cancelled: line.cancelled }]}>
  {#if line.document}
    {const shown = $derived(line.document)}
    <button
      class="picture"
      aria-label="Voir le document : {shown.title}"
      title={shown.title}
      data-document={shown.id}
      onclick={() => ondocument(shown.id)}><Picture document={shown} /></button
    >
  {:else if line.person}
    <span class="picture"><Face person={line.person} /></span>
  {:else}
    <span class="picture"><Icon name="place" /></span>
  {/if}
  <div class="said">
    {#if line.person && !gone}
      {const id = $derived(line.person.id)}
      <button class="name" onclick={() => onopen(id)}>{title}</button>
    {:else}
      <span class="name">{title}</span>
    {/if}
    {#if line.proof && !line.cancelled}<ProofTag proof={line.proof} />{/if}
    {#if before && !line.cancelled}<small>avant : {before}</small>{/if}
    {#if line.cancelled}<span class="tag">annulé le {dayOf(line.cancelled.at)}</span>{/if}
    <p>{[detailOf(line), line.what === 'person' && line.person?.years].filter(Boolean).join(' · ')}</p>
    {#each changesOf(line) as { name, before, after }}
      <p>{name} : <del>{before}</del> <span aria-hidden="true">→</span> <ins>{after}</ins></p>
    {/each}
    {#if line.source}<p class="source">{line.source}</p>{/if}
  </div>
  {#if onundo}
    {const what = $derived(line.cancelled?.id ?? line.id)}
    <button
      class="undo"
      aria-label="{line.cancelled ? 'Rétablir' : 'Annuler'} : {title}, {detailOf(line)}"
      data-line={line.id}
      data-undo={what}
      onclick={() => onundo(what)}
    >
      {line.cancelled ? 'Rétablir' : 'Annuler'}
    </button>
  {/if}
</div>

<style>
  .find {
    --face: 44px;
    display: flex;
    padding: 9px 0;
    align-items: flex-start;
    gap: 14px;
  }

  .picture {
    display: grid;
    width: 52px;
    height: 52px;
    padding: 0;
    flex: none;
    overflow: hidden;
    place-items: center;
    border: 0;
    border-radius: 12px;
    background: none;
  }

  button.picture {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 55%);
  }

  button.picture:hover {
    background: var(--surface-active);
  }

  .picture > :global(img) {
    max-width: 44px;
    max-height: 44px;
    border-radius: 3px;
  }

  .said {
    min-width: 0;
    flex: 1;
    overflow-wrap: anywhere;
  }

  .name {
    padding: 0;
    border: 0;
    background: none;
    font-weight: 600;
    text-align: left;
  }

  button.name {
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 70%);
    text-underline-offset: 3px;
  }

  button.name:hover {
    text-decoration-color: currentColor;
  }

  .said > :global(span) {
    margin-left: 4px;
  }

  .said > .name {
    margin-left: 0;
  }

  p {
    margin: 1px 0 0;
    font-size: 14px;
  }

  .source,
  small,
  del {
    color: var(--ink-soft);
    font-size: 13px;
  }

  ins {
    text-decoration: none;
  }

  .tag {
    color: var(--ink-soft);
    font-size: 12.5px;
  }

  .cancelled .name,
  .cancelled p {
    color: var(--ink-soft);
  }

  .cancelled .name {
    font-weight: 400;
    text-decoration: line-through;
  }

  .undo {
    display: grid;
    min-width: 44px;
    height: 44px;
    margin-right: -8px;
    padding: 0 10px;
    flex: none;
    place-items: center;
    border: 0;
    border-radius: 999px;
    background: none;
    color: var(--ink-soft);
    font-size: 13px;
  }

  .undo:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 60%);
    color: var(--ink);
  }
</style>

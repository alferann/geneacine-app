<script lang="ts">
  import { dayOf, taskName } from '../news/words'
  import Linked from '../person/Linked.svelte'
  import { sayState, sayWritten, SETTLED, type Traces } from './gaps'
  import Lines from './Lines.svelte'

  /** What was tried, and what waits for the user. */
  interface Props {
    traces: Traces
    /** To see one of the searches, where it can start again. */
    onsearch?: (id: number) => void
  }
  let { traces, onsearch }: Props = $props()

  const MOST = 5
  /** A report that is longer is unfolded. */
  const SHORT = 160
  const { counts, tries, searches, waiting } = $derived(traces)
</script>

{#snippet tried(one: Traces['tries'][number])}
  <strong>{one.place}</strong> : {one.sought}
  <small>{dayOf(one.at)} · {#if one.answered}sans résultat{:else}<em>le site n’a pas répondu : à refaire</em>{/if}</small>
{/snippet}

{#snippet search(one: Traces['searches'][number])}
  {const said = $derived(one.question || 'Tout ce qui manque')}
  {#if onsearch}
    <button class="link" title="Voir dans vos recherches" onclick={() => onsearch(one.id)}>{said}</button>
  {:else}{said}{/if}
  <small>{sayState(one)}</small>
  {#if one.report.length > SHORT}
    <details>
      <summary>Voir le compte rendu</summary>
      <p class="report"><Linked text={one.report} /></p>
    </details>
  {:else if one.report}<p class="report"><Linked text={one.report} /></p>{/if}
{/snippet}

{#snippet task(one: Traces['waiting'][number])}
  <strong>{taskName(one)}</strong> : <Linked text={one.said} />
  {#if one.address}<p class="report"><Linked text={one.address} /></p>{/if}
  <small>{dayOf(one.at)}</small>
{/snippet}

{#if tries.length || counts.written || !(searches.length || waiting.length) || !traces.noted}
  <h4>Déjà tenté</h4>
  {#if counts.written}<p class="soft">{sayWritten(counts.written)}.</p>{/if}
  {#if tries.length}
    <Lines lines={tries} all={(counts.searched ?? 0) + (counts.unanswered ?? 0)} most={MOST} row={tried} />
  {:else if !counts.written}
    <p class="soft">{traces.noted ? `Il ne reste qu’${SETTLED}.` : 'Rien de noté.'}</p>
  {/if}
{/if}
{#if searches.length}
  <h4>Recherches</h4>
  <Lines lines={searches} all={counts.searches} most={MOST} row={search} />
{/if}
{#if waiting.length}
  <h4>Vous attend</h4>
  <Lines lines={waiting} all={counts.waiting} most={MOST} row={task} />
{/if}

<style>
  h4 {
    margin: 18px 0 2px;
    color: var(--ink-soft);
    font-size: 13px;
    font-weight: 400;
  }

  p {
    margin: 2px 0;
    overflow-wrap: anywhere;
  }

  strong {
    font-weight: 500;
  }

  small,
  summary,
  .soft {
    color: var(--ink-soft);
  }

  small {
    display: block;
    font-size: 13px;
  }

  summary,
  .report {
    font-size: 14px;
  }

  summary {
    padding: 6px 0;
    cursor: pointer;
  }

  .report {
    white-space: pre-line;
  }

  em {
    color: color-mix(in srgb, var(--ink), var(--alert) 70%);
    font-style: normal;
  }

  .link {
    min-height: 36px;
    padding: 0;
    border: 0;
    background: none;
    text-align: left;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }
</style>

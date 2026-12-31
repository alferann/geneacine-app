<script lang="ts">
  import { sayGaps, type PersonGaps } from '../research/gaps'
  import Lines from '../research/Lines.svelte'
  import Traces from '../research/Traces.svelte'
  import { eventName } from './known'
  import ProofTag from './ProofTag.svelte'

  /** What nobody knows yet about them, and what was tried. */
  interface Props {
    /** Null until it comes, after the rest of the panel. */
    missing: PersonGaps | null
    problem: string | null
    onretry: () => void
  }
  let { missing, problem, onretry }: Props = $props()

  const MOST = 5
  const said = $derived(missing ? sayGaps(missing.gaps) : [])
</script>

{#snippet fact({ type, date, place, proof }: PersonGaps['facts'][number])}
  {[eventName(type), date, place.split(',')[0]].filter(Boolean).join(' · ')} <ProofTag {proof} />
{/snippet}

<section class="missing" aria-labelledby="missing">
  <h3 id="missing">Ce qui manque</h3>
  {#if missing}
    {#if said.length}
      <ul>{#each said as one}<li>{one}</li>{/each}</ul>
    {:else if !missing.facts.length}
      <p class="nothing">Rien ne manque.</p>
    {/if}
    {#if missing.facts.length}
      <h4>À prouver</h4>
      <Lines lines={missing.facts} all={missing.counts.facts} most={MOST} row={fact} />
    {/if}
    <Traces traces={missing} />
  {:else if problem}
    <p class="problem" role="alert">{problem} <button onclick={onretry}>Réessayer</button></p>
  {:else}
    <p class="slow" role="status">Chargement…</p>
  {/if}
</section>

<style>
  li {
    padding: 3px 0;
  }

  li::first-letter {
    text-transform: uppercase;
  }

  h4 {
    margin: 18px 0 2px;
    color: var(--ink-soft);
    font-size: 13px;
    font-weight: 400;
  }

  .problem {
    color: var(--alert);
  }

  .problem button {
    min-height: 44px;
    padding: 0 8px;
    border: 0;
    background: none;
    color: var(--ink);
    text-decoration: underline;
    text-underline-offset: 3px;
  }

  .slow {
    color: var(--ink-soft);
    animation: appear 200ms 500ms backwards;
  }

  @keyframes appear {
    from {
      opacity: 0;
    }
  }
</style>

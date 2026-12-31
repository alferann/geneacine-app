<script lang="ts">
  import type { Snippet } from 'svelte'
  import Icon from '../Icon.svelte'
  import { periodName, type Period } from '../period'

  interface Props {
    /** The first and the last year of the tree. */
    years: [number, number]
    period: Period
    /** How many events the period leaves out only because nothing dates them. */
    undated: number
    /** While a handle moves, then once it has stopped. */
    onmove: (period: Period) => void
    onchange: (period: Period) => void
    /** How to say the years, when it is not with the first and the last. */
    name?: Snippet
  }
  let { years, period, undated, onmove, onchange, name }: Props = $props()

  let open = $state(false)
  let box: HTMLElement
  let button: HTMLButtonElement

  const [first, last] = $derived(years)
  const clamp = (year: number) => Math.min(last, Math.max(first, year))
  const since = $derived(clamp(period.since ?? first))
  const until = $derived(Math.max(since, clamp(period.until ?? last)))
  const all = $derived(period.since === null && period.until === null)
  const part = (year: number) => (last > first ? (year - first) / (last - first) : 0)

  /** The year both handles are on when one is caught: either one then goes both ways. */
  let together: number | null = null

  function move(event: Event, end: 'since' | 'until') {
    const field = event.currentTarget as HTMLInputElement
    const year = field.valueAsNumber
    if (together !== null) {
      const ends = { since: Math.min(year, together), until: Math.max(year, together) }
      field.value = `${ends[end]}`
      onmove({ since: ends.since === first ? null : ends.since, until: ends.until === last ? null : ends.until })
      return
    }
    // A handle pushed against the other one stops there.
    const kept = end === 'since' ? Math.min(year, until) : Math.max(year, since)
    if (kept !== year) field.value = `${kept}`
    // At its end, a handle leaves nothing out, not even what has no date.
    onmove({
      since: period.since,
      until: period.until,
      [end]: kept === (end === 'since' ? first : last) ? null : kept,
    })
  }

  function key(event: KeyboardEvent) {
    together = null
    if (!open || event.key !== 'Escape') return
    event.preventDefault()
    open = false
    button.focus()
  }

  function leave(event: FocusEvent) {
    // Nowhere: the mouse is pressing on something of ours.
    if (event.relatedTarget && !box.contains(event.relatedTarget as Node)) open = false
  }
</script>

<svelte:window onpointerdown={(event) => open && !box.contains(event.target as Node) && (open = false)} />

<div class="box" role="presentation" bind:this={box} onfocusout={leave} onkeydown={key}>
  <button class="pill" aria-expanded={open} bind:this={button} onclick={() => (open = !open)}>
    <span class="unseen">Période : </span>
    <span class="said">{#if all}<span class="long">Toutes les{' '}</span>années{:else if name}{@render name()}{:else}{periodName(period)}{/if}</span>
    <Icon name="chevron" />
  </button>
  {#if open}
    <div class="menu" role="group" aria-label="Période">
      <p class="chosen" aria-hidden="true"><span>{since}</span> – <span>{until}</span></p>
      <!-- Above the slider: nothing that comes or goes may move it under the pointer. -->
      <p class="undated" role="status">
        {#if undated}{undated} événement{undated > 1 ? 's' : ''} sans date précise {undated > 1 ? 'ne sont pas comptés' : 'n’est pas compté'}.{/if}
      </p>
      <div
        class="slider"
        role="presentation"
        style:--from={part(since)}
        style:--to={part(until)}
        onpointerdown={() => (together = since === until ? since : null)}
      >
        <input
          type="range"
          aria-label="De l’année"
          min={first}
          max={last}
          value={since}
          oninput={(event) => move(event, 'since')}
          {@attach (field) => field.focus()}
        />
        <input type="range" aria-label="À l’année" min={first} max={last} value={until} oninput={(event) => move(event, 'until')} />
      </div>
      <button class="all" disabled={all} onclick={() => {
        // This button cannot keep it.
        box.querySelector('input')?.focus()
        onchange({ since: null, until: null })
      }}>Toutes les années</button>
    </div>
  {/if}
</div>

<style>
  .box {
    position: relative;
    margin-left: auto;
  }

  .said {
    display: inline-block;
  }

  .pill {
    font-variant-numeric: tabular-nums;
  }

  .said::first-letter {
    text-transform: uppercase;
  }

  /* As wide as the page: from the edge of all the controls. */
  :global(.tight) .box {
    position: static;
  }

  :global(.tight) .long {
    display: none;
  }

  .menu {
    position: absolute;
    right: 0;
    bottom: calc(100% + 10px);
    display: grid;
    width: min(360px, 100vw - var(--covered) - 2 * var(--edge));
    padding: 18px 22px;
    gap: 10px;
    border-radius: 26px;
    background: var(--surface);
    box-shadow: var(--shadow-menu);
    font-size: 14px;
  }

  p {
    margin: 0;
  }

  .chosen {
    font: 400 26px/1.2 var(--serif);
    font-variant-numeric: tabular-nums;
    text-align: center;
  }

  .undated {
    min-height: 20px;
    color: var(--ink-soft);
    font-size: 13px;
    text-align: center;
  }

  .slider {
    --thumb: 26px;
    position: relative;
    height: 44px;
  }

  .slider::before,
  .slider::after {
    position: absolute;
    top: 20px;
    right: calc(var(--thumb) / 2);
    left: calc(var(--thumb) / 2);
    height: 4px;
    border-radius: 4px;
    background: var(--surface-active);
    content: '';
  }

  .slider::after {
    right: calc(var(--thumb) / 2 + (100% - var(--thumb)) * (1 - var(--to)));
    left: calc(var(--thumb) / 2 + (100% - var(--thumb)) * var(--from));
    background: var(--pin);
  }

  /* One over the other: only their handles can be caught. */
  input {
    position: absolute;
    z-index: 1;
    inset: 0;
    width: 100%;
    height: 100%;
    margin: 0;
    appearance: none;
    background: none;
    outline: none;
    pointer-events: none;
  }

  input::-webkit-slider-thumb {
    width: var(--thumb);
    height: var(--thumb);
    border: 7px solid var(--pin);
    border-radius: 50%;
    appearance: none;
    background: var(--surface);
    cursor: grab;
    pointer-events: auto;
  }

  input::-moz-range-thumb {
    box-sizing: border-box;
    width: var(--thumb);
    height: var(--thumb);
    border: 7px solid var(--pin);
    border-radius: 50%;
    background: var(--surface);
    cursor: grab;
    pointer-events: auto;
  }

  input:focus-visible::-webkit-slider-thumb {
    outline: 2px solid var(--ink);
    outline-offset: 2px;
  }

  input:focus-visible::-moz-range-thumb {
    outline: 2px solid var(--ink);
    outline-offset: 2px;
  }

  .all {
    height: 44px;
    border: 0;
    border-radius: 999px;
    background: var(--ink);
    color: var(--surface);
  }

  .all:disabled {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 55%);
    color: var(--ink-soft);
    cursor: default;
  }

  /* The room it takes goes to « Tout », beside it. */
  :global(.tighter) .pill > :global(svg) {
    display: none;
  }
</style>

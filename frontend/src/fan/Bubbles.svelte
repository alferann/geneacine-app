<script lang="ts">
  import { untrack } from 'svelte'
  import type { Attachment } from 'svelte/attachments'
  import { BUBBLE, edgeOf, inSight, keepFitting, layBubbles, onScreen, type Bubble, type Room, type Tied } from './facts'
  import type { Fan } from './layout'
  import type { View } from './view'

  /** The remarkable facts around the fan, each tied to the cell of its person by a line. */
  interface Props {
    facts: Tied[]
    fan: Fan
    view: View
    room: Room
    /** No room for them: only which ones are in sight is told. */
    hidden: boolean
    /** The facts whose cell is in sight, once the fan stops. */
    sighted: string[]
    /** Whom the bubble that is pointed at is about. */
    onpoint: (people: number[]) => void
    onopen: (id: string) => void
    /** The fan zooms under a bubble too. */
    onwheel: (event: WheelEvent) => void
  }
  let { facts, fan, view, room, hidden, sighted = $bindable(), onpoint, onopen, onwheel }: Props = $props()

  /** As the portraits: they are laid again when the fan is still. */
  const STILL = 150

  let laid = $state.raw<Bubble[]>([])
  $effect(() => {
    const [now, there, seen, around, none] = [facts, fan, view, room, hidden]
    const timer = setTimeout(() => {
      sighted = inSight(now, there, seen, around).map(({ fact }) => fact.id)
      laid = none ? [] : layBubbles(now, there, seen, around, laid)
    }, STILL)
    return () => clearTimeout(timer)
  })
  /** One that the tree does not have any more goes at once, and what it says changes at once. */
  const current = $derived.by(() => {
    if (hidden || !laid.length) return []
    const known = new Map(facts.map((one) => [one.id, one]))
    return laid.flatMap((one) => {
      const fact = known.get(one.fact.id)
      return fact && fan.places.get(fact.person)?.includes(one.place) ? [{ ...one, fact }] : []
    })
  })
  const shown = $derived(keepFitting(current, view, room).map((bubble) => ({ bubble, at: onScreen(bubble.place, view), end: edgeOf(bubble) })))

  /** A bubble can go from under the pointer, or with the keys: nothing says that it did. */
  let over = $state<string | null>(null)
  const pointed = $derived(shown.some(({ bubble }) => bubble.fact.id === over) ? over : null)
  $effect(() => onpoint(untrack(() => facts).find(({ id }) => id === pointed)?.people ?? []))

  // Svelte listens to the wheel without the right to stop the page.
  const wheel: Attachment<HTMLElement> = (element) => {
    element.addEventListener('wheel', onwheel, { passive: false })
    return () => element.removeEventListener('wheel', onwheel)
  }
</script>

<svg aria-hidden="true">
  {#each shown as { bubble, at, end } (bubble.fact.id)}
    <g transform="translate({at.x} {at.y})">
      <line class="around" x2={end.x} y2={end.y} />
      <line x2={end.x} y2={end.y} />
      <circle r="4" />
    </g>
  {/each}
</svg>
<div class="bubbles" role="group" aria-label="Fun facts" {@attach wheel}>
  {#each shown as { bubble, at } (bubble.fact.id)}
    {const { id, title, name, worth, state } = $derived(bubble.fact)}
    <button
      data-fact={id}
      style:width="{BUBBLE.width}px"
      style:height="{BUBBLE.height}px"
      style:transform="translate({at.x + bubble.dx - BUBBLE.width / 2}px, {at.y + bubble.dy - BUBBLE.height / 2}px)"
      onclick={() => onopen(id)}
      onpointerenter={() => (over = id)}
      onpointerleave={() => (over = null)}
      onfocus={() => (over = id)}
      onblur={() => (over = null)}
    >
      <span class="title">{title}</span>
      <small>{name}</small>
      {#if worth || state === 'gardee'}<small>{[state === 'gardee' && 'gardé', worth].filter(Boolean).join(' · ')}</small>{/if}
    </button>
  {/each}
</div>

<style>
  svg {
    position: fixed;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
  }

  line {
    stroke: var(--ink);
    stroke-width: 1.4;
  }

  /* It is seen on each colour of the fan. */
  .around {
    stroke: var(--surface);
    stroke-width: 4;
  }

  circle {
    fill: var(--ink);
    stroke: var(--surface);
    stroke-width: 1.6;
  }

  button {
    position: fixed;
    top: 0;
    left: 0;
    display: grid;
    padding: 9px 16px;
    align-content: center;
    grid-template-columns: 100%;
    border: 0;
    border-radius: 22px;
    background: var(--surface);
    box-shadow: var(--shadow-menu);
    text-align: left;
    animation: appear 180ms;
  }

  button:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 55%);
  }

  .title {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 3;
    line-clamp: 3;
    /* Whole pixels: no sliver of the next line. */
    font: 400 16px/20px var(--serif);
    overflow-wrap: anywhere;
  }

  small {
    overflow: hidden;
    color: var(--ink-soft);
    font-size: 12px;
    line-height: 1.35;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  @keyframes appear {
    from {
      opacity: 0;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    button {
      animation: none;
    }
  }

  @media print {
    svg,
    .bubbles {
      display: none;
    }
  }
</style>

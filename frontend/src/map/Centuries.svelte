<script lang="ts">
  import { untrack, type Snippet } from 'svelte'
  import Icon from '../Icon.svelte'
  import type { Period } from '../period'
  import { chosenCentury, stepCentury, yearsOfCentury } from './migrations'

  /** One century after the other, around the years of the map. */
  interface Props {
    /** The centuries of the first and of the last trip. */
    span: [number, number]
    period: Period
    playing: boolean
    onchange: (period: Period) => void
    children: Snippet
  }
  let { span, period, playing = $bindable(), onchange, children }: Props = $props()

  /** Long enough to look at each one. */
  const EVERY = 2500

  const before = $derived(stepCentury(period, span, -1))
  const after = $derived(stepCentury(period, span, 1))

  /** The years that it chose last: any others are the choice of the user. */
  let shown: Period | null = null

  function show(to: Period) {
    shown = to
    onchange(to)
  }

  $effect(() => {
    if (!playing) return
    const [now, next] = [period, after]
    if (!next || now.since !== shown?.since || now.until !== shown.until) {
      playing = false
      return
    }
    const timer = setTimeout(() => untrack(() => show(next)), EVERY)
    return () => clearTimeout(timer)
  })

  function play() {
    if (playing) return (playing = false)
    // From the beginning, unless the user is on the way.
    show(chosenCentury(period) !== null && after ? period : yearsOfCentury(span[0]))
    playing = true
  }

  function step(to: Period | null) {
    playing = false
    if (to) onchange(to)
  }
</script>

<div class="centuries" role="group" aria-label="Siècles">
  <button class="pill" aria-label="Siècle précédent" title="Siècle précédent" aria-disabled={!before} onclick={() => step(before)}>
    <Icon name="left" />
  </button>
  {@render children()}
  <button class="pill" aria-label="Siècle suivant" title="Siècle suivant" aria-disabled={!after} onclick={() => step(after)}>
    <Icon name="right" />
  </button>
  <button class="pill" aria-label={playing ? 'Pause' : 'Lecture'} title={playing ? 'Pause' : 'Lecture : un siècle après l’autre'} onclick={play}>
    <Icon name={playing ? 'pause' : 'play'} />
  </button>
</div>

<style>
  .centuries {
    display: flex;
    gap: 6px;
  }

  .centuries > button {
    width: 48px;
    padding: 0;
    flex: none;
    justify-content: center;
  }

  .centuries > button[aria-disabled='true'] {
    color: color-mix(in srgb, var(--ink-soft), transparent 50%);
    cursor: default;
  }

  /* The next button stays under the finger, whatever the century. */
  .centuries :global(.said) {
    min-width: 96px;
    text-align: center;
  }

  :global(.tight) .centuries {
    gap: 4px;
  }

  :global(.tight) .centuries > button {
    width: 40px;
  }

  :global(.tight) .centuries :global(.said) {
    min-width: 58px;
  }
</style>

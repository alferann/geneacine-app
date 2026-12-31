<script lang="ts">
  import Icon from '../Icon.svelte'
  import { onlyPicture, picturesOf, type Chronology, type Event } from './chronology'

  /** What an event rests on: its record opens at once, the rest is said by the one who shows the sign. */
  interface Props {
    event: Event
    found: Chronology
    /** Whether it is being said. */
    open: boolean
    onsay: () => void
    ondocument: (id: string) => void
  }
  let { event, found, open, onsay, ondocument }: Props = $props()

  const picture = $derived(onlyPicture(found, event))
  const [icon, name] = $derived.by(() => {
    if (picture) return ['document', `Ouvrir : ${picture.title}`] as const
    if (picturesOf(found, event).length) return ['document', 'Les documents'] as const
    return event.citations.length ? (['reading', 'La source'] as const) : ([null, 'Pas d’acte'] as const)
  })
</script>

<button
  class={{ none: !icon }}
  aria-label={name}
  title={name}
  aria-expanded={picture ? undefined : open}
  onclick={() => (picture ? ondocument(picture.id) : onsay())}
>
  {#if icon}<Icon name={icon} />{:else}<span aria-hidden="true">?</span>{/if}
</button>

<style>
  button {
    position: relative;
    display: inline-grid;
    width: 26px;
    height: 26px;
    padding: 0;
    place-items: center;
    border: 1px solid transparent;
    border-radius: 50%;
    background: color-mix(in srgb, var(--surface), var(--grandparent-2) 55%);
    font: 500 12px/1 var(--sans);
    vertical-align: middle;
  }

  /* A finger needs more than what is seen. */
  button::after {
    position: absolute;
    inset: -5px;
    content: '';
  }

  button :global(svg) {
    width: 14px;
    height: 14px;
  }

  .none {
    border: 1px dashed color-mix(in srgb, var(--ink-soft), transparent 30%);
    background: none;
    color: var(--ink-soft);
  }

  button:hover,
  button[aria-expanded='true'] {
    background: var(--ink);
    color: var(--surface);
  }
</style>

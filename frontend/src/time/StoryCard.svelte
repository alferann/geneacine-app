<script lang="ts">
  import { tick } from 'svelte'
  import { fullName, PROOFS } from '../ancestry'
  import Icon from '../Icon.svelte'
  import { many } from '../map/places'
  import type { Chronology, Story } from './chronology'
  import Evidence from './Evidence.svelte'
  import Pieces from './Pieces.svelte'
  import Sign from './Sign.svelte'

  /** A life, or a couple, in a few sentences: each one has the sign of what it rests on. */
  interface Props {
    story: Story
    found: Chronology
    onperson: (id: string) => void
    onplace: (id: string) => void
    ondocument: (id: string) => void
  }
  let { story, found, onperson, onplace, ondocument }: Props = $props()

  /** At once: a file can note thousands of facts in one life. */
  const MOST = 25

  /** The event whose source is being said: its number changes when the tree is corrected. */
  let said = $state<string | null>(null)
  let most = $state(MOST)
  const shown = $derived(story.sentences.slice(0, most).map(({ event, pieces }) => ({ event: found.events[event], pieces })))
  const proved = $derived(shown.find(({ event }) => event.id === said)?.event)
  const doubt = $derived(story.doubt === null ? null : found.doubts[story.doubt])

  /** The button may go away: the keys go on with what is new. */
  async function more(event: MouseEvent & { currentTarget: HTMLElement }) {
    const box = event.currentTarget.parentElement!
    const at = [...box.querySelectorAll('button')].indexOf(event.currentTarget as HTMLButtonElement)
    most *= 5
    await tick()
    box.querySelectorAll('button')[at]?.focus()
  }
</script>

<article>
  <h4>{story.people.map((one) => fullName(found.people[one])).join(' et ')}</h4>
  <p class="told">
    {#each shown as { event, pieces }, i (i)}
      <Pieces {pieces} {found} {onperson} {onplace}>
        {' '}<Sign
          {event}
          {found}
          open={said === event.id}
          onsay={() => (said = said === event.id ? null : event.id)}
          {ondocument}
        />
      </Pieces>{' '}
    {/each}
  </p>
  {#if story.sentences.length > shown.length}
    <button class="more" onclick={more}>
      Lire {many(story.sentences.length - shown.length, 'autre phrase', 'autres phrases')}
    </button>
  {/if}
  <div class="said" aria-live="polite" aria-atomic="true">
    {#if proved}{#key proved.id}<Evidence event={proved} {found} {ondocument} />{/key}{/if}
  </div>
  {#if doubt}
    <details>
      <summary>Lien {PROOFS[doubt.proof]} <Icon name="chevron" /></summary>
      <p><Pieces pieces={doubt.pieces} {found} {onperson} {onplace} /></p>
    </details>
  {/if}
</article>

<style>
  article {
    margin: 8px 0 18px 192px;
    padding: 18px 24px;
    border-radius: 24px;
    background: var(--surface);
    box-shadow: var(--shadow);
  }

  h4 {
    margin: 0 0 4px;
    font: 400 21px/1.25 var(--serif);
    letter-spacing: -0.01em;
    overflow-wrap: anywhere;
  }

  p {
    margin: 0;
    overflow-wrap: anywhere;
  }

  .told {
    font: 400 17px/1.75 var(--serif);
  }

  .said,
  details {
    color: var(--ink-soft);
    font-size: 14px;
  }

  .said:not(:empty) {
    margin-top: 10px;
    padding: 12px 16px;
    border-radius: 16px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 40%);
  }

  details {
    margin-top: 8px;
    font-size: 13px;
  }

  summary {
    display: inline-flex;
    min-height: 26px;
    padding: 2px 11px;
    align-items: center;
    gap: 4px;
    border: 1px dashed color-mix(in srgb, var(--ink-soft), transparent 40%);
    border-radius: 999px;
    cursor: pointer;
  }

  details[open] summary :global(svg) {
    transform: rotate(180deg);
  }

  details p {
    margin-top: 6px;
  }

  .more {
    min-height: 40px;
    margin-top: 8px;
    padding: 0 16px;
    border: 0;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
    font-size: 14px;
  }

  @container (max-width: 600px) {
    article {
      margin-left: 26px;
      padding: 14px 16px;
      border-radius: 20px;
    }
  }
</style>

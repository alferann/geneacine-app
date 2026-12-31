<script lang="ts">
  import { untrack } from 'svelte'
  import type { Person } from '../ancestry'
  import { ApiError, startClimb } from '../api'
  import { callOf } from './climb'
  import type { Pace } from './words'

  /** What going up from somebody will do, before it starts. */
  interface Props {
    person: Person
    /** Null as long as the searches are not known. */
    pace: Pace | null
    onstarted: () => void
    onclose: () => void
  }
  let { person, pace, onstarted, onclose }: Props = $props()

  let sending = $state(false)
  /** Whose climb is there: only a second yes replaces it. */
  let other = $state<string | null>(null)
  let refused = $state<string | null>(null)
  let gone = false
  $effect(() => () => void (gone = true))

  async function start() {
    if (sending) return
    sending = true
    refused = null
    try {
      await startClimb(person.id, other !== null)
      // They may have gone elsewhere meanwhile.
      if (!gone) onstarted()
    } catch (error) {
      const known = error instanceof ApiError
      if (known && error.status === 409) other = error.message
      else refused = known ? error.message : 'Cette page a un problème.'
    } finally {
      sending = false
    }
  }
</script>

<div class="start" role="group" aria-label="Remonter depuis cette personne" aria-describedby="climb-what" tabindex="-1" {@attach (box) => untrack(() => box.focus())}>
  <p id="climb-what">
    Les recherches réunissent d’abord tout ce qui se trouve sur {callOf(person)}, puis passent à ses parents, puis à leurs
    parents, une génération après l’autre. Chaque personne prend jusqu’à trois recherches.
    {#if pace}Vous en permettez {pace.most}&nbsp;par nuit.{/if}
    {#if pace && !pace.running}Les recherches sont à l’arrêt : rien ne partira avant que vous les allumiez.{/if}
  </p>
  {#if other}<p role="alert">{other} Ce qu’elle a trouvé reste dans l’arbre.</p>{/if}
  {#if refused}<p class="refused" role="alert">{refused}</p>{/if}
  <div>
    <button class="main" aria-disabled={sending} onclick={start}>{other ? 'Remplacer' : 'Commencer'}</button>
    <button onclick={onclose}>Annuler</button>
  </div>
</div>

<style>
  .start {
    margin-bottom: 22px;
    padding: 14px 18px;
    border-radius: 20px;
    background: color-mix(in srgb, var(--surface), var(--grandparent-2) 25%);
    font-size: 14px;
    outline: none;
  }

  p {
    margin: 0 0 10px;
    overflow-wrap: anywhere;
  }

  .refused {
    color: var(--alert);
  }

  div > div {
    display: flex;
    gap: 10px;
  }

  button {
    height: 44px;
    padding: 0 20px;
    border: 0;
    border-radius: 999px;
    background: var(--surface);
  }

  button:hover {
    background: var(--surface-active);
  }

  .main,
  .main:hover {
    background: var(--ink);
    color: var(--surface);
  }

  .main[aria-disabled='true'] {
    opacity: 0.6;
  }
</style>

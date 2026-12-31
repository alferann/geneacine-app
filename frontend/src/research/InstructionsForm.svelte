<script lang="ts">
  import { untrack } from 'svelte'
  import { ApiError, setInstructions, UNREACHABLE } from '../api'
  import type { Instructions } from './words'

  /** What the user tells all the searches, in their own words. */
  let { instructions, onchange }: { instructions: Instructions; onchange: () => Promise<void> } = $props()

  let text = $state(untrack(() => instructions.said))
  let sending = $state(false)
  let refused = $state<string | null>(null)
  let kept = $state(false)
  const uid = $props.id()

  // What is being written stays, whatever another device or the server says meanwhile.
  let known = untrack(() => instructions.said)
  $effect.pre(() => {
    const { said } = instructions
    untrack(() => {
      if (text.trim() === known) text = said
      known = said
      // It answered since: only what it refused is still true.
      if (refused === UNREACHABLE) refused = null
    })
  })

  async function keep(event: SubmitEvent) {
    event.preventDefault()
    if (sending) return
    sending = true
    refused = null
    kept = false
    const sent = text
    try {
      await setInstructions(sent)
      await onchange()
      kept = text === sent
    } catch (error) {
      refused = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    } finally {
      sending = false
    }
  }
</script>

<details>
  <summary>Mes consignes</summary>
  <form onsubmit={keep}>
    <p id="{uid}-help">
      Ce que vous savez des archives à fouiller, et comment faire. Chaque recherche les reçoit, en plus de ses règles. N’y parlez pas d’une personne
      confidentielle, même sans la nommer : « ma mère » ne serait pas reconnue.
    </p>
    <textarea
      bind:value={text}
      oninput={() => (kept = false)}
      rows="6"
      aria-label="Mes consignes"
      aria-describedby="{uid}-help{refused ? ` ${uid}-refused` : ''}"
      aria-invalid={refused !== null}
    ></textarea>
    {#if refused}<p class="refused" id="{uid}-refused" role="alert">{refused}</p>{/if}
    <button class="pill quiet" aria-disabled={sending}>Enregistrer</button>
    <span role="status">{kept ? 'Enregistré.' : ''}</span>
  </form>
</details>
{#if !instructions.told}
  <p class="refused">
    Vos consignes ne partent plus : quand elles ont été retenues, elles pouvaient désigner une personne qui ne devait pas être nommée, même par son seul
    prénom. Les recherches continuent sans elles, tant que vous ne les avez pas enregistrées de nouveau.
  </p>
{/if}

<style>
  p {
    margin: 0 0 10px;
    overflow-wrap: anywhere;
  }

  .refused {
    color: var(--alert);
  }

  summary {
    display: inline-block;
    padding: 10px 0;
    color: var(--ink-soft);
    font-size: 14px;
    cursor: pointer;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }

  form {
    padding-bottom: 6px;
    font-size: 14px;
  }

  textarea {
    display: block;
    width: 100%;
    margin-bottom: 10px;
    padding: 12px 16px;
    border: 1px solid var(--surface-active);
    border-radius: 14px;
    background: color-mix(in srgb, var(--surface), var(--lift) 45%);
    color: inherit;
    /* Smaller, a phone would zoom on it. */
    font: 400 16px/1.45 var(--sans);
    resize: vertical;
  }

  button {
    margin-right: 10px;
  }
</style>

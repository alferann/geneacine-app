<script lang="ts">
  import { tick, untrack } from 'svelte'
  import { fullName } from '../ancestry'
  import { ApiError, askLater, replyTo, UNREACHABLE } from '../api'
  import Linked from '../person/Linked.svelte'
  import type { Asked } from './words'

  /** The only question to ask now, with the three ways to answer it. */
  interface Props {
    asked: Asked | null
    onopen: (id: string) => void
    /** It was answered, or put off: another one may come. */
    onreply: (id: number) => void
  }
  let { asked, onopen, onreply }: Props = $props()

  const KEPT =
    'Votre réponse est gardée, mais elle ne partira pas : la question ou la réponse peut toucher à ce qui est confidentiel. Les recherches sauront seulement que vous avez répondu.'

  let shown = $state.raw<Asked | null>(null)
  let text = $state('')
  let sending = $state(false)
  let refused = $state<string | null>(null)
  /** What became of the last answer. */
  let done = $state<string | null>(null)
  let message = $state<HTMLElement>()
  const uid = $props.id()
  // It answered since: only what it refused is still true.
  $effect(() => {
    void asked
    if (untrack(() => refused) === UNREACHABLE) refused = null
  })

  // Another question never takes the place of the one that is being answered.
  $effect.pre(() => {
    if (!text.trim() && !sending) shown = asked
  })

  let field = $state<HTMLElement>()
  export async function focus() {
    await tick()
    field?.scrollIntoView({ block: 'center' })
    field?.focus({ preventScroll: true })
  }

  async function send(work: (id: number) => Promise<string>) {
    if (sending || !shown) return
    sending = true
    refused = done = null
    const { id } = shown
    try {
      done = await work(id)
      text = ''
      onreply(id)
    } catch (error) {
      refused = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    } finally {
      sending = false
    }
    await tick()
    message?.focus()
  }

  const reply = () => send(async (id) => ((await replyTo(id, text)) ? 'Votre réponse est enregistrée : les recherches en tiendront compte.' : KEPT))
  const ignore = () => send(async (id) => (await replyTo(id, null), 'C’est noté : les recherches continuent sans cette réponse.'))
  const putOff = () => send(async (id) => (await askLater(id), 'Cette question vous sera reposée demain.'))
</script>

{#if done}<p class="done" tabindex="-1" bind:this={message}>{done}</p>{/if}

{#if shown}
  <section class="question" aria-labelledby="{uid}-title">
    <h3 id="{uid}-title">Une question pour vous</h3>
    <p id="{uid}-said"><Linked text={shown.said} /></p>
    {#if shown.person}
      {const { person } = $derived(shown as Asked & { person: NonNullable<Asked['person']> })}
      <p>Pour <button class="link" onclick={() => onopen(person.id)}>{fullName(person)}</button></p>
    {/if}
    <form
      onsubmit={(event) => {
        event.preventDefault()
        reply()
      }}
    >
      <input
        bind:value={text}
        bind:this={field}
        aria-label="Votre réponse"
        aria-describedby="{uid}-said{refused ? ` ${uid}-refused` : ''}"
        aria-invalid={refused !== null}
        placeholder="Votre réponse…"
        autocomplete="off"
      />
      <button class="pill main" aria-disabled={sending}>Répondre</button>
    </form>
    {#if refused}<p class="refused" id="{uid}-refused" role="alert">{refused}</p>{/if}
    <div class="others">
      <button aria-disabled={sending} onclick={ignore}>Je ne sais pas</button>
      <button
        aria-label="Plus tard : reposer cette question demain"
        title="Reposer cette question demain"
        aria-disabled={sending}
        onclick={putOff}>Plus tard</button
      >
    </div>
  </section>
{/if}

<style>
  .question {
    margin: 18px -12px 0;
    padding: 16px 18px 8px;
    border-radius: 20px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }

  /* Whatever the titles and the buttons of the panel around it are. */
  section.question h3 {
    margin: 0 0 6px;
    font: 400 22px/1.2 var(--serif);
    letter-spacing: -0.01em;
  }

  p {
    margin: 2px 0;
    overflow-wrap: anywhere;
  }

  .done {
    margin: 14px 0 0;
    padding: 10px 16px;
    border-radius: 16px;
    background: color-mix(in srgb, var(--surface), var(--grandparent-2) 35%);
    font-size: 14px;
  }

  form {
    display: flex;
    margin-top: 12px;
    gap: 10px;
  }

  input {
    min-width: 0;
    height: 44px;
    padding: 0 18px;
    flex: 1;
    border: 1px solid var(--surface-active);
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--lift) 45%);
    color: inherit;
    /* Smaller, a phone would zoom on it. */
    font: 400 16px/1 var(--sans);
  }

  input::placeholder {
    color: var(--ink-soft);
  }

  .question form .main {
    height: 44px;
  }

  .refused {
    margin-top: 8px;
    color: var(--alert);
  }

  .others {
    display: flex;
    margin: 4px -10px 0;
    gap: 8px;
  }

  .others button {
    min-height: 44px;
    padding: 0 14px;
    border: 0;
    border-radius: 999px;
    background: none;
    font-size: 14px;
  }

  .others button:hover {
    background: var(--surface-active);
  }

  .link {
    min-height: 32px;
    padding: 0;
    border: 0;
    background: none;
    text-align: left;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }
</style>

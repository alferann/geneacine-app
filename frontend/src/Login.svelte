<script lang="ts">
  import { keepAddress } from './address'
  import { signIn, type Session } from './session'

  let { session }: { session: Session | null } = $props()
  let password = $state('')
  let error = $state('')
  let busy = $state(false)
  let field = $state<HTMLInputElement>()

  async function submit(event: SubmitEvent) {
    event.preventDefault()
    busy = true
    error = ''
    const refusal = await signIn(password)
    if (refusal === null) return location.replace(keepAddress('/'))
    busy = false
    error = refusal
    field?.focus()
    field?.select()
  }
</script>

<main>
  <img src="/icone.svg" alt="" width="136" height="136" />
  <h1>geneacine</h1>
  {#if session === null}
    <p role="alert">Le serveur ne répond pas. Rechargez la page dans un instant.</p>
  {:else if !session.password}
    <p>Aucun mot de passe n’est encore choisi. Sur le serveur, lancez :</p>
    <code>uv run --project backend geneacine mot-de-passe</code>
    <p>Puis rechargez cette page.</p>
  {:else}
    <form onsubmit={submit}>
      <!-- For the password managers, which want a name beside the password. -->
      <input type="text" name="username" value="geneacine" autocomplete="username" hidden />
      <label for="password">Mot de passe</label>
      <!-- svelte-ignore a11y_autofocus (the only thing to do on this page) -->
      <input
        id="password"
        type="password"
        name="password"
        autocomplete="current-password"
        aria-describedby="error"
        aria-invalid={error !== ''}
        required
        autofocus
        bind:value={password}
        bind:this={field}
      />
      <p id="error" role="alert">{error}</p>
      <button disabled={busy}>{busy ? 'Vérification…' : 'Se connecter'}</button>
    </form>
  {/if}
</main>

<style>
  :global(#app) {
    display: grid;
    min-height: 100dvh;
    padding: 24px;
    place-items: center;
  }

  main {
    width: 100%;
    max-width: 380px;
    padding: 40px 32px 32px;
    border-radius: 28px;
    background: var(--surface);
    box-shadow: var(--shadow);
    text-align: center;
  }

  /* The icon keeps an empty edge, for the phones that cut it round. */
  img {
    margin: -40px 0 -44px;
  }

  /* It is drawn on a light square. */
  :global([data-theme='dark']) img {
    clip-path: inset(32px 8px round 22px);
  }

  h1 {
    margin: 8px 0 28px;
    font: italic 400 34px/1.2 var(--serif);
  }

  form {
    display: grid;
    text-align: left;
  }

  label {
    margin: 0 0 6px 18px;
    font-size: 14px;
  }

  input,
  button {
    width: 100%;
    min-height: 48px;
    padding: 0 18px;
    border: 1px solid transparent;
    border-radius: 999px;
    /* Under 16px, an iPhone zooms in on the field. */
    font: 400 16px/1.5 var(--sans);
  }

  input {
    border-color: var(--ink-soft);
    background: var(--lift);
    color: var(--ink);
  }

  input[aria-invalid='true'] {
    border-color: var(--alert);
  }

  #error {
    min-height: 24px;
    margin: 8px 18px;
    color: var(--alert);
    font-size: 14px;
    line-height: 24px;
  }

  button {
    background: var(--ink);
    color: var(--surface);
    cursor: pointer;
  }

  button:disabled {
    opacity: 0.7;
    cursor: progress;
  }

  :is(input, button):focus-visible {
    outline: 2px solid var(--ink);
    outline-offset: 2px;
  }

  code {
    display: block;
    padding: 12px;
    border-radius: 12px;
    background: var(--surface-active);
    font-size: 13px;
    overflow-wrap: anywhere;
  }
</style>

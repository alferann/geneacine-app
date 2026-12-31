<script lang="ts">
  import { draft } from './draft.svelte'

  /** Before what was typed is lost. */
  let dialog: HTMLDialogElement

  /** Closed first: the focus goes back to where it was. */
  function stay() {
    dialog.close()
    draft.then = null
  }

  function go() {
    const { then } = draft
    draft.typed = false
    stay()
    then?.()
  }
</script>

<dialog
  aria-labelledby="discard"
  bind:this={dialog}
  {@attach (element) => element.showModal()}
  onkeydown={(event) => {
    if (event.key !== 'Escape') return
    event.preventDefault()
    stay()
  }}
>
  <h2 id="discard">Quitter sans enregistrer ?</h2>
  <p>Ce que vous avez tapé sera perdu.</p>
  <div>
    <button class="pill main" onclick={stay}>Continuer la saisie</button>
    <button class="pill" onclick={go}>Quitter</button>
  </div>
</dialog>

<style>
  dialog {
    width: min(420px, 100vw - 2 * var(--edge));
    padding: 24px 26px;
    border: 0;
    border-radius: 28px;
    background: var(--surface);
    box-shadow: var(--shadow-dialog);
    color: inherit;
  }

  dialog::backdrop {
    background: color-mix(in srgb, var(--paper), transparent 35%);
    backdrop-filter: blur(3px);
  }

  h2 {
    margin: 0 0 6px;
    font: 400 25px/1.2 var(--serif);
    letter-spacing: -0.01em;
  }

  p {
    margin: 0 0 20px;
  }

  div {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }

  .pill {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
    box-shadow: none;
  }

  .main {
    background: var(--ink);
    color: var(--surface);
  }

  button.main:hover {
    background: color-mix(in srgb, var(--ink), var(--surface) 15%);
  }
</style>

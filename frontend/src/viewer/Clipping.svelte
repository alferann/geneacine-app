<script lang="ts">
  import { tick } from 'svelte'
  import { ApiError, removeCut } from '../api'
  import { sayCut, sayKind, type Detail } from '../gallery/library'
  import type { Cut } from '../person/known'

  /** A detail that was cut out of a document: where it comes from, and how to delete it. */
  interface Props {
    detail: Detail & { cut: Cut }
    /** To its document, where it was cut out. */
    onorigin: (cut: Cut) => void
    /** The two side by side. */
    oncompare: (id: string) => void
    onremoved: (cut: Cut) => void
  }
  let { detail, onorigin, oncompare, onremoved }: Props = $props()

  let asking = $state(false)
  let working = $state(false)
  let problem = $state<string | null>(null)
  let ask = $state<HTMLElement>()

  async function remove() {
    if (working) return
    working = true
    problem = null
    try {
      await removeCut(detail.id)
      onremoved(detail.cut)
    } catch (error) {
      problem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    } finally {
      working = false
    }
  }

  /** One step back, when there is one. */
  export function back(): boolean {
    const asked = asking
    asking = false
    if (asked) tick().then(() => ask?.focus())
    return asked
  }
</script>

<p>{sayKind(detail.kind)}</p>
<h2>{detail.title}</h2>
<p>{sayCut(detail.cut)}.</p>
{#if detail.cut.outdated}
  <p class="problem">Le fichier de ce document a changé depuis : ce détail ne montre peut-être plus la même chose.</p>
{/if}
<div class="actions">
  <button class="pill" onclick={() => onorigin(detail.cut)}>Voir dans le document</button>
  <button class="pill" onclick={() => oncompare(detail.cut.id)}>Ouvrir le document à côté</button>
</div>
{#if problem}<p class="problem" role="alert">{problem}</p>{/if}
{#if asking}
  <p>Supprimer ce détail ? Le document ne change pas, et vous pourrez le découper de nouveau.</p>
  <div class="actions">
    <!-- svelte-ignore a11y_autofocus (the button that was pressed is gone) -->
    <button class="pill main" autofocus aria-disabled={working} onclick={remove}>Supprimer</button>
    <button class="pill" onclick={back}>Garder</button>
  </div>
{:else}
  <div class="actions"><button class="pill" bind:this={ask} onclick={() => (asking = true)}>Supprimer ce détail</button></div>
{/if}

<style>
  h2 {
    margin: 4px 0 8px;
    font: 400 27px/1.16 var(--serif);
    letter-spacing: -0.015em;
    overflow-wrap: anywhere;
  }

  p {
    margin: 0;
    color: var(--ink-soft);
    font-size: 14px;
    overflow-wrap: anywhere;
  }

  .problem {
    margin-top: 8px;
    color: var(--alert);
  }

  .actions {
    display: flex;
    margin: 12px 0;
    flex-wrap: wrap;
    gap: 8px;
  }

  .pill {
    height: 44px;
    background: var(--surface-active);
    box-shadow: none;
  }

  .main {
    background: var(--ink);
    color: var(--surface);
  }
</style>

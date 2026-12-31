<script lang="ts">
  import type { Person } from '../ancestry'
  import { ApiError, askUndo, undo } from '../api'
  import { stopOf } from '../news/words'
  import { leave } from './draft.svelte'
  import Dying from './Dying.svelte'
  import type { Preview, Saved } from './forms'

  /** That it was saved, and how to take it back at once. */
  interface Props {
    saved: Saved | null
    /** To the panel of who was just added or chosen. */
    onopen?: (id: string) => void
    onundone: () => void
    /** The form that is open closes: it started from what is taken back. */
    ondrop: () => void
  }
  let { saved, onopen, onundone, ondrop }: Props = $props()

  let working = $state(false)
  let done = $state(false)
  let problem = $state<string | null>(null)
  let dead = $state.raw<Preview['dead']>([])
  let lifted = $state.raw<Person[]>([])
  const asks = $derived(dead.length + lifted.length > 0)
  let agreed = $state(false)
  let bar: HTMLElement
  let dying = $state<Dying>()

  $effect(() => {
    void saved
    done = agreed = false
    problem = null
    dead = lifted = []
  })
  $effect(() => dying?.focus())

  export function focus() {
    bar.focus()
  }

  function ask() {
    leave(() => {
      ondrop()
      takeBack()
    })
  }

  async function takeBack() {
    if (working || !saved || saved.undo === null) return
    if (asks && !agreed) return dying?.focus()
    working = true
    problem = null
    try {
      if (saved.back) await saved.back()
      else {
        const plan = await askUndo(saved.undo)
        if (plan.stops.length) return void (problem = `Impossible pour l’instant. ${plan.stops.map(stopOf).join(' ')}`)
        if (!plan.nothing) await undo(saved.undo, plan.digest, { confirmed: dead.map((one) => one.id), lifted: lifted.map((one) => one.id) })
      }
      done = true
      dead = lifted = []
      // Its button is gone.
      bar.focus()
      onundone()
    } catch (error) {
      const more = error instanceof ApiError ? error.more : {}
      if (more.dead || more.lifted) [dead, lifted, agreed] = [more.dead ?? [], more.lifted ?? [], false]
      else problem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    } finally {
      working = false
    }
  }
</script>

<div class={['bar', { some: saved }]} role="status" tabindex="-1" bind:this={bar}>
  {#if saved}
    {const { person } = $derived(saved)}
    <span>{done ? 'C’est annulé : l’arbre est comme avant.' : (saved.said ?? 'C’est enregistré.')}</span>
    {#if asks}<div class="dead"><Dying {dead} {lifted} bind:agreed bind:this={dying} /></div>{/if}
    {#if !done}
      <div class="acts">
        {#if person && onopen && !asks}<button onclick={() => onopen(person)}>Ouvrir sa fiche</button>{/if}
        {#if saved.undo !== null}<button aria-disabled={working} onclick={ask}>{asks ? 'Annuler quand même' : 'Annuler'}</button>{/if}
      </div>
    {/if}
    {#if problem}<p>{problem}</p>{/if}
  {/if}
</div>

<style>
  .some {
    position: sticky;
    z-index: 2;
    bottom: 14px;
    display: flex;
    margin-top: 24px;
    padding: 4px 8px 4px 20px;
    flex-wrap: wrap;
    align-items: center;
    gap: 0 4px;
    border-radius: 26px;
    background: var(--ink);
    box-shadow: var(--shadow);
    color: var(--surface);
    font-size: 14px;
  }

  /* Not over what is being filled in. */
  :global(:is(.panel, aside):has(form)) .some {
    position: static;
  }

  span {
    min-height: 44px;
    padding: 11px 0;
    flex: 1 1 auto;
  }

  .acts {
    display: flex;
    margin-left: auto;
  }

  button {
    min-height: 44px;
    padding: 0 12px;
    border: 0;
    border-radius: 999px;
    background: none;
    text-decoration: underline;
    text-underline-offset: 3px;
  }

  button:focus-visible {
    outline-color: var(--surface);
  }

  button:hover {
    background: color-mix(in srgb, var(--ink), var(--surface) 20%);
  }

  .dead {
    padding: 0 12px 6px 0;
    flex: 1 0 100%;
    color: var(--ink);
  }

  p {
    margin: 0 0 10px;
    padding-right: 12px;
    flex: 1 0 100%;
    overflow-wrap: anywhere;
  }
</style>

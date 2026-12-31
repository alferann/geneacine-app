<script lang="ts">
  import { onMount, tick } from 'svelte'
  import { fullName } from '../ancestry'
  import { ApiError, clean, loadDocumentForm } from '../api'
  import { leave } from '../editing/draft.svelte'
  import type { Saved } from '../editing/forms'
  import Line from '../editing/Line.svelte'
  import RemoveForm from '../editing/RemoveForm.svelte'
  import { KIND, type Detail } from '../gallery/library'
  import { sayDeleted, sayTakenOff, type DocumentForm } from './filing'
  import FilingCaption from './FilingCaption.svelte'
  import FilingDate from './FilingDate.svelte'
  import FilingKind from './FilingKind.svelte'

  /** All that can be corrected of a document, a line each: a form opens in its place. */
  interface Props {
    detail: Detail
    /** What shows it is late; null when it was changed elsewhere. */
    onchanged: (saved: Saved | null) => Promise<void>
    onclose: () => void
  }
  let { detail, onchanged, onclose }: Props = $props()

  /** As it goes back to the server, and as it can be shown. */
  let form = $state.raw<DocumentForm | null>(null)
  const shown = $derived(form && (clean(form) as DocumentForm))
  let problem = $state<string | null>(null)
  /** The line whose form is open. */
  let opened = $state<string | null>(null)
  let stale = false
  let list: HTMLElement | null
  let title: HTMLElement

  export async function load() {
    problem = null
    try {
      form = await loadDocumentForm(detail.id)
    } catch (error) {
      problem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  onMount(() => {
    load()
    title.focus()
  })

  const show = (key: string) => leave(() => (opened = key))

  /** The keys go back to the line, or to the title when it is gone. */
  async function close(saved: Saved | null = null) {
    const [key, changed] = [opened, saved !== null || stale]
    opened = null
    stale = false
    if (changed) await onchanged(saved)
    // It can have been deleted.
    if (!list) return
    if (changed) await load()
    await tick()
    if (opened !== null || !list) return
    const line = key && list.querySelector<HTMLElement>(`[data-line="${CSS.escape(key)}"]`)
    ;(line || title).focus()
  }

  /** Without going back to the line. */
  export function drop() {
    opened = null
  }

  /** One step back: the form, then all of it. */
  export function back() {
    leave(() => (opened === null ? onclose() : close()))
  }

  const ways = {
    onsaved: (saved: Saved) => close(saved),
    onclose: () => close(),
    // What is said before something goes must be what the tree says now.
    onstale: () => {
      stale = true
      load()
    },
  }
</script>

<div bind:this={list}>
  <div class="top">
    <h2 tabindex="-1" bind:this={title}>Modifier</h2>
    <button class="pill" onclick={() => leave(onclose)}>Terminé</button>
  </div>
  {#if problem}
    <p class="problem" role="alert">{problem} <button class="pill" onclick={load}>Réessayer</button></p>
  {/if}
  {#if form && shown}
    <p>Touchez une ligne pour la corriger. Tout peut s’annuler.</p>
    {#if opened === 'caption'}<FilingCaption {form} original={detail.original} {...ways} />
    {:else}
      {const { title, summary } = $derived(shown.caption.own)}
      <Line key="caption" detail={(title ?? summary) === null ? 'Titre et résumé' : 'Titre et résumé, corrigés par vous'} onclick={() => show('caption')}>{detail.title}</Line>
    {/if}
    {#if opened === 'kind'}<FilingKind {form} {...ways} />
    {:else}
      <Line key="kind" detail={shown.kind ? 'Type, choisi par vous' : 'Type'} onclick={() => show('kind')}>{KIND[shown.kind ?? shown.automatic]}</Line>
    {/if}
    {#if opened === 'date'}<FilingDate {form} {detail} {...ways} />
    {:else}
      <Line key="date" detail={shown.corrected ? 'Date du document, corrigée par vous' : 'Date du document'} onclick={() => show('date')}>{shown.date || 'Aucune date'}</Line>
    {/if}

    {#each shown.people.filter((one) => one.own) as one, i (one.id)}
      {const key = $derived(`person:${one.id}`)}
      {#if !i}<h3>Sur la fiche de</h3>{/if}
      {#if opened === key}
        <RemoveForm
          title="Retirer de la fiche ?"
          what="document/person"
          where={{ id: form.id, person: one.id }}
          version={form.version}
          told={sayTakenOff(one, shown)}
          {...ways}
        />
      {:else}
        <Line {key} detail={[one.years, one.portrait && 'son portrait en vient'].filter(Boolean).join(' · ')} onclick={() => show(key)}>{fullName(one)}</Line>
      {/if}
    {/each}

    {#if shown.sent}
      {#if opened === 'delete'}
        <RemoveForm
          title="Supprimer la photo ?"
          act="Supprimer la photo"
          what="document"
          where={{ id: form.id }}
          version={form.version}
          told={sayDeleted(shown)}
          back="Elle va dans la corbeille&nbsp;: vous pourrez annuler pendant 30 jours."
          {...ways}
          onsaved={(saved) => close({ ...saved, said: 'Photo supprimée. Elle reste 30 jours dans la corbeille.' })}
        />
      {:else}
        <button class="pill delete" data-line="delete" onclick={() => show('delete')}>Supprimer la photo</button>
      {/if}
    {/if}
  {:else if !problem}
    <p role="status">Chargement…</p>
  {/if}
</div>

<style>
  .top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }

  h2 {
    margin: 0;
    font: 400 25px/1.2 var(--serif);
    letter-spacing: -0.01em;
    outline: none;
  }

  h3 {
    margin: 22px 0 8px;
    font: 400 19px/1.2 var(--serif);
  }

  p {
    margin: 6px 0 12px;
    color: var(--ink-soft);
    font-size: 14px;
    overflow-wrap: anywhere;
  }

  .problem {
    color: var(--alert);
  }

  .pill {
    height: 44px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 60%);
    box-shadow: none;
    color: var(--ink);
  }

  .delete {
    margin-top: 22px;
  }
</style>

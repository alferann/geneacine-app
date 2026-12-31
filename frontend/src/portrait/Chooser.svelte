<script lang="ts">
  import { tick } from 'svelte'
  import { fullName, of } from '../ancestry'
  import { ApiError, LARGEST_PHOTO, loadLibrary, removePortrait, sendPhoto } from '../api'
  import { sortBy, type Document } from '../gallery/library'
  import Picture from '../gallery/Picture.svelte'
  import Icon from '../Icon.svelte'
  import type { Known, Titled } from '../person/known'
  import Framing from './Framing.svelte'
  import { portraitOf, setPortrait } from './portraits.svelte'

  /** From the documents of the tree or a new photo to the portrait of somebody. */
  interface Props {
    known: Known
    /** A portrait or a document is not what it was. */
    onchange: () => void
    onclose: () => void
  }
  let { known, onchange, onclose }: Props = $props()

  // As the server reads them. A telephone turns its own format into the first one.
  const TYPES = 'image/jpeg,image/png,image/webp,image/tiff,image/gif'

  let documents = $state.raw<Document[] | null>(null)
  let problem = $state<string | null>(null)
  let framed = $state.raw<Titled | null>(null)
  let sending = $state.raw<AbortController | null>(null)
  let removing = $state(false)
  let records = $state(false)
  let dialog: HTMLDialogElement
  let title: HTMLElement
  let field = $state<HTMLInputElement>()

  const current = $derived(portraitOf(known) ? known.frames.find((one) => one.portrait)?.media : undefined)
  /** Theirs first, then the others; the records last, for those that hold a photograph. */
  const groups = $derived.by(() => {
    const there = sortBy(documents ?? [], null).filter((one) => !one.missing && !one.cut)
    const theirs = there.filter((one) => one.people.includes(known.id))
    const others = there.filter((one) => !theirs.includes(one))
    const isRecord = (one: Document) => one.kind === 'acte'
    return {
      theirs: [...theirs.filter((one) => !isRecord(one)), ...theirs.filter(isRecord)],
      others: others.filter((one) => !isRecord(one)),
      records: others.filter(isRecord),
    }
  })

  const say = (error: unknown) => (error instanceof ApiError ? error.message : 'Cette page a un problème.')

  async function load() {
    problem = null
    try {
      documents = (await loadLibrary()).documents
    } catch (error) {
      problem = say(error)
    }
  }
  load()
  // Closed, whatever way: what was on its way is given up.
  $effect(() => () => sending?.abort())

  async function send() {
    const photo = field?.files?.[0]
    // The same file can be chosen again.
    if (field) field.value = ''
    if (!photo || sending) return
    if (photo.size > LARGEST_PHOTO) {
      problem = `Cette photo dépasse ${LARGEST_PHOTO / 2 ** 20} Mo.`
      return
    }
    problem = null
    const way = (sending = new AbortController())
    try {
      const sent = await sendPhoto(known.id, photo, way.signal)
      onchange()
      if (way.signal.aborted) return
      if (!framed) framed = sent
      load()
    } catch (error) {
      if (!way.signal.aborted) problem = say(error)
    } finally {
      sending = null
    }
  }

  async function remove() {
    if (removing) return
    removing = true
    problem = null
    try {
      await removePortrait(known.id)
      setPortrait(known.id, null)
      finish()
    } catch (error) {
      problem = say(error)
    } finally {
      removing = false
    }
  }

  function finish() {
    onchange()
    leave()
  }

  /** Closed first: the focus goes back to where it was. */
  function leave() {
    dialog.close()
    onclose()
  }

  /** A button that goes away would leave the focus nowhere. */
  function showRecords() {
    records = true
    title.focus()
  }

  async function back() {
    framed = null
    await tick()
    title.focus()
  }

  function key(event: KeyboardEvent) {
    // Nothing else opens over it, nor closes under it.
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') event.preventDefault()
    else if (event.key !== 'Escape') return
    else {
      event.preventDefault()
      if (framed) back()
      else leave()
    }
    event.stopPropagation()
  }
</script>

<!-- Wherever the focus is: a button that was pressed may be gone. -->
<svelte:window onkeydowncapture={key} />

{#snippet pictures(name: string, some: Document[])}
  <h3>{name}</h3>
  <ul>
    {#each some as one (one.id)}
      <li>
        <button aria-current={one.id === current || undefined} onclick={() => (framed = one)}>
          <span class="picture"><Picture document={one} /></span>
          <span class="title">{one.title}</span>
          {#if one.id === current}<small>portrait actuel</small>{/if}
        </button>
      </li>
    {/each}
  </ul>
{/snippet}

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions (Escape closes it) -->
<dialog
  aria-labelledby="chooser-name"
  bind:this={dialog}
  {@attach (element) => {
    element.showModal()
    title.focus()
  }}
  oncancel={(event) => {
    // The way back of a telephone. That of the choice of a file closes nothing.
    if (event.target !== dialog) return
    event.preventDefault()
    if (framed) back()
    else leave()
  }}
>
  <header>
    {#if framed}
      <button class="round" aria-label="Choisir une autre photo" title="Choisir une autre photo" onclick={back}>
        <Icon name="back" />
      </button>
    {/if}
    <h2 id="chooser-name" tabindex="-1" bind:this={title}>
      Portrait {of(fullName(known))}
    </h2>
    <button class="round close" aria-label="Fermer" onclick={leave}><Icon name="close" /></button>
  </header>

  {#if framed}
    {#key framed.id}
      <Framing
        person={known.id}
        document={framed}
        known={known.frames.find((one) => one.media === framed?.id) ?? null}
        onchoose={(portrait, photo) => {
          setPortrait(known.id, { portrait, photo })
          onchange()
          // The user may have gone elsewhere without waiting.
          if (dialog?.open && framed?.id === photo) leave()
        }}
      />
    {/key}
  {:else}
    <div class="ways">
      <button class="pill new" disabled={sending !== null} onclick={() => field?.click()}>
        <Icon name="plus" /> {sending ? 'Envoi de la photo…' : 'Ajouter une photo'}
      </button>
      {#if portraitOf(known)}
        <button class="pill" disabled={removing} onclick={remove}>Retirer le portrait</button>
      {/if}
      <input type="file" accept={TYPES} aria-label="Photo à ajouter" tabindex="-1" bind:this={field} onchange={send} />
      <span class="unseen" role="status">{sending ? 'Envoi de la photo…' : ''}</span>
    </div>
    {#if problem}
      <p class="problem" role="alert">
        {problem} {#if !documents}<button class="pill" onclick={load}>Réessayer</button>{/if}
      </p>
    {/if}
    <div class="found">
      {#if documents}
        {#if groups.theirs.length}{@render pictures('Ses documents', groups.theirs)}{/if}
        {#if groups.others.length}
          {@render pictures(groups.theirs.length ? 'Toutes les autres' : 'Toutes les photos', groups.others)}
        {/if}
        {#if records}
          {@render pictures('Actes et sources', groups.records)}
        {:else if groups.records.length}
          <button class="pill more" onclick={showRecords}>
            Chercher aussi dans {groups.records.length > 1 ? `les ${groups.records.length} actes` : 'l’acte'}
          </button>
        {/if}
        {#if !groups.theirs.length && !groups.others.length}
          <p>Aucune photo dans l’arbre pour l’instant : ajoutez la vôtre.</p>
        {/if}
      {:else if !problem}
        <p role="status">Chargement…</p>
      {/if}
    </div>
  {/if}
</dialog>

<style>
  dialog {
    display: flex;
    width: min(860px, 100vw - 2 * var(--edge));
    max-width: none;
    height: min(780px, 100dvh - 2 * var(--edge));
    max-height: none;
    padding: 18px 26px 24px;
    flex-direction: column;
    overflow: hidden;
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

  header {
    display: flex;
    min-height: 44px;
    margin-bottom: 14px;
    flex: none;
    align-items: center;
    gap: 14px;
  }

  h2 {
    min-width: 0;
    margin: 0;
    overflow: hidden;
    font: 400 27px/1.2 var(--serif);
    letter-spacing: -0.015em;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  h2:focus {
    outline: none;
  }

  .round {
    display: grid;
    width: 44px;
    height: 44px;
    padding: 0;
    flex: none;
    place-items: center;
    border: 0;
    border-radius: 50%;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }

  .round:hover {
    background: var(--surface-active);
  }

  .close {
    margin-left: auto;
  }

  .ways {
    display: flex;
    margin-bottom: 8px;
    flex: none;
    flex-wrap: wrap;
    gap: 10px;
  }

  .ways .pill,
  .more {
    height: 44px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
    box-shadow: none;
  }

  .ways .pill:hover:not(:disabled),
  .more:hover {
    background: var(--surface-active);
  }

  .ways .new,
  .ways .new:hover:not(:disabled) {
    background: var(--ink);
    color: var(--surface);
  }

  .ways .pill:disabled {
    opacity: 0.6;
    cursor: default;
  }

  input {
    display: none;
  }

  p {
    margin: 10px 0;
    color: var(--ink-soft);
  }

  .problem {
    display: flex;
    align-items: center;
    gap: 14px;
    color: var(--alert);
  }

  .problem .pill {
    color: var(--ink);
  }

  .found {
    margin: 0 -10px;
    padding: 0 10px;
    flex: 1;
    overflow-y: auto;
    overscroll-behavior: contain;
    scrollbar-color: var(--surface-active) transparent;
    scrollbar-width: thin;
  }

  h3 {
    margin: 16px 0 8px;
    font: 400 20px/1.2 var(--serif);
  }

  ul {
    display: grid;
    margin: 0 -8px 20px;
    padding: 0;
    grid-template-columns: repeat(auto-fill, minmax(132px, 1fr));
    gap: 8px;
    list-style: none;
  }

  li {
    /* Out of the screen, it costs nothing. */
    content-visibility: auto;
    contain-intrinsic-height: auto 180px;
  }

  li button {
    display: grid;
    width: 100%;
    padding: 8px;
    justify-items: center;
    gap: 2px;
    border: 0;
    border-radius: 16px;
    background: none;
    font-size: 13px;
    line-height: 1.3;
  }

  li button:hover,
  li button[aria-current] {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 60%);
  }

  li button:focus-visible {
    outline-offset: -2px;
  }

  .picture {
    display: grid;
    width: 100%;
    height: 116px;
    margin-bottom: 6px;
    place-items: center;
  }

  .picture > :global(img) {
    max-height: 116px;
    border-radius: 4px;
  }

  .title {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow-wrap: anywhere;
  }

  small {
    color: var(--ink-soft);
    font-size: 12px;
  }

  @media (max-width: 640px) {
    h2 {
      display: -webkit-box;
      font-size: 21px;
      -webkit-box-orient: vertical;
      -webkit-line-clamp: 2;
      line-clamp: 2;
      white-space: normal;
    }

    dialog {
      width: 100vw;
      height: 100dvh;
      margin: 0;
      padding: 10px 16px max(16px, env(safe-area-inset-bottom));
      border-radius: 0;
    }

    ul {
      grid-template-columns: repeat(auto-fill, minmax(104px, 1fr));
    }
  }
</style>

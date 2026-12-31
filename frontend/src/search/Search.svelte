<script lang="ts">
  import { ApiError, loadIndex } from '../api'
  import Picture from '../gallery/Picture.svelte'
  import Icon from '../Icon.svelte'
  import Face from '../portrait/Face.svelte'
  import { foundAs, readIndex, search, type Entry } from './search'

  interface Props {
    /** Only a document is looked for, and all of them are proposed. */
    documents?: boolean
    /** The one that is open already. */
    except?: string | null
    onopen: (id: string) => void
    onplace: (id: string) => void
    ondocument: (id: string) => void
    onclose: () => void
  }
  let { documents = false, except = null, onopen, onplace, ondocument, onclose }: Props = $props()

  const GROUPS = [
    { kind: 'person', name: 'Personnes', most: 30 },
    { kind: 'place', name: 'Lieux', most: 8 },
    { kind: 'document', name: 'Documents', most: 8 },
  ] as const

  let entries = $state.raw<Entry[] | null>(null)
  let problem = $state<string | null>(null)
  let query = $state('')
  /** A place that was chosen: it can be opened, and only its people are searched. */
  let within = $state.raw<Entry | null>(null)
  let active = $state(0)
  let dialog: HTMLDialogElement
  let field: HTMLInputElement

  const found = $derived.by(() => {
    if (!entries) return []
    const near = within
    if (near) {
      const theirs = search(entries.filter((one) => one.kind === 'person' && near.people.includes(one.id)), query)
      return query.trim() ? theirs : [near, ...theirs]
    }
    if (documents) return search(entries.filter((one) => one.kind === 'document' && one.id !== except), query)
    return /[\p{L}\p{N}]/u.test(query) ? search(entries, query) : []
  })
  const groups = $derived.by(() => {
    let first = 0
    // A chosen place comes before its people.
    const order = within ? GROUPS.toSorted((a, b) => Number(b.kind === 'place') - Number(a.kind === 'place')) : GROUPS
    return order.map(({ kind, name, most }) => {
      const all = found.filter((one) => one.kind === kind)
      const shown = all.slice(0, within || documents ? undefined : most)
      const group = { kind, name, count: all.length, shown, first }
      first += shown.length
      return group
    }).filter((group) => group.count)
  })
  const shown = $derived(groups.flatMap((group) => group.shown))

  /** Enter came before the list: it opens the first result as soon as there is one. */
  let hurried = false

  async function load() {
    problem = null
    try {
      entries = readIndex(await loadIndex())
      if (hurried) choose(shown[0])
      hurried = false
    } catch (error) {
      hurried = false
      problem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  load()

  function retry() {
    field.focus()
    load()
  }

  /** Said at once: the browser tells it later, and would close a search opened meanwhile. */
  function leave() {
    hurried = false
    dialog.close()
    onclose()
  }

  function choose(entry: Entry | undefined) {
    if (!entry) return
    if (entry.kind === 'place' && entry !== within) return look(entry)
    // Read before leaving: the page may then expect something else.
    const open = { person: onopen, place: onplace, document: ondocument }[entry.kind]
    leave()
    open(entry.id)
  }

  function look(entry: Entry | null) {
    within = entry
    query = ''
    active = 0
    field.focus()
  }

  function key(event: KeyboardEvent) {
    const last = shown.length - 1
    if (event.key === 'ArrowDown') active = active >= last ? 0 : active + 1
    else if (event.key === 'ArrowUp') active = active <= 0 ? Math.max(0, last) : active - 1
    // Not the Enter that ends a word being composed.
    else if (event.key === 'Enter' && !event.isComposing) {
      hurried = !entries
      choose(shown[active])
    }
    else if (within && (event.key === 'Escape' || (event.key === 'Backspace' && !query))) look(null)
    else if (event.key === 'Escape') leave()
    else return
    event.preventDefault()
  }

  $effect(() => {
    document.getElementById(`found-${active}`)?.scrollIntoView({ block: 'nearest' })
  })
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions (Escape closes it) -->
<dialog
  aria-label={documents ? 'Comparer avec' : 'Rechercher'}
  bind:this={dialog}
  {@attach (element) => element.showModal()}
  onclose={(event) => event.currentTarget.isConnected && onclose()}
  onclick={(event) => event.target === dialog && leave()}
>
  <div class="box">
    <div class="field">
      <Icon name="search" />
      {#if within}
        <button class="within" title="Chercher partout" onclick={() => look(null)}>
          <span>{within.label}</span> <Icon name="close" />
        </button>
      {/if}
      <input
        type="text"
        role="combobox"
        aria-label={documents ? 'Un document à comparer' : 'Une personne, un lieu ou un document'}
        aria-expanded={shown.length > 0}
        aria-controls="found"
        aria-autocomplete="list"
        aria-activedescendant={shown.length ? `found-${active}` : undefined}
        placeholder={documents ? 'Comparer avec un document' : within ? 'Un nom' : 'Une personne, un lieu, un document'}
        autocomplete="off"
        autocapitalize="off"
        spellcheck="false"
        enterkeyhint="go"
        bind:this={field}
        bind:value={query}
        oninput={() => {
          active = 0
          hurried = false
        }}
        onkeydown={key}
      />
      <button class="close" aria-label="Fermer la recherche" onclick={leave}><Icon name="close" /></button>
    </div>

    {#if problem}
      <p role="alert">{problem} <button class="pill" onclick={retry}>Réessayer</button></p>
    {:else if !entries}
      <p role="status">Chargement de la liste…</p>
    {/if}
    <div id="found" class="found" role="listbox" aria-label="Résultats">
      {#each groups as { kind, name, count, shown, first } (kind)}
        <div role="group" aria-label={name}>
          <p class="group" aria-hidden="true">{name} <small>{count}</small></p>
          {#each shown as entry, i (entry.id)}
            {const as = $derived(entry.kind === 'document' ? entry.others.find((one) => one !== entry.label) : foundAs(entry, query))}
            <!-- The arrows of the field move from one to the next. -->
            <!-- svelte-ignore a11y_click_events_have_key_events -->
            <div
              role="option"
              id="found-{first + i}"
              tabindex="-1"
              aria-selected={active === first + i}
              onclick={() => choose(entry)}
              onpointermove={() => (active = first + i)}
            >
              {#if entry.kind === 'document'}
                <span class="picture"><Picture document={{ id: entry.id, title: entry.label, missing: !!entry.missing }} /></span>
              {:else if entry.person}
                <Face person={entry.person} />
              {:else}<Icon name="place" />{/if}
              <span class="label">{entry === within ? 'Ouvrir ce lieu' : entry.label}{#if as}<small>{entry.kind === 'document' ? 'd’origine' : 'aussi'} : {as}</small>{/if}</span>
              <small>{entry.detail}</small>
            </div>
          {/each}
          {#if count > shown.length}
            <p class="cut" aria-hidden="true">Les {shown.length} premiers sur {count} : un mot de plus précise la recherche.</p>
          {/if}
        </div>
      {/each}
    </div>
    <p class="unseen" role="status">
      {#if entries && (query || within || documents)}{found.length} résultat{found.length > 1 ? 's' : ''}{#if found.length >
          shown.length}, les {shown.length} premiers sont dans la liste{/if}{/if}
    </p>
    {#if entries && (query.trim() || within) && !found.some((one) => one !== within)}
      <p>{within && !within.people.length ? 'Personne n’y est rattaché dans l’arbre.' : 'Rien de ce nom dans l’arbre.'}</p>
    {/if}
  </div>
</dialog>

<style>
  dialog {
    width: min(640px, 100vw - 2 * var(--edge));
    max-width: none;
    max-height: none;
    margin: 12vh auto 0;
    padding: 0;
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

  .box {
    display: flex;
    max-height: 70vh;
    flex-direction: column;
  }

  .field {
    display: flex;
    min-height: 66px;
    padding: 0 14px 0 24px;
    flex: none;
    align-items: center;
    gap: 14px;
  }

  input {
    width: 100%;
    min-width: 0;
    height: 66px;
    padding: 0;
    border: 0;
    outline: none;
    background: none;
    color: inherit;
    font: 400 18px/1.5 var(--sans);
  }

  input::placeholder {
    color: var(--ink-soft);
  }

  .within,
  .close {
    display: inline-flex;
    padding: 6px 12px;
    align-items: center;
    gap: 8px;
    border: 0;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 70%);
    font-size: 14px;
  }

  .within {
    max-width: 50%;
  }

  .within span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .close {
    width: 40px;
    height: 40px;
    padding: 0;
    flex: none;
    justify-content: center;
  }

  .found {
    padding: 0 10px;
    overflow-y: auto;
    overscroll-behavior: contain;
    scrollbar-color: var(--surface-active) transparent;
    scrollbar-width: thin;
  }

  .found > :last-child {
    padding-bottom: 12px;
  }

  .group {
    padding: 10px 14px 4px;
    font: 400 17px/1.3 var(--serif);
  }

  .cut {
    padding: 6px 14px 4px;
    color: var(--ink-soft);
    font-size: 13px;
  }

  [role='option'] {
    --face: 34px;
    display: flex;
    min-height: 44px;
    padding: 7px 14px;
    align-items: center;
    gap: 12px;
    border-radius: 16px;
    cursor: pointer;
  }

  [aria-selected='true'] {
    background: var(--surface-active);
  }

  .picture {
    display: grid;
    width: 40px;
    height: 40px;
    flex: none;
    place-items: center;
  }

  .picture > :global(img) {
    max-height: 40px;
    border-radius: 2px;
  }

  .label {
    min-width: 0;
    flex: 1;
    overflow-wrap: anywhere;
  }

  .label small {
    display: block;
  }

  small {
    color: color-mix(in srgb, var(--ink), var(--ink-soft) 75%);
    font: 400 13px/1.4 var(--sans);
  }

  p {
    margin: 0;
  }

  .box > p:not(.unseen) {
    padding: 4px 24px 22px;
    color: var(--ink-soft);
  }

  @media (max-width: 640px) {
    dialog {
      width: 100vw;
      height: 100dvh;
      margin: 0;
      border-radius: 0;
    }

    .box {
      height: 100%;
      max-height: none;
    }
  }
</style>

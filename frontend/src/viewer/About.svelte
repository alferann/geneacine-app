<script lang="ts">
  import { tick } from 'svelte'
  import type { Saved } from '../editing/forms'
  import SavedBar from '../editing/SavedBar.svelte'
  import { originalOf, sayKind, whyOf, type Concerned, type Detail } from '../gallery/library'
  import Notes from '../person/Notes.svelte'
  import Icon from '../Icon.svelte'
  import type { Cut } from '../person/known'
  import PersonRow from '../person/PersonRow.svelte'
  import Clipping from './Clipping.svelte'
  import Filing from './Filing.svelte'
  import LinkList, { type Ways } from './Links.svelte'

  /** What the tree says of the document that is shown. */
  interface Props {
    /** Which one is shown, even once it was deleted. */
    id: string
    detail: Detail | null
    /** There is none, and none is coming. */
    failed: boolean
    onperson: (id: string) => void
    /** The user corrected it: what shows it is late. */
    onchanged: () => Promise<void>
    ways: Ways
    /** To the document that a detail comes from, where it was cut out. */
    onorigin: (cut: Cut) => void
    onremoved: (cut: Cut) => void
  }
  let { id, detail, failed, onperson, onchanged, ways, onorigin, onremoved }: Props = $props()

  const DATES = { document: '', citation: 'Date de sa source : ', event: 'Date de l’événement : ' }
  const FEW = 6

  const groups = $derived.by(() => {
    const people = detail?.people ?? []
    return {
      direct: people.filter((one) => !one.lead && !one.source),
      leads: people.filter((one) => one.lead),
      source: people.filter((one) => !one.lead && one.source),
    }
  })
  let everybody = $state<string | null>(null)

  let editing = $state(false)
  let filing = $state<Filing>()
  let clipping = $state<Clipping>()
  let edit = $state<HTMLElement>()
  let bar = $state<SavedBar>()
  /** What the user just did, to take it back. */
  let saved = $state.raw<Saved | null>(null)
  $effect(() => {
    void id
    editing = false
    saved = null
  })

  async function correct(done: Saved | null) {
    if (done) saved = done
    await onchanged()
    if (detail) return
    // It was deleted.
    editing = false
    await tick()
    bar?.focus()
  }

  async function takenBack() {
    await onchanged()
    filing?.load()
  }

  async function stop() {
    editing = false
    await tick()
    edit?.focus()
  }

  /** One step back, when there is one. */
  export function back(): boolean {
    if (clipping) return clipping.back()
    if (!editing) return false
    filing?.back()
    return true
  }
</script>

{#snippet rows(people: Concerned[], group: string)}
  {const all = $derived(everybody === `${detail?.id} ${group}`)}
  <ul>
    {#each all ? people : people.slice(0, FEW) as person (person.id)}
      <li><PersonRow {person} detail={whyOf(person.about)} onopen={onperson} /></li>
    {/each}
  </ul>
  {#if people.length > FEW && !all}
    <button class="more" onclick={() => (everybody = `${detail?.id} ${group}`)}>Voir les {people.length}</button>
  {/if}
{/snippet}

{#if detail?.cut}
  {#key detail.id}
    <Clipping detail={{ ...detail, cut: detail.cut }} {onorigin} oncompare={ways.oncompare} {onremoved} bind:this={clipping} />
  {/key}
  <LinkList id={detail.id} whole={false} {...ways} />
{:else if detail && editing}
  <Filing {detail} onchanged={(done) => ((saved = done), correct(done))} onclose={stop} bind:this={filing} />
{:else if detail}
  <p class="kind">{sayKind(detail.kind)}</p>
  <h2>{detail.title}</h2>
  {#if originalOf(detail)}<p>Titre d’origine : {detail.original}</p>{/if}
  {#if detail.by === 'model'}<p>Ce titre est écrit par une IA, à vérifier sur l’image.</p>{/if}
  <p>
    {#if detail.dated && detail.date}{DATES[detail.dated]}{detail.date}{:else}Sans date{/if}
  </p>
  <button class="more edit" bind:this={edit} onclick={() => (editing = true)}><Icon name="edit" /> Modifier</button>

  {#if groups.direct.length}
    <h3>Personnes</h3>
    {@render rows(groups.direct, 'direct')}
  {/if}
  {#if groups.leads.length}
    <h3>Pistes</h3>
    <p class="leads">Rien ne prouve encore que ce document parle d’elles.</p>
    {@render rows(groups.leads, 'leads')}
  {/if}
  {#if groups.source.length}
    <h3>Dans la même source</h3>
    {@render rows(groups.source, 'source')}
  {/if}
  {#if !detail.people.length}<p>L’arbre ne le rattache à personne.</p>{/if}

  {#if detail.places.length}
    <h3>Lieux</h3>
    <ul>
      {#each detail.places as place (place.id)}<li>{place.label}</li>{/each}
    </ul>
  {/if}

  <h3>Source</h3>
  <ul>
    {#each detail.sources as source}
      <li class="source">
        {source.title || 'Source sans titre'}
        {#each [source.author, source.page, source.date, ...source.kept].filter(Boolean) as line}<small>{line}</small>{/each}
      </li>
    {:else}
      <li><p>L’arbre ne dit pas d’où il vient.</p></li>
    {/each}
  </ul>

  {#if detail.notes.length}<div class="notes">{#key detail.id}<Notes notes={detail.notes} />{/key}</div>{/if}
  <LinkList id={detail.id} whole={!detail.missing && detail.pages !== 0} {...ways} />
{:else if !saved}
  <p role="status">{failed ? 'Aucune information pour l’instant.' : 'Chargement…'}</p>
{/if}
<SavedBar {saved} onundone={takenBack} ondrop={() => filing?.drop()} bind:this={bar} />

<style>
  p {
    margin: 0;
    color: var(--ink-soft);
    font-size: 14px;
  }

  h2 {
    margin: 4px 0 8px;
    font: 400 27px/1.16 var(--serif);
    letter-spacing: -0.015em;
    overflow-wrap: anywhere;
  }

  h3,
  .notes :global(h3) {
    margin: 26px 0 8px;
    font: 400 19px/1.2 var(--serif);
  }

  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    overflow-wrap: anywhere;
  }

  li > :global(button) {
    width: calc(100% + 20px);
    margin-left: -10px;
  }

  .leads {
    margin-bottom: 6px;
  }

  .source {
    padding: 8px 0;
  }

  .source + .source {
    border-top: 1px solid var(--line);
  }

  small {
    display: block;
    color: var(--ink-soft);
    font-size: 13px;
  }

  .more {
    height: 40px;
    margin-top: 4px;
    padding: 0 16px;
    border: 0;
    border-radius: 999px;
    background: var(--surface-active);
    font-size: 14px;
  }

  .edit {
    display: inline-flex;
    height: 44px;
    margin-top: 12px;
    align-items: center;
    gap: 8px;
  }
</style>

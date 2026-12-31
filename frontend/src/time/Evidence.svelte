<script lang="ts">
  import { many } from '../map/places'
  import Documents from '../person/Documents.svelte'
  import Linked from '../person/Linked.svelte'
  import type { Chronology, Event } from './chronology'

  /** All that an event rests on: the source and the page of each record, and its pictures. */
  interface Props {
    event: Pick<Event, 'citations' | 'documents'>
    found: Pick<Chronology, 'citations' | 'sources' | 'documents'>
    ondocument: (id: string) => void
  }
  let { event, found, ondocument }: Props = $props()

  /** At once: a file can cite thousands. */
  const MOST = 12
  const titled = (documents: number[]) => documents.slice(0, MOST).map((at) => found.documents[at])
  const rest = $derived(event.citations.length - MOST)
</script>

{#each event.citations.slice(0, MOST) as at (at)}
  {const { source, page, doubtful, documents } = $derived(found.citations[at])}
  {const { title, documents: register } = $derived(found.sources[source])}
  <div class="citation">
    <p><strong>{title || 'Source sans titre'}</strong>{#if page}, <Linked text={page} />{/if}</p>
    {#if doubtful}<p>Notée peu fiable : elle ne prouve rien seule.</p>{/if}
    {#if documents.length}
      <Documents documents={titled(documents)} {ondocument} />
    {:else}
      <p>Pas d’image de cet acte.{#if register.length}{' '}Le registre, sans la page précise :{/if}</p>
      {#if register.length}<Documents documents={titled(register)} {ondocument} />{/if}
    {/if}
  </div>
{:else}
  {#if !event.documents.length}<p>Aucun acte ni aucune source pour ce fait dans l’arbre.</p>{/if}
{/each}
{#if rest > 0}<p>Et {many(rest, 'autre source', 'autres sources')}.</p>{/if}
{#if event.documents.length}<Documents documents={titled(event.documents)} {ondocument} />{/if}

<style>
  p {
    margin: 0;
    overflow-wrap: anywhere;
  }

  strong {
    font-weight: 500;
  }

  .citation + .citation {
    margin-top: 10px;
  }
</style>

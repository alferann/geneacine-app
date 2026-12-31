<script lang="ts">
  import Documents from './Documents.svelte'
  import { aboutWhat, type Source } from './known'
  import Linked from './Linked.svelte'
  import Notes from './Notes.svelte'

  let { sources, ondocument }: { sources: Source[]; ondocument: (id: string) => void } = $props()
</script>

{#each sources as source}
  <section>
    <h3>{source.title || 'Source sans titre'}</h3>
    {#each [source.author, source.publication].filter(Boolean) as text}
      <p><Linked {text} /></p>
    {/each}
    {#each source.repositories as { name, call_number }}
      <p>{[name, call_number].filter(Boolean).join(', ')}</p>
    {/each}
    {#each source.attributes as { type, value }}<p>{type} : <Linked text={value} /></p>{/each}
    {#if source.documents.length}<Documents documents={source.documents} {ondocument} />{/if}
    {#if source.notes.length}<div class="notes"><Notes notes={source.notes} heading="h4" /></div>{/if}
    <ul>
      {#each source.citations as citation}
        <li class="citation">
          <p class="for">Pour : {aboutWhat(citation.about)}</p>
          {#if citation.page}<p><Linked text={citation.page} /></p>{/if}
          {#if citation.date}<p>{citation.date}</p>{/if}
          {#each citation.attributes as { type, value }}<p>{type} : <Linked text={value} /></p>{/each}
          {#if citation.doubtful}<p class="weak">Notée peu fiable : elle ne prouve rien seule.</p>{/if}
          {#if citation.documents.length}<Documents documents={citation.documents} {ondocument} />{/if}
        </li>
      {/each}
    </ul>
  </section>
{:else}
  <p class="nothing">Aucune source ne parle de cette personne.</p>
{/each}

<style>
  section {
    padding-bottom: 20px;
    border-bottom: 1px solid var(--surface-active);
  }

  section:last-child {
    border: 0;
  }

  section > p,
  .citation {
    color: var(--ink-soft);
    font-size: 14px;
  }

  .notes :global(h4) {
    margin: 18px 0 0;
    font: 400 19px/1.2 var(--serif);
  }

  .citation {
    margin-top: 14px;
    padding-left: 16px;
    border-left: 2px solid var(--surface-active);
  }

  .for {
    color: var(--ink);
  }

  .weak {
    color: color-mix(in srgb, var(--ink), var(--alert) 70%);
  }
</style>

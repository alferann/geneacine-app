<script lang="ts">
  import { NO_FILTER, type Route } from '../address'
  import { fullName } from '../ancestry'
  import Icon from '../Icon.svelte'
  import {
    choicesOf,
    countUndated,
    sayKind,
    KINDS,
    originalOf,
    readSort,
    sayCut,
    SORTS,
    whenOf,
    type Document,
    type Library,
    type Sort,
  } from './library'
  import Picture from './Picture.svelte'

  interface Props {
    library: Library
    /** Those that pass the filters, in their order. */
    shown: Document[]
    route: Route
    /** The width that the panel hides, on the right. */
    covered: number
    onopen: (id: string) => void
    onchange: (route: Partial<Route>) => void
  }
  let { library, shown, route, covered, onopen, onchange }: Props = $props()

  let said: HTMLElement

  /** When what had the focus is no longer there: on the next filter, or on how many are left. */
  export function focus() {
    ;(said.querySelector('button') ?? said).focus({ preventScroll: true })
  }

  const people = $derived(new Map(library.people.map((one) => [one.id, fullName(one)])))
  const sort = $derived(readSort(route.sort))
  const details = $derived(shown.filter((one) => one.cut).length)
  const undated = $derived(countUndated(library.documents, route))
  /** Each filter that is on, and what takes it away. */
  const filters = $derived.by(() => {
    const { who, kind, place, since, until } = route
    const choices = choicesOf(library, route)
    const name = (group: 'who' | 'place', id: string) => choices[group].find((one) => one.id === id)?.name
    const period =
      since !== null && until !== null ? `${since} – ${until}` : since !== null ? `depuis ${since}` : `jusqu’en ${until}`
    return [
      { name: who && (name('who', who) ?? 'Personne inconnue'), off: { who: null } },
      { name: kind && (Object.hasOwn(KINDS, kind) ? KINDS[kind as Document['kind']] : 'Type inconnu'), off: { kind: null } },
      { name: place && (name('place', place) ?? 'Lieu inconnu'), off: { place: null } },
      { name: (since !== null || until !== null) && period, off: { since: null, until: null } },
    ].filter((one) => one.name)
  })

  function sortOn(by: Sort) {
    const said = sort.by === by && !sort.down ? `-${by}` : by
    onchange({ sort: said === 'date' ? null : said })
  }

  // "Acte ou source · source : 1960" would say it twice.
  const saysSource = (one: Document) => one.kind === 'acte' && one.dated === 'citation'

  const peopleOf = (one: Document) => {
    // "et 1 autre" would be as long as the name.
    const some = one.people.length > 3 ? one.people.slice(0, 2) : one.people
    const names = some.map((id) => people.get(id) ?? '').join(', ')
    return names + (some.length < one.people.length ? ` et ${one.people.length - some.length} autres` : '')
  }
</script>

{#snippet heading(by: Sort)}
  <th aria-sort={sort.by === by ? (sort.down ? 'descending' : 'ascending') : undefined} class={by}>
    <button onclick={() => sortOn(by)}>
      {SORTS[by]}{#if sort.by === by}<span class={['way', sort.down && 'down']}><Icon name="chevron" /></span>{/if}
    </button>
  </th>
{/snippet}

<main style:padding-right="calc({covered}px + var(--side))">
  <h2 class="unseen">Documents</h2>
  <div class="said" tabindex="-1" bind:this={said}>
    {#if library.documents.length}
      <p role="status">
        {shown.length} document{shown.length > 1 ? 's' : ''}{#if filters.length}&nbsp;sur {library.documents
            .length}{/if}{#if undated}, sans compter {undated} sans date précise{/if}{#if details}, dont {details} détail{details > 1 ? 's' : ''} découpé{details > 1 ? 's' : ''}{/if}
      </p>
    {/if}
    {#each filters as { name, off } (Object.keys(off)[0])}
      <button class="filter" aria-label="Retirer le filtre : {name}" onclick={() => onchange(off)}>
        <span>{name}</span> <Icon name="close" />
      </button>
    {/each}
  </div>
  {#if shown.some((one) => one.by === 'model')}
    <p class="written">Des titres sont écrits par une IA, d’après l’image&nbsp;: celui d’origine est dessous, en petit.</p>
  {/if}
  {#if !library.folder && library.documents.length}
    <p class="notice">
      Le serveur ne sait pas où sont vos fichiers : la variable <code>GENEACINE_MEDIA</code> doit dire leur dossier, qui ne peut pas contenir celui de geneacine.
    </p>
  {/if}

  {#if !library.documents.length}
    <div class="empty">
      <h3>Aucun document</h3>
      <p>Ceux de votre arbre viennent ici quand vous l’importez.</p>
    </div>
  {:else if !shown.length}
    <div class="empty">
      <h3>Rien avec ces filtres</h3>
      <button class="pill" onclick={() => onchange(NO_FILTER)}>Tout montrer</button>
    </div>
  {:else if route.view === 'index'}
    <table>
      <thead>
        <tr>
          <td></td>
          {@render heading('titre')}
          {@render heading('type')}
          {@render heading('date')}
          <th class="people">Personnes</th>
        </tr>
      </thead>
      <tbody>
        {#each shown as one (one.id)}
          <tr>
            <td class="picture"><Picture document={one} /></td>
            <td class="title">
              <button data-document={one.id} onclick={() => onopen(one.id)}>{one.title}</button>
              {#if originalOf(one)}<small class="original">{one.original}</small>{/if}
              {#if one.cut}<small class="original">{sayCut(one.cut)}</small>{/if}
              <small>{[!saysSource(one) && sayKind(one.kind), whenOf(one), one.missing && 'fichier introuvable'].filter(Boolean).join(' · ')}</small>
            </td>
            <td class="type">{sayKind(one.kind)}</td>
            <td class="date">{whenOf(one)}{#if one.missing}<small>fichier introuvable</small>{/if}</td>
            <td class="people">{peopleOf(one)}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  {:else}
    <ul>
      {#each shown as one (one.id)}
        <li>
          <button data-document={one.id} onclick={() => onopen(one.id)}>
            <span class="picture"><Picture document={one} said /></span>
            <span class="title">{one.title}</span>
            {#if originalOf(one)}<small class="original">{one.original}</small>{/if}
            {#if one.cut}<small class="original">{sayCut(one.cut)}</small>{/if}
            <small>{whenOf(one)}</small>
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</main>
<div class="fade" aria-hidden="true"></div>

<style>
  main {
    --side: clamp(var(--edge), 4vw, 72px);
    min-height: 100vh;
    padding: 96px var(--side) 130px;
    container-type: inline-size;
  }

  p {
    margin: 0;
  }

  .said {
    display: flex;
    min-height: 40px;
    margin-bottom: 26px;
    flex-wrap: wrap;
    align-items: center;
    justify-content: center;
    gap: 8px 10px;
    color: var(--ink-soft);
    font-size: 14px;
  }

  .said:focus-visible {
    outline: none;
  }

  .said:focus-visible p {
    outline: 2px solid var(--ink);
    outline-offset: 6px;
    border-radius: 999px;
  }

  .filter {
    display: inline-flex;
    min-width: 0;
    max-width: 100%;
    min-height: 40px;
    padding: 0 12px 0 16px;
    align-items: center;
    gap: 8px;
    border: 0;
    border-radius: 999px;
    background: var(--ink);
    color: var(--surface);
  }

  .filter span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .notice {
    max-width: 620px;
    margin: 0 auto 30px;
    padding: 12px 20px;
    border-radius: 20px;
    background: var(--surface);
    text-align: center;
  }

  .empty {
    display: grid;
    padding-top: 16vh;
    justify-items: center;
    gap: 14px;
    color: var(--ink-soft);
    text-align: center;
  }

  h3 {
    margin: 0;
    color: var(--ink);
    font: 400 34px/1.15 var(--serif);
    letter-spacing: -0.02em;
  }

  ul {
    display: grid;
    margin: 0;
    padding: 0;
    grid-template-columns: repeat(auto-fill, minmax(min(190px, 100%), 1fr));
    gap: 52px 44px;
    list-style: none;
  }

  li {
    /* Out of the screen, it costs nothing. */
    content-visibility: auto;
    contain-intrinsic-height: auto 290px;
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
    text-align: center;
  }

  li button:focus-visible {
    outline-offset: -2px;
  }

  li .picture {
    display: grid;
    width: 100%;
    height: 210px;
    margin-bottom: 14px;
    align-items: end;
    justify-items: center;
  }

  li .picture > :global(img) {
    max-height: 210px;
    border-radius: 2px;
    box-shadow: 0 3px 14px color-mix(in srgb, var(--shade), transparent 84%);
    transition: transform 180ms ease-out;
  }

  li button:hover .picture > :global(img) {
    transform: translateY(-4px) scale(1.02);
  }

  li .title {
    display: -webkit-box;
    max-width: 100%;
    overflow: hidden;
    font: 400 17px/1.25 var(--serif);
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow-wrap: anywhere;
  }

  small {
    color: var(--ink-soft);
    font-size: 13px;
  }

  table {
    width: 100%;
    max-width: 1240px;
    margin: 0 auto;
    border-collapse: collapse;
  }

  th {
    padding: 0 12px 0 0;
    font-weight: 400;
    text-align: left;
  }

  th.people {
    color: var(--ink-soft);
    font-size: 13px;
  }

  th button {
    display: inline-flex;
    height: 40px;
    margin-left: -12px;
    padding: 0 12px;
    align-items: center;
    gap: 4px;
    border: 0;
    border-radius: 999px;
    background: none;
    color: var(--ink-soft);
    font-size: 13px;
  }

  th[aria-sort] button {
    color: var(--ink);
  }

  .way {
    display: grid;
    transform: rotate(180deg);
  }

  .way.down {
    transform: none;
  }

  tbody tr {
    position: relative;
    height: 64px;
    border-top: 1px solid color-mix(in srgb, var(--paper), var(--ink) 9%);
  }

  tbody tr:hover {
    background: color-mix(in srgb, var(--paper), var(--surface) 60%);
  }

  tbody td {
    padding: 8px 20px 8px 0;
    color: var(--ink-soft);
    font-size: 14px;
    overflow-wrap: anywhere;
  }

  td.picture {
    width: 72px;
    padding: 6px 16px 6px 6px;
    text-align: center;
  }

  td.picture > :global(*) {
    display: inline-grid;
    width: 48px;
    height: 48px;
    vertical-align: middle;
  }

  td.title {
    width: 40%;
  }

  td.type {
    white-space: nowrap;
  }

  .title button {
    padding: 0;
    border: 0;
    background: none;
    color: var(--ink);
    font: 400 17px/1.3 var(--serif);
    text-align: left;
  }

  /* The whole line opens it. */
  .title button::after {
    position: absolute;
    inset: 0;
    content: '';
  }

  td.title small:not(.original) {
    display: none;
  }

  /* One line: that of the tree is often the long name of a file. */
  .original {
    display: block;
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  td .original {
    white-space: normal;
  }

  .written {
    margin: -14px 0 26px;
    color: var(--ink-soft);
    font-size: 13px;
    text-align: center;
  }

  .date small {
    display: block;
  }

  @container (max-width: 760px) {
    .type,
    .date,
    .people {
      display: none;
    }

    td.title {
      width: auto;
      padding-right: 0;
    }

    td.title small:not(.original) {
      display: block;
    }
  }

  @container (max-width: 520px) {
    ul {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 26px 10px;
    }

    li .picture {
      height: 170px;
    }

    li .picture > :global(img) {
      max-height: 170px;
    }

    li .title {
      font-size: 16px;
    }
  }

  @media (max-width: 640px) {
    main {
      padding-top: 74px;
      padding-bottom: 150px;
    }

    .said {
      margin-bottom: 14px;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    li .picture > :global(img) {
      transition: none;
    }
  }
</style>

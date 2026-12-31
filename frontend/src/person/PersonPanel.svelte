<script lang="ts">
  import { tick } from 'svelte'
  import { fullName, NAMELESS, of } from '../ancestry'
  import { addSearch, ApiError, loadPerson, loadPersonGaps } from '../api'
  import { leave } from '../editing/draft.svelte'
  import Editing from '../editing/Editing.svelte'
  import type { Saved } from '../editing/forms'
  import SavedBar from '../editing/SavedBar.svelte'
  import Icon from '../Icon.svelte'
  import Chooser from '../portrait/Chooser.svelte'
  import Face from '../portrait/Face.svelte'
  import { portraitOf } from '../portrait/portraits.svelte'
  import type { PersonGaps } from '../research/gaps'
  import StartClimb from '../research/StartClimb.svelte'
  import type { Research } from '../research/words'
  import { kinName, NAME_TYPES, presumedName, say, whyPresumed, type Known } from './known'
  import Notes from './Notes.svelte'
  import Relatives from './Relatives.svelte'
  import Sources from './Sources.svelte'
  import Story from './Story.svelte'

  interface Props {
    id: string
    /** Why the chain of proofs breaks before them. */
    doubt: string | null
    /** In the flow: what part of the ancestry they are, and the way to the doubtful link. */
    share: string | null
    onlink: (() => void) | null
    /** Who is at the centre already. */
    centre: string | null
    /** Opened from the keyboard: the focus comes here. */
    focused: boolean
    onopen: (id: string) => void
    oncentre: (id: string) => void
    /** Their line in the chronology. Null when it is there already. */
    onfollow: ((id: string) => void) | null
    ondocument: (id: string) => void
    /** A photo was added, or shows somebody else. */
    ondocuments: () => void
    /** The user corrected the tree: all that shows it is late. */
    onchanged: () => void
    onclose: () => void
    /** Null as long as the searches are not known. */
    research: Research | null
    /** Something was added to the searches. */
    onsearch: () => void
    /** To see them. */
    onresearch: () => void
    /** To see who is searched, one generation after the other. */
    onclimb: () => void
    /** How much of the page is under it, from the right edge. */
    hidden: number
  }
  let {
    id,
    doubt,
    share,
    onlink,
    centre,
    focused,
    onopen,
    oncentre,
    onfollow,
    ondocument,
    ondocuments,
    onchanged,
    onclose,
    research,
    onsearch,
    onresearch,
    onclimb,
    hidden = $bindable(),
  }: Props = $props()

  const TABS = ['Histoire', 'Famille', 'Sources', 'Notes']

  let known = $state.raw<Known | null>(null)
  let problem = $state<string | null>(null)
  let tab = $state(0)
  /** Once the name is out of sight, the bar says it. */
  let scrolled = $state(false)
  /** Choosing their portrait. */
  let choosing = $state(false)
  let panel: HTMLElement
  /** Their leads were asked for before they came. */
  let toLeads = false
  /** The same of what going up from them will do. */
  let toClimb = false
  /** The top of the panel is still to be shown, even for somebody already there. */
  let loading = false
  let wide = $state(0)
  let screen = $state(0)
  $effect(() => {
    // Measured where the style puts it, whenever one of the two changes.
    if (wide && screen) hidden = screen - panel.offsetLeft
  })

  async function load(asked: string) {
    problem = null
    loading = true
    try {
      const found = await loadPerson(asked)
      if (asked !== id) return
      known = found
    } catch (error) {
      if (asked !== id) return
      known = null
      problem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
    await tick()
    loading = false
    if (known) loadMissing()
    panel?.scrollTo(0, 0)
    if (toLeads && known) return showLeads()
    if (toClimb && known) return askClimb()
    if (focused) panel?.focus()
  }

  /** What is missing about them, after the rest: nobody waits for it to read their life. */
  let missing = $state.raw<PersonGaps | null>(null)
  let missingProblem = $state<string | null>(null)
  let missingLoads = 0
  async function loadMissing() {
    const turn = ++missingLoads
    missingProblem = null
    try {
      const found = await loadPersonGaps(id)
      if (turn === missingLoads) missing = found
    } catch (error) {
      if (turn === missingLoads) missingProblem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
    // It is above the leads: they are lower now.
    await tick()
    const at = document.activeElement
    if (at?.matches('.leads')) at.scrollIntoView()
  }
  $effect(() => {
    choosing = toLeads = toClimb = editing = climbing = false
    sought = notSought = null
    saved = null
    load(id)
  })

  let seeking = false
  /** That they are looked for, or why not. */
  let sought = $state<string | null>(null)
  let notSought = $state<string | null>(null)

  /** All that is missing about them. */
  async function search() {
    if (seeking || late) return
    seeking = true
    const asked = id
    sought = notSought = null
    try {
      await addSearch('', asked)
      onsearch()
      if (asked === id) loadMissing()
      if (asked === id) sought = 'Ajoutée à la fin de vos recherches.'
    } catch (error) {
      if (asked === id) notSought = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    } finally {
      seeking = false
    }
  }

  /** What going up from them will do is said, before it starts. */
  let climbing = $state(false)
  export async function askClimb() {
    toClimb = loading || late
    if (!toClimb) climbing = true
  }

  async function stopClimb() {
    climbing = false
    await tick()
    ;(panel.querySelector<HTMLElement>('.climb') ?? panel).focus()
  }

  let editing = $state(false)
  let editor = $state<Editing>()
  /** What the user just did, to take it back. */
  let saved = $state.raw<Saved | null>(null)

  /** The same person, whom the user corrected, here or on another device. */
  export async function correct(done: Saved | null) {
    if (done) saved = done
    onchanged()
    loadMissing()
    await refresh()
  }

  function takenBack() {
    correct(null)
    editor?.load()
  }

  async function stopEditing() {
    editing = false
    await tick()
    ;(panel.querySelector<HTMLElement>('.edit') ?? panel).focus()
  }

  /** Escape closes what was opened last. */
  function key(event: KeyboardEvent) {
    if (!editing || event.key !== 'Escape' || event.defaultPrevented) return
    event.preventDefault()
    editor?.back()
  }

  /** The same person, who has another portrait or another document. */
  async function refresh() {
    ondocuments()
    const asked = id
    try {
      const found = await loadPerson(asked)
      if (asked !== id) return
      // Their searches stopped with it.
      if (known && known.private !== found.private) onsearch()
      known = found
    } catch {
      // What is shown was true a moment ago, and the portrait is already the new one.
    }
  }

  export function focus() {
    panel.focus()
  }

  /** The panel at its leads, as soon as it is there. */
  export async function showLeads() {
    toLeads = loading || late
    if (toLeads) return
    tab = 0
    await tick()
    const leads = panel.querySelector<HTMLElement>('.leads') ?? panel
    leads.scrollIntoView()
    leads.focus({ preventScroll: true })
  }

  /** The person before stays shown until the next one is there. */
  const late = $derived(known?.id !== id)

  const said = $derived.by(() => {
    if (!known) return ''
    const partners = known.family.unions.map((one) => one.partner)
    const partner = partners.find((one) => one && fullName(one) !== NAMELESS)
    if (known.kin) return kinName(known.sex, known.kin)
    if (!partner) return known.rooted ? 'aucun lien connu avec vous' : ''
    const name = fullName(partner)
    return { F: `conjointe ${of(name)}`, M: `conjoint ${of(name)}` }[known.sex as string] ?? `en couple avec ${name}`
  })

  function turn(event: KeyboardEvent) {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    if (!by) return
    event.preventDefault()
    tab = (tab + by + TABS.length) % TABS.length
    ;(event.currentTarget as HTMLElement).querySelectorAll('button')[tab].focus()
  }

  function choose(index: number) {
    tab = index
    // The new tab starts at its beginning.
    if (scrolled) tick().then(() => panel.querySelector('.tabs + *')?.scrollIntoView())
  }
</script>

<svelte:window bind:innerWidth={screen} />

<div
  class="panel"
  role="dialog"
  aria-labelledby="panel-name"
  tabindex="-1"
  bind:this={panel}
  bind:offsetWidth={wide}
  onkeydown={key}
  onscroll={() => (scrolled = panel.scrollTop > 100)}
>
  <div class="bar">
    {#if known && scrolled}
      <Face person={known} />
      <span class="name" aria-hidden="true">{fullName(known)}</span>
    {/if}
    {#if editing}<button class="done" onclick={() => leave(stopEditing)}>Terminé</button>{/if}
    <button class="round" aria-label="Fermer" onclick={onclose}><Icon name="close" /></button>
  </div>

  {#if problem}
    <div class="problem">
      <h2 id="panel-name">{problem}</h2>
      <button class="pill" onclick={() => load(id)}>Réessayer</button>
    </div>
  {:else if known}
    <div class="who">
      <div class="portrait">
        <Face person={known} />
        <button
          aria-label={portraitOf(known) ? 'Changer la photo' : 'Mettre une photo'}
          title={portraitOf(known) ? 'Changer la photo' : 'Mettre une photo'}
          disabled={late}
          onclick={() => (choosing = true)}><Icon name="camera" /></button
        >
      </div>
      <div>
        <h2 id="panel-name">
          <!-- Never alone on the next line. -->
          {fullName(known)}{#if known.private}{'\u00a0'}<span class="lock" role="img" aria-label="fiche confidentielle" title="Fiche confidentielle"
              ><Icon name="lock" /></span
            >{/if}
        </h2>
        <p>{said}{#if known.years}{said && ' · '}<span class="years">{known.years}</span>{/if}</p>
        {#if known.call && known.call !== known.given?.split(/\s+/)[0]}<p>Prénom usuel : {known.call}</p>{/if}
        {#if known.nick}<p>Surnom : {known.nick}</p>{/if}
        {#each known.names as { type, name }}<p>{say(NAME_TYPES, type)} : {name}</p>{/each}
      </div>
    </div>
    {#if editing && !late}
      <Editing {known} {onopen} onchanged={(done) => ((saved = done), correct(done))} onclose={stopEditing} bind:this={editor} />
    {:else}
      {#if known.presumed}
        <details class={['presumed', known.presumed.living && 'living']}>
          <summary>{presumedName(known.sex, known.presumed)}</summary>
          <p>{whyPresumed(known.presumed)}</p>
        </details>
      {/if}
      {#if share && !late}<p class="part">{share}</p>{/if}
      {#if doubt && !late}
        <p class="doubt">{doubt} {#if onlink}<button onclick={onlink}>Voir ce lien</button>{/if}</p>
      {/if}
      <div class="acts">
        {#if known.id !== centre}
          {const shown = $derived(known.id)}
          <button class="centre" onclick={() => oncentre(shown)}><Icon name="centre" /> Centrer ici</button>
        {/if}
        {#if onfollow && !late}
          <button class="seek" title="Suivre sa lignée dans la chronologie" onclick={() => onfollow(id)}>
            <Icon name="clock" /> Sa lignée
          </button>
        {/if}
        <button class="seek" title="Chercher tout ce qui manque dans sa fiche" onclick={search}>
          <Icon name="research" /> Chercher
        </button>
        {#if !late}
          <button class="seek edit" onclick={() => (editing = true)}><Icon name="edit" /> Modifier</button>
          {#if research?.climb?.id === id}
            <button class="seek climb" onclick={onclimb}><Icon name="up" /> Voir sa remontée</button>
          {:else}
            <button class="seek climb" aria-expanded={climbing} onclick={() => (climbing = !climbing)}>
              <Icon name="up" /> Remonter depuis cette personne
            </button>
          {/if}
        {/if}
      </div>
      {#if climbing && !late}
        <StartClimb
          person={known}
          pace={research?.pace ?? null}
          onstarted={() => {
            climbing = false
            onsearch()
            onclimb()
          }}
          onclose={stopClimb}
        />
      {/if}
      <div class={['sought', { some: sought || notSought }]}>
        <p role="status">{sought ?? ''}{#if sought && research && !research.pace.running}{' '}Les recherches sont à l’arrêt.{/if}</p>
        {#if notSought}<p class="refused" role="alert">{notSought}</p>{/if}
        {#if sought || notSought}<button onclick={onresearch}>Voir les recherches</button>{/if}
      </div>

      <!-- svelte-ignore a11y_interactive_supports_focus (its tabs have it) -->
      <div class="tabs" role="tablist" onkeydown={turn}>
        {#each TABS as name, i (name)}
          <button
            role="tab"
            id="tab-{i}"
            aria-selected={tab === i}
            aria-controls="tab-content"
            tabindex={tab === i ? 0 : -1}
            onclick={() => choose(i)}>{name}</button
          >
        {/each}
      </div>

      {#key known}
        <div class="content" id="tab-content" role="tabpanel" aria-labelledby="tab-{tab}">
          {#if tab === 0}
            <Story
              {known}
              {onopen}
              {ondocument}
              missing={missing?.id === known.id ? missing : null}
              problem={missingProblem}
              onretry={loadMissing}
            />
          {:else if tab === 1}<Relatives {known} {onopen} {ondocument} />
          {:else if tab === 2}<Sources sources={known.sources} {ondocument} />
          {:else}<Notes notes={known.notes} />{/if}
        </div>
      {/key}
    {/if}
    <SavedBar {saved} {onopen} onundone={takenBack} ondrop={() => editor?.drop()} />
  {/if}
</div>

{#if choosing && known && !late}
  <Chooser {known} onchange={refresh} onclose={() => (choosing = false)} />
{/if}

<style>
  .panel {
    position: fixed;
    z-index: 1;
    inset: 16px 16px 16px auto;
    display: flex;
    width: min(576px, 50vw);
    padding: 0 28px 28px;
    flex-direction: column;
    overflow: hidden auto;
    border-radius: 28px;
    background: var(--surface);
    box-shadow: var(--shadow-panel);
    outline: none;
    overscroll-behavior: contain;
    scrollbar-color: var(--surface-active) transparent;
    scrollbar-width: thin;
    animation: appear 180ms ease-out;
  }

  .panel > * {
    flex: none;
  }

  @keyframes appear {
    from {
      opacity: 0;
      transform: translateX(12px);
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .panel {
      animation: none;
    }
  }

  .bar {
    position: sticky;
    /* Over the shadow of the tabs. */
    z-index: 3;
    top: 0;
    display: flex;
    height: 72px;
    /* As wide as the lines and the forms that go under it. */
    margin: 0 -10px;
    padding-left: 10px;
    align-items: center;
    gap: 12px;
    background: var(--surface);
  }

  .bar {
    --face: 36px;
  }

  .name {
    overflow: hidden;
    font: 400 21px/1.3 var(--serif);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .round {
    display: grid;
    width: 40px;
    height: 40px;
    margin-left: auto;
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

  .done {
    height: 44px;
    margin-left: auto;
    padding: 0 20px;
    flex: none;
    border: 0;
    border-radius: 999px;
    background: var(--ink);
    color: var(--surface);
    font-size: 14px;
  }

  .done + .round {
    margin-left: 0;
  }

  .who {
    display: flex;
    margin-bottom: 22px;
    align-items: center;
    gap: 22px;
  }

  .who > div {
    min-width: 0;
  }

  .portrait {
    --face: 96px;
    position: relative;
    flex: none;
  }

  .portrait button {
    position: absolute;
    right: -6px;
    bottom: -4px;
    display: grid;
    width: 36px;
    height: 36px;
    padding: 0;
    place-items: center;
    border: 3px solid var(--surface);
    border-radius: 50%;
    background: var(--surface-active);
  }

  /* A finger needs more than what is seen. */
  .portrait button::after {
    position: absolute;
    inset: -7px;
    content: '';
  }

  .portrait button:hover {
    background: var(--ink);
    color: var(--surface);
  }

  .who p {
    margin: 0;
    color: var(--ink-soft);
    font-size: 14px;
    overflow-wrap: anywhere;
  }

  .who p::first-letter {
    text-transform: uppercase;
  }

  .years {
    white-space: nowrap;
  }

  h2 {
    margin: 0 0 6px;
    font: 400 32px/1.12 var(--serif);
    letter-spacing: -0.02em;
    overflow-wrap: anywhere;
  }

  .lock {
    color: var(--ink-soft);
  }

  .lock > :global(svg) {
    width: 22px;
    height: 22px;
  }

  .presumed {
    margin: -6px 0 18px;
    color: var(--ink-soft);
    font-size: 13px;
  }

  .presumed summary {
    cursor: pointer;
    display: inline-flex;
    padding: 3px 12px;
    align-items: center;
    gap: 8px;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }

  .presumed summary::before {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: color-mix(in srgb, var(--ink-soft), transparent 40%);
    content: '';
  }

  .living summary::before {
    background: color-mix(in srgb, var(--grandparent-2), var(--ink) 25%);
  }

  .presumed p {
    margin: 8px 0 0;
  }

  .doubt {
    margin: 0 0 18px;
    padding: 10px 16px;
    border-radius: 16px;
    background: color-mix(in srgb, var(--surface), var(--alert) 10%);
    color: color-mix(in srgb, var(--ink), var(--alert) 60%);
    font-size: 13.5px;
  }

  .part {
    margin: 0 0 12px;
    color: var(--ink-soft);
    font-size: 13.5px;
  }

  .doubt button {
    min-height: 44px;
    margin: -11px 0;
    padding: 0 4px;
    border: 0;
    background: none;
    text-decoration: underline;
    text-underline-offset: 3px;
  }

  .acts {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }

  .acts:has(button),
  .sought.some {
    margin-bottom: 22px;
  }

  .acts:has(button):has(+ .some) {
    margin-bottom: 8px;
  }

  .sought {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0 12px;
    font-size: 14px;
  }

  .sought p {
    margin: 0;
  }

  .sought button {
    min-height: 44px;
    padding: 0;
    border: 0;
    background: none;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }

  .refused {
    color: var(--alert);
  }

  .centre,
  .seek {
    display: flex;
    height: 44px;
    flex: 1;
    align-items: center;
    justify-content: center;
    gap: 10px;
    border: 0;
    border-radius: 999px;
    background: var(--ink);
    color: var(--surface);
    font-size: 14px;
  }

  .seek {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
    color: inherit;
  }

  /* On a line of its own rather than squeezed. */
  .climb {
    padding: 0 16px;
    white-space: nowrap;
  }

  .seek:hover {
    background: var(--surface-active);
  }

  .tabs {
    position: sticky;
    z-index: 2;
    top: 72px;
    display: grid;
    padding: 4px;
    grid-template-columns: repeat(4, 1fr);
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 65%);
    /* What scrolls does not show between the bar and the tabs. */
    box-shadow: 0 -8px 0 8px var(--surface);
  }

  .tabs button {
    height: 36px;
    padding: 0;
    border: 0;
    border-radius: 999px;
    background: none;
    color: var(--ink-soft);
    font-size: 14px;
  }

  .tabs button[aria-selected='true'] {
    background: var(--tab);
    box-shadow: var(--shadow-tab);
    color: var(--ink);
  }

  .content {
    padding-top: 22px;
    scroll-margin-top: 116px;
  }

  /* What the four tabs share. Weaker than their own rules. */
  :global(:where(.content) h3) {
    margin: 30px 0 10px;
    font: 400 23px/1.2 var(--serif);
    letter-spacing: -0.01em;
    overflow-wrap: anywhere;
  }

  .content > :global(h3:first-child),
  .content > :global(section:first-child > h3) {
    margin-top: 6px;
  }

  :global(:where(.content) :is(ul, ol)) {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  :global(:where(.content) p) {
    margin: 2px 0;
    overflow-wrap: anywhere;
  }

  :global(:where(.content) .nothing) {
    color: var(--ink-soft);
  }

  .problem {
    display: grid;
    padding: 20% 0;
    justify-items: center;
    gap: 14px;
    text-align: center;
  }

  /* A phone, even on its side: half of it would hold neither the panel nor the fan. */
  @media (max-width: 760px) {
    .panel {
      inset: 0;
      width: auto;
      padding: 0 18px max(28px, env(safe-area-inset-bottom));
      border-radius: 0;
    }

    .bar {
      height: 60px;
    }

    .tabs {
      top: 60px;
    }

    .who {
      gap: 16px;
    }

    .portrait {
      --face: 76px;
    }

    h2 {
      font-size: 27px;
    }
  }
</style>

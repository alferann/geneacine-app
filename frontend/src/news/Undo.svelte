<script lang="ts">
  import type { Person } from '../ancestry'
  import { ApiError, askUndo, undo } from '../api'
  import Dying from '../editing/Dying.svelte'
  import Find from './Find.svelte'
  import { alsoOf, count, dayOf, hourOf, returnOf, stopOf, type Undoing } from './words'

  /** What would go, or come back: nothing is written before the last button. */
  interface Props {
    what: string
    /** What the user did was cancelled already: this puts it back. */
    again: boolean
    onopen: (id: string) => void
    ondocument: (id: string) => void
    onundo: (what: string, instead: boolean) => void
    /** `written` is what was cancelled or put back, null when nothing was. */
    onleave: (written: string | null) => void
  }
  let { what, again, onopen, ondocument, onundo, onleave }: Props = $props()

  const MOST = 8

  let plan = $state.raw<Undoing | null>(null)
  let problem = $state<string | null>(null)
  let working = $state(false)
  let every = $state(false)
  /** Those who would not be presumed alive any more. */
  let dead = $state.raw<Person[]>([])
  /** Those who would not be confidential any more. */
  let lifted = $state.raw<Person[]>([])
  const asks = $derived(dead.length + lifted.length > 0)
  let agreed = $state(false)
  let dying = $state<Dying>()
  $effect(() => dying?.focus())

  const say = (error: unknown) => (error instanceof ApiError ? error.message : 'Cette page a un problème.')

  async function load() {
    const asked = what
    try {
      const found = await askUndo(asked)
      if (asked === what) plan = found
    } catch (error) {
      if (asked === what) problem = say(error)
    }
  }
  $effect(() => {
    void what
    plan = problem = null
    every = agreed = false
    dead = lifted = []
    load()
  })

  async function confirm() {
    if (!plan || working) return
    if (asks && !agreed) return dying?.focus()
    working = true
    problem = null
    const asked = what
    try {
      await undo(asked, plan.digest, { confirmed: dead.map((one) => one.id), lifted: lifted.map((one) => one.id) })
      onleave(asked)
    } catch (error) {
      const more = error instanceof ApiError ? error.more : {}
      if (more.dead || more.lifted) return void ([dead, lifted, agreed] = [more.dead ?? [], more.lifted ?? [], false])
      problem = say(error)
      // What is shown must be what the tree says now.
      if (error instanceof ApiError && error.status === 409) await load()
    } finally {
      working = false
    }
  }

  const back = $derived(again || what.startsWith('r'))
  const yours = $derived(what.startsWith('u'))
  const title = $derived(
    back ? 'Rétablir ?' : what.startsWith('s') ? 'Annuler cette recherche ?' : yours ? 'Annuler cette modification ?' : 'Annuler cet ajout ?',
  )
  const shown = $derived(every ? plan?.lines : plan?.lines.slice(0, MOST))
  const stopped = $derived(plan !== null && plan.stops.length > 0)
  /** The whole search, when this alone cannot go. */
  const search = $derived(plan?.stops.some((one) => one.why === 'together') ? plan.session : null)
</script>

<h2 id="news-name">{title}</h2>
{#if problem}
  <p class="problem" role="alert">{problem} {#if !plan}<button class="pill" onclick={() => ((problem = null), load())}>Réessayer</button>{/if}</p>
{/if}
{#if plan}
  {#if plan.nothing}
    <p>C’est déjà fait : il n’y a plus rien à changer.</p>
  {:else}
    <p class="intro">
      {#if stopped}
        Impossible pour l’instant. Rien n’a changé.
      {:else if back}
        Annulé le {dayOf(plan.at)}. Tout ceci revient dans l’arbre, comme avant.
      {:else}
        {what.startsWith('s') ? `Recherche du ${dayOf(plan.at)}, ${hourOf(plan.at)}.` : ''} Rien n’est perdu : vous pourrez le rétablir d’ici.
      {/if}
    </p>
    {#if stopped}
      <ul class="stops">
        {#each plan.stops as stop}<li>{stopOf(stop)}</li>{/each}
      </ul>
    {:else}
      <h3>{back ? 'Ce qui revient' : yours ? 'Ce qui redevient comme avant' : 'Ce qui part'}</h3>
      {#each shown as line (line.id)}<Find line={{ ...line, cancelled: null }} {onopen} {ondocument} />{/each}
      {#if plan.lines.length > MOST && !every}
        <button class="more" onclick={() => (every = true)}>Voir les {plan.lines.length - MOST} autres</button>
      {/if}
      {#if plan.returns.length}
        <h3>Ce qui reprend sa place</h3>
        <ul class="returns">
          {#each plan.returns as one}<li>{returnOf(one)}</li>{/each}
        </ul>
      {/if}
      {#if plan.also.length}
        <h3>{back ? 'Ce que cela retire' : 'Ce qui repose dessus, et part aussi'}</h3>
        <ul class="also">
          {#each plan.also as one}<li>{alsoOf(one)}</li>{/each}
          {#if plan.more}<li>et {count(plan.more, 'autre', 'autres')}</li>{/if}
        </ul>
      {/if}
    {/if}
  {/if}
{:else if !problem}
  <p class="slow" role="status">Chargement…</p>
{/if}
{#if asks}<Dying {dead} {lifted} bind:agreed bind:this={dying} />{/if}
<div class="actions">
  {#if plan && !plan.nothing && !stopped}
    <button class="pill main" aria-disabled={working} onclick={confirm}>
      {#if working}Un instant…{:else if back}Rétablir{:else if plan.also.length || what.startsWith('s')}Tout annuler{:else if yours}Annuler cette modification{:else}Annuler cet ajout{/if}
    </button>
  {/if}
  {#if search}
    <button class="pill main" onclick={() => onundo(search, true)}>Voir toute la recherche</button>
  {:else if plan?.later}
    <!-- Once it is cancelled, the way back leads here again. -->
    <button class="pill main" onclick={() => onundo(plan!.later!, false)}>Voir l’autre recherche, à annuler d’abord</button>
  {/if}
  <button class="pill" onclick={() => onleave(null)}>{plan && !plan.nothing && !stopped ? 'Ne rien changer' : 'Revenir'}</button>
</div>

<style>
  .intro {
    color: var(--ink-soft);
  }

  .also,
  .returns,
  .stops {
    margin: 0;
    padding: 0;
    overflow-wrap: anywhere;
  }

  li {
    padding: 3px 0;
  }

  .stops {
    margin-top: 14px;
  }

  .problem {
    color: var(--alert);
  }

  .slow {
    animation: appear 200ms 500ms backwards;
  }

  @keyframes appear {
    from {
      opacity: 0;
    }
  }
</style>

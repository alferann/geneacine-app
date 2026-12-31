<script lang="ts">
  import { ApiError, loadProgress, runReadings } from '../api'
  import Icon from '../Icon.svelte'
  import { count } from '../news/words'
  import { GROUPS, sayNext, sayProgress, type Progress } from './progress'

  /** The documents that are read by themselves: how far that is, and what stays out of it. */
  let { ondocument }: { ondocument: (id: string) => void } = $props()

  /** It reads the whole tree: less often than the searches are asked for. */
  const EVERY = 60_000

  let progress = $state.raw<Progress | null>(null)
  let problem = $state<string | null>(null)
  let working = $state(false)
  const groups = $derived(
    (Object.keys(GROUPS) as (keyof typeof GROUPS)[]).flatMap((kind) => {
      const documents = progress?.apart[kind]
      return documents ? [{ kind, documents }] : []
    }),
  )

  async function load() {
    try {
      progress = await loadProgress()
      problem = null
    } catch (error) {
      problem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }

  $effect(() => {
    load()
    const timer = setInterval(() => document.hidden || load(), EVERY)
    return () => clearInterval(timer)
  })

  async function toggle() {
    if (working || !progress) return
    working = true
    try {
      await runReadings(!progress.running)
      await load()
    } catch (error) {
      problem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    } finally {
      working = false
    }
  }
</script>

<section aria-labelledby="all-read">
  <div class="top">
    <h3 id="all-read">Lecture des documents</h3>
    {#if progress}
      <button class={['pill', progress.running ? 'quiet' : 'main']} aria-disabled={working} onclick={toggle}>
        <Icon name={progress.running ? 'pause' : 'play'} /> {progress.running ? 'Mettre les lectures en pause' : 'Reprendre les lectures'}
      </button>
    {/if}
  </div>
  {#if problem}
    <p class="problem" role="alert">{problem} <button class="pill quiet" onclick={load}>Réessayer</button></p>
  {/if}
  {#if progress}
    <p role="status">{sayProgress(progress)}</p>
    <p class="next">{sayNext(progress)}</p>
    {#each groups as { kind, documents } (kind)}
      <details>
        <summary>{count(documents.length, GROUPS[kind][0], GROUPS[kind][1])}</summary>
        <ul>
          {#each documents as one (one.id)}
            <li>
              <button class="link" onclick={() => ondocument(one.id)}>{one.title}</button>
              {#if one.why && kind !== 'photo'}<small>{one.why}</small>{/if}
            </li>
          {/each}
        </ul>
      </details>
    {/each}
  {:else if !problem}
    <p role="status">Chargement…</p>
  {/if}
</section>

<style>
  .top {
    display: flex;
    margin-top: 26px;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px 14px;
  }

  h3 {
    margin: 0;
    font: 400 22px/1.2 var(--serif);
    letter-spacing: -0.01em;
  }

  p {
    margin: 4px 0;
  }

  .next,
  small,
  summary {
    color: var(--ink-soft);
    font: 400 13px/1.4 var(--sans);
  }

  summary {
    min-height: 40px;
    padding: 10px 0;
    cursor: pointer;
  }

  ul {
    margin: 0 0 8px;
    padding: 0 0 0 16px;
    list-style: none;
  }

  small {
    display: block;
  }

  .link {
    min-height: 40px;
    padding: 0;
    border: 0;
    background: none;
    overflow-wrap: anywhere;
    text-align: left;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }

  .problem {
    color: var(--alert);
  }
</style>

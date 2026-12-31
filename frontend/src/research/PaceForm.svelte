<script lang="ts">
  import { tick, untrack } from 'svelte'
  import { ApiError, setPace, UNREACHABLE } from '../api'
  import Icon from '../Icon.svelte'
  import { count } from '../news/words'
  import { hourName, MOST, paceOf, type Pace } from './words'

  /** Whether the searches run, when, and how many. */
  let { pace, onchange }: { pace: Pace; onchange: () => Promise<void> } = $props()

  const HOURS = Array.from({ length: 24 }, (_, hour) => hour)

  // What the user chose and did not send yet stays, unless another device changed it.
  let wanted = $state(untrack(() => ({ ...pace })))
  const key = $derived(JSON.stringify(pace))
  $effect.pre(() => {
    void key
    untrack(() => (wanted = { ...pace }))
  })
  let open = $state(untrack(() => !pace.running))
  let sending = $state(false)
  let refused = $state<string | null>(null)
  let kept = $state(false)
  // It answered since: only what it refused is still true.
  $effect(() => {
    void pace
    if (untrack(() => refused) === UNREACHABLE) refused = null
  })

  async function write(to: Pace) {
    if (sending) return false
    sending = true
    refused = null
    kept = false
    try {
      await setPace(to)
      await onchange()
      return true
    } catch (error) {
      refused = error instanceof ApiError ? error.message : 'Cette page a un problème.'
      open = true
      return false
    } finally {
      sending = false
    }
  }

  let turner: HTMLElement
  let number: HTMLElement
  /** The keys on the button that starts the searches, or on how many there are in a night. */
  export async function show(what: 'switch' | 'most') {
    if (what === 'most') open = true
    await tick()
    const at = what === 'most' ? number : turner
    at.scrollIntoView({ block: 'center' })
    at.focus({ preventScroll: true })
  }

  const toggle = () => write(pace.running ? { ...pace, running: false } : { ...wanted, running: true })
  const keep = async () => (kept = await write({ ...wanted, running: pace.running }))
</script>

<div class="top">
  <h2 id="research-name">Recherches</h2>
  <!-- The same button for both: the keys stay on it. -->
  <button class={['pill', pace.running ? 'quiet' : 'main']} aria-disabled={sending} bind:this={turner} onclick={toggle}>
    <Icon name={pace.running ? 'pause' : 'play'} /> {pace.running ? 'Mettre en pause' : 'Allumer'}
  </button>
</div>
<p class="state" role="status">{paceOf(pace)}</p>
{#if !pace.running}
  <p>
    Rien n’est cherché tant que vous n’allumez pas les recherches. Elles utilisent vos quotas de Claude et de Codex, les
    mêmes que pour votre travail.
  </p>
{/if}

<details bind:open>
  <summary>Heures et nombre par nuit</summary>
  <form
    onsubmit={(event) => {
      event.preventDefault()
      keep()
    }}
    onchange={() => (kept = false)}
  >
    <label>
      De
      <select bind:value={wanted.start}>
        {#each HOURS as hour (hour)}<option value={hour}>{hourName(hour)}</option>{/each}
      </select>
    </label>
    <label>
      à
      <select bind:value={wanted.end}>
        {#each HOURS as hour (hour)}<option value={hour}>{hourName(hour)}</option>{/each}
      </select>
    </label>
    <span>heure de Paris</span>
    <label>
      Au plus
      <select bind:value={wanted.most} bind:this={number}>
        {#each { length: MOST } as _, i (i)}<option value={i + 1}>{count(i + 1, 'question', 'questions')}</option>{/each}
      </select>
      par nuit
    </label>
    <button class="pill quiet" aria-disabled={sending}>Enregistrer</button>
    <span role="status">{kept ? 'Enregistré.' : ''}</span>
  </form>
</details>
{#if refused}<p class="refused" role="alert">{refused}</p>{/if}

<style>
  .top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px 14px;
  }

  h2 {
    margin: 0;
    font: 400 34px/1.12 var(--serif);
    letter-spacing: -0.02em;
  }

  p {
    margin: 6px 0;
  }

  .state {
    font-weight: 500;
  }

  .refused {
    color: var(--alert);
  }

  summary {
    display: inline-block;
    padding: 10px 0;
    color: var(--ink-soft);
    font-size: 14px;
    cursor: pointer;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }

  form {
    display: flex;
    padding-bottom: 6px;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px 12px;
    font-size: 14px;
  }

  label {
    white-space: nowrap;
  }

  select {
    height: 44px;
    margin: 0 2px;
    padding: 0 10px;
    border: 1px solid var(--surface-active);
    border-radius: 14px;
    background: color-mix(in srgb, var(--surface), var(--lift) 45%);
    color: inherit;
    font: 400 16px/1 var(--sans);
  }

  @media (max-width: 760px) {
    h2 {
      font-size: 28px;
    }
  }
</style>

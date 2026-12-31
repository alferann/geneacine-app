<script lang="ts">
  import { tick, untrack } from 'svelte'
  import { ApiError, loadLinks } from '../api'
  import Picture from '../gallery/Picture.svelte'
  import Icon from '../Icon.svelte'
  import type { Titled } from '../person/known'
  import { sayWhy, type Links } from './links'

  /** What a document leads to: those to compare with it, and the details that were cut out of it. */
  export interface Ways {
    /** The other one that is open, if any. */
    beside: string | null
    /** The detail that was just cut out: it takes the keys, once. */
    fresh: string | null
    onfresh: () => void
    /** Beside this one. */
    oncompare: (id: string) => void
    /** In its place. */
    onopen: (id: string) => void
    /** To choose what to cut out of it. */
    oncut: () => void
  }
  /** `whole`: it is a document, and not a detail. */
  let { id, whole, beside, fresh, onfresh, oncompare, onopen, oncut }: Ways & { id: string; whole: boolean } = $props()

  const FEW = 5

  let found = $state.raw<Links | null>(null)
  let problem = $state<string | null>(null)
  let all = $state(false)
  let kept = $state(false)
  let alikeList = $state<HTMLElement>()
  let list = $state<HTMLElement>()
  /** Only when it is another one: the rest of what is given changes too. */
  const current = $derived(id)
  /** The last that was asked for: the document can be gone when the answer comes. */
  let wanted = ''

  async function load(asked: string, made: string | null = null) {
    wanted = asked
    problem = null
    try {
      const links = await loadLinks(asked)
      if (asked !== wanted) return
      found = links
      kept = made !== null
      if (made === null) return
      onfresh()
      await tick()
      list?.querySelector<HTMLElement>(`[data-detail="${CSS.escape(made)}"]`)?.focus()
    } catch (error) {
      if (asked === wanted) problem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }

  $effect.pre(() => {
    void current
    found = null
    all = false
  })
  $effect(() => {
    const [asked, made] = [current, fresh]
    if (made !== null || untrack(() => !found)) load(asked, made)
  })

  async function showAll() {
    all = true
    await tick()
    alikeList?.querySelectorAll<HTMLElement>('button')[FEW]?.focus()
  }
</script>

{#snippet row(one: Titled, said: string)}
  <span class="picture"><Picture document={one} /></span>
  <span class="words">{one.title}{#if said}<small>{said}</small>{/if}</span>
{/snippet}

<section>
  {#if problem}
    <p class="problem" role="alert">{problem} <button class="pill" onclick={() => load(id)}>Réessayer</button></p>
  {/if}
  {#if found?.alike.length}
    <h3>À comparer</h3>
    <p>Un rapprochement fait par l’application, pas une preuve.</p>
    <ul bind:this={alikeList}>
      {#each all ? found.alike : found.alike.slice(0, FEW) as one (one.id)}
        <li>
          <button class="way" title="Ouvrir à côté" aria-pressed={one.id === beside} onclick={() => oncompare(one.id)}>
            {@render row(one, sayWhy(one.why))}
            <Icon name="compare" />
          </button>
        </li>
      {/each}
    </ul>
    {#if found.alike.length > FEW && !all}
      <button class="pill" onclick={showAll}>Voir les {found.alike.length}</button>
    {/if}
  {/if}
  {#if whole && found}
    <h3>Détails découpés</h3>
    {#if kept}<p role="status">C’est gardé.</p>{/if}
    {#if found.details.length}
      <ul bind:this={list}>
        {#each found.details as one (one.id)}
          <li><button class="way" data-detail={one.id} onclick={() => onopen(one.id)}>{@render row(one, '')}</button></li>
        {/each}
      </ul>
    {:else}
      <p>Une signature, un visage : une image à part, qui garde le lien avec ce document.</p>
    {/if}
    <button class="pill" onclick={oncut}><Icon name="cut" /> Découper un détail</button>
  {/if}
</section>

<style>
  h3 {
    margin: 26px 0 6px;
    font: 400 19px/1.2 var(--serif);
  }

  p {
    margin: 0 0 6px;
    color: var(--ink-soft);
    font-size: 14px;
  }

  .problem {
    color: var(--alert);
  }

  ul {
    margin: 0 0 8px;
    padding: 0;
    list-style: none;
  }

  .way {
    display: grid;
    width: calc(100% + 20px);
    min-height: 64px;
    margin-left: -10px;
    padding: 6px 10px;
    grid-template-columns: 48px minmax(0, 1fr) auto;
    align-items: center;
    gap: 12px;
    border: 0;
    border-radius: 12px;
    background: none;
    text-align: left;
  }

  .way:hover,
  .way[aria-pressed='true'] {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 55%);
  }

  .way:focus-visible {
    outline-offset: -2px;
  }

  .picture {
    display: grid;
    width: 48px;
    height: 48px;
    grid-template: 100% / 100%;
    place-items: center;
  }

  .words {
    font-size: 15px;
    line-height: 1.3;
    overflow-wrap: anywhere;
  }

  small {
    display: block;
    color: var(--ink-soft);
    font-size: 13px;
  }

  section > .pill {
    height: 44px;
    background: var(--surface-active);
    box-shadow: none;
  }
</style>

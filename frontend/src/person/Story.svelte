<script lang="ts">
  import type { ComponentProps } from 'svelte'
  import { fullName, usualName } from '../ancestry'
  import Icon from '../Icon.svelte'
  import Origins from '../origins/Origins.svelte'
  import Documents from './Documents.svelte'
  import EventItem from './EventItem.svelte'
  import type { Known } from './known'
  import Leads from './Leads.svelte'
  import Missing from './Missing.svelte'

  interface Props extends ComponentProps<typeof Missing> {
    known: Known
    onopen: (id: string) => void
    ondocument: (id: string) => void
  }
  let { known, onopen, ondocument, ...missing }: Props = $props()
</script>

<Origins id={known.id} {onopen} />
{#if known.paths.count > 1}
  <details class="paths">
    <summary><Icon name="paths" /> {known.paths.count} chemins vers vous <Icon name="chevron" /></summary>
    <ol>
      {#each known.paths.shown as path}
        <li>
          {#each path as person, step}{step ? ' › ' : ''}{#if step === 0 || step === path.length - 1}{step
                ? 'vous'
                : usualName(person) || fullName(person)}{:else}<button onclick={() => onopen(person.id)}
                >{fullName(person)}</button
              >{/if}{/each}
        </li>
      {/each}
    </ol>
    {#if known.paths.count > known.paths.shown.length}
      <p>Les {known.paths.shown.length} premiers sont écrits ici.</p>
    {/if}
  </details>
{/if}
{#if known.events.length || known.undated.length}
  <h3>Sa vie</h3>
  <ol class="life">
    {#each known.events as event}<li class={{ other: event.other }}><EventItem {event} {onopen} {ondocument} /></li>{/each}
  </ol>
  {#if known.undated.length}
    <h4>Sans date</h4>
    <ul class="undated">
      {#each known.undated as event}<li><EventItem {event} undated {onopen} {ondocument} /></li>{/each}
    </ul>
  {/if}
{:else}
  <p class="nothing">L’arbre ne dit encore rien de sa vie.</p>
{/if}
<Missing {...missing} />
{#if known.documents.length}
  <h3>Documents <small>{known.documents.length}</small></h3>
  <Documents documents={known.documents} {ondocument} />
{/if}
<Leads leads={known.leads} {onopen} {ondocument} />

<style>
  h3 small {
    margin-left: 4px;
    color: var(--ink-soft);
    font: 400 13px/1 var(--sans);
  }

  .paths {
    border-radius: 16px;
    background: color-mix(in srgb, var(--surface), var(--grandparent-1) 28%);
    font-size: 14px;
  }

  .paths summary {
    cursor: pointer;
    display: flex;
    min-height: 44px;
    padding: 0 16px;
    align-items: center;
    gap: 10px;
  }

  .paths summary > :global(:last-child) {
    margin-left: auto;
  }

  .paths[open] summary > :global(:last-child) {
    transform: rotate(180deg);
  }

  .paths ol {
    padding: 0 16px 14px 36px;
    list-style: decimal;
  }

  .paths li {
    margin-top: 6px;
  }

  .paths p {
    margin: 0;
    padding: 0 16px 14px;
    color: var(--ink-soft);
  }

  /* High enough for a finger. */
  .paths button {
    min-height: 32px;
    padding: 0;
    border: 0;
    background: none;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }

  .life > li {
    position: relative;
    padding: 0 0 24px 26px;
  }

  .life > li::before {
    position: absolute;
    top: 6px;
    left: 0;
    width: 9px;
    height: 9px;
    border: 1.5px solid color-mix(in srgb, var(--ink-soft), transparent 30%);
    border-radius: 50%;
    content: '';
  }

  .life > li:not(:last-child)::after {
    position: absolute;
    top: 19px;
    bottom: -4px;
    left: 5.25px;
    width: 1.5px;
    background: var(--surface-active);
    content: '';
  }

  .life > .other::before {
    border-style: dashed;
  }

  h4 {
    margin: 0 0 8px;
    color: var(--ink-soft);
    font-size: 13px;
    font-weight: 400;
  }

  .undated > li {
    padding: 0 0 12px 26px;
  }
</style>

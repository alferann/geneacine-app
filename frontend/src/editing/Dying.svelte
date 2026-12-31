<script lang="ts">
  import { fullName, type Person } from '../ancestry'
  import { LIFTED } from './forms'

  /** Those who would not be presumed alive any more, or not be confidential any more:
   * nothing is written until it is confirmed. */
  interface Props {
    dead?: Person[]
    lifted?: Person[]
    agreed: boolean
  }
  let { dead = [], lifted = [], agreed = $bindable() }: Props = $props()

  let box: HTMLInputElement
  export function focus() {
    box.focus()
  }
</script>

<div class="dying" role="group" aria-label="À confirmer">
  {#if dead.length}
    <p>
      {dead.length > 1 ? 'Ces personnes ne seraient plus présumées vivantes' : 'Cette personne ne serait plus présumée vivante'} : rien ne
      {dead.length > 1 ? 'les' : 'la'} garderait plus de ce que vous partagerez.
    </p>
  {:else}
    <p>Cette personne ne serait plus confidentielle.</p>
  {/if}
  <ul>
    {#each dead as one (one.id)}<li><strong>{fullName(one)}</strong> {one.years}</li>{/each}
    {#each lifted as one (one.id)}<li><strong>{fullName(one)}</strong> {one.years}<br />{LIFTED}</li>{/each}
  </ul>
  <label>
    <input type="checkbox" bind:checked={agreed} bind:this={box} />
    {#if !dead.length}Oui, lever la marque{:else}{dead.length > 1 ? 'Oui, elles sont décédées' : 'Oui, elle est décédée'}{/if}
  </label>
</div>

<style>
  .dying {
    margin: 12px 0 0;
    padding: 12px 16px 6px;
    border-radius: 16px;
    background: color-mix(in srgb, var(--surface), var(--alert) 12%);
    font-size: 14px;
  }

  p,
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
    overflow-wrap: anywhere;
  }

  ul {
    max-height: 200px;
    margin-top: 4px;
    overflow-y: auto;
  }

  strong {
    font-weight: 600;
  }

  label {
    display: flex;
    min-height: 44px;
    align-items: center;
    gap: 12px;
    cursor: pointer;
  }

  input {
    width: 20px;
    height: 20px;
    margin: 0;
    flex: none;
    accent-color: var(--ink);
  }
</style>

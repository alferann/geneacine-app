<script lang="ts">
  import Choice from './Choice.svelte'
  import { SEXES, type Name } from './forms'

  interface Props {
    name: Name
    /** Somebody new: what is enough to find them again. */
    short?: boolean
    /** Without it, the place that they take already says it. */
    sexed?: boolean
  }
  let { name = $bindable(), short = false, sexed = true }: Props = $props()

  const options = Object.entries(SEXES).map(([value, name]) => ({ value: value as Name['sex'], name }))
</script>

{#snippet field(label: string, part: 'given' | 'call' | 'prefix' | 'surname')}
  <label class="field">{label}<input type="text" autocomplete="off" autocapitalize="words" spellcheck="false" bind:value={name[part]} /></label>
{/snippet}

<div>
  {@render field('Prénoms', 'given')}
  {#if !short}
    {@render field('Prénom usuel', 'call')}
    {@render field('Particule (de, du, von…)', 'prefix')}
  {/if}
  {@render field('Nom', 'surname')}
</div>
{#if sexed}<Choice legend="Sexe" {options} bind:value={name.sex} />{/if}

<style>
  div {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0 12px;
  }

  @media (max-width: 480px) {
    div {
      grid-template-columns: 1fr;
    }
  }
</style>

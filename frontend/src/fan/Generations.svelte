<script lang="ts">
  import Icon from '../Icon.svelte'
  import Choice from './Choice.svelte'

  /** How many generations are drawn, out of those that are known. */
  interface Props {
    value: number
    known: number
    /** Whether older ones exist, too many to be drawn. */
    more: boolean
  }
  let { value = $bindable(), known, more }: Props = $props()

  const FEWEST = 3
  const drawn = $derived(Math.min(value, known))
  const options = $derived(
    Array.from({ length: Math.max(1, known - FEWEST + 1) }, (_, i) => known - i).map((choice) => ({
      value: choice,
      label: choice === known && !more ? `Toutes (${choice})` : `${choice}`,
    })),
  )
</script>

<Choice
  legend="Nombre de générations"
  {options}
  value={drawn}
  onchange={(choice) => (value = choice === known ? Infinity : choice)}
>
  <Icon name="layers" />
  <span>{drawn} <span class="long">génération{drawn > 1 ? 's' : ''}</span><span class="short">gén.</span></span>
  <Icon name="chevron" />
</Choice>

<style>
  .short {
    display: none;
  }

  :global(.tight) .long {
    display: none;
  }

  :global(.tight) .short {
    display: inline;
  }
</style>

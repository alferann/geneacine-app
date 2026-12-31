<script lang="ts">
  import { ApiError, understandDate } from '../api'
  import { Check } from './check.svelte'

  /** A date in the words of the user, said back as it is understood. */
  interface Props {
    value: string
    /** The one that was there. */
    base: string
  }
  let { value = $bindable(), base }: Props = $props()

  const date = new Check<string>()

  function type() {
    const said = value
    date.soon(said.trim() && said !== base ? () => understandDate(said) : null)
  }

  /** Whether there is something new to read: a date is never saved before it was said
   * back, unless it is the very words that were typed. */
  export async function read(): Promise<boolean> {
    return (await date.now()) && date.said !== value.trim()
  }
</script>

<label class="field">
  Date
  <input type="text" autocomplete="off" placeholder="12 mars 1893, vers 1850, avant 1900…" bind:value oninput={type} />
</label>
<div role="status">
  {#if date.said}<p class="understood">Date comprise : <strong>{date.said}</strong></p>{/if}
  {#if date.refused}
    <p class="note">{date.refused instanceof ApiError ? date.refused.message : 'Cette page a un problème.'}</p>
  {/if}
</div>

<style>
  .understood {
    margin: 6px 0 0;
    font-size: 14px;
  }

  strong {
    font-weight: 600;
  }
</style>

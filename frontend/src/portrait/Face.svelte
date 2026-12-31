<script lang="ts">
  import { initials, type Person } from '../ancestry'
  import { portraitOf } from './portraits.svelte'

  /** The portrait of somebody, or their initials. `--face` is its size. */
  let { person }: { person: Person } = $props()

  const address = $derived(portraitOf(person))
  let failed = $state<string | null>(null)
</script>

<!-- The name is always written beside it. -->
<span class="face" aria-hidden="true">
  {initials(person)}
  {#if address && address !== failed}
    <img src={address} alt="" loading="lazy" decoding="async" draggable="false" onerror={() => (failed = address)} />
  {/if}
</span>

<style>
  .face {
    position: relative;
    display: grid;
    width: var(--face, 42px);
    height: var(--face, 42px);
    flex: none;
    overflow: hidden;
    place-items: center;
    border-radius: 50%;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 80%);
    color: var(--ink-soft);
    font: italic 400 calc(var(--face, 42px) * 0.38) / 1 var(--serif);
  }

  img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }
</style>

<script lang="ts">
  import Icon, { type IconName } from './Icon.svelte'

  type View = 'fan' | 'gallery' | 'map'
  /** From one view of the tree to another. */
  let { view, onchange }: { view: View; onchange: (view: View) => void } = $props()

  const VIEWS: { is: View; name: string; icon: IconName }[] = [
    { is: 'fan', name: 'Arbre', icon: 'fan' },
    { is: 'gallery', name: 'Documents', icon: 'document' },
    { is: 'map', name: 'Lieux', icon: 'place' },
  ]
</script>

<nav class="pill" aria-label="Vues">
  {#each VIEWS as { is, name, icon } (is)}
    <button aria-current={view === is ? 'page' : undefined} onclick={() => view !== is && onchange(is)}>
      <Icon name={icon} /> {name}
    </button>
  {/each}
</nav>

<style>
  nav {
    padding: 0 5px;
    gap: 2px;
  }

  button {
    display: inline-flex;
    height: 40px;
    padding: 0 16px 0 13px;
    align-items: center;
    justify-content: center;
    gap: 8px;
    border: 0;
    border-radius: 999px;
    background: none;
  }

  button[aria-current] {
    background: var(--surface-active);
  }

  /* A line of its own, under the other controls. */
  :global(.tight) nav {
    flex: 1 1 100%;
  }

  :global(.tight) button {
    flex: auto;
    padding: 0 8px;
  }
</style>

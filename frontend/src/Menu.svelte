<script lang="ts">
  import Choice from './fan/Choice.svelte'
  import Icon from './Icon.svelte'
  import { LOGIN, signOut } from './session'
  import { chooseTheme, chosenTheme, THEMES, type Choice as Theme } from './theme.svelte'

  /** What is neither the tree nor its views. */
  const OPTIONS = Object.entries(THEMES).map(([value, label]) => ({ value: value as Theme, label }))
  let failed = $state(false)

  async function leave() {
    failed = !(await signOut())
    if (!failed) location.replace(LOGIN)
  }
</script>

<Choice legend="Affichage" label="Menu" options={OPTIONS} value={chosenTheme()} onchange={chooseTheme}>
  <Icon name="menu" />
  {#snippet more()}
    <button class="leave" aria-live="polite" onclick={leave}>
      <Icon name="leave" /> {failed ? 'Échec, réessayer' : 'Se déconnecter'}
    </button>
  {/snippet}
</Choice>

<style>
  .leave {
    display: flex;
    width: 100%;
    min-height: 40px;
    margin-top: 6px;
    padding: 0 12px;
    align-items: center;
    gap: 9px;
    border: 0;
    border-radius: 16px;
    background: none;
  }

  .leave:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 60%);
  }
</style>

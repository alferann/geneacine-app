<script lang="ts">
  import { fullName, type Person } from '../ancestry'
  import Face from '../portrait/Face.svelte'
  import { search, type Entry } from '../search/search'
  import { splitName, type Name, type Somebody } from './forms'
  import NameFields from './NameFields.svelte'
  import Suggest from './Suggest.svelte'

  /** Somebody of the tree, or somebody new. */
  interface Props {
    who: Somebody | null
    /** Their name, for the sentences. */
    called: string
    entries: Entry[]
    /** Of who is created, when the place that they take says it. */
    sex?: Name['sex']
  }
  let { who = $bindable(), called = $bindable(), entries, sex }: Props = $props()

  let typed = $state('')
  let chosen = $state.raw<Person | null>(null)
  let added = $state<Name | null>(null)

  const known = $derived(entries.some((one) => one.kind === 'person'))
  const nobody = $derived(known && typed.trim() !== '' && !search(entries, typed).length)

  $effect(() => {
    if (chosen) {
      who = { id: chosen.id }
      called = fullName(chosen)
    } else if (added && (added.given.trim() || added.surname.trim())) {
      who = $state.snapshot(added)
      called = [added.given, added.surname].map((one) => one.trim()).filter(Boolean).join(' ')
    } else {
      who = null
      called = ''
    }
  })
  const focus = (element: HTMLElement) => (element.querySelector('input') ?? element).focus()
</script>

{#if chosen}
  <p class="chosen">
    <Face person={chosen} />
    <span>{fullName(chosen)} <small>{chosen.years}</small></span>
    <button type="button" class="quiet" onclick={() => (chosen = null)} {@attach focus}>Changer</button>
  </p>
{:else if added}
  <div {@attach focus}><NameFields bind:name={added} short sexed={!sex} /></div>
  <button type="button" class="quiet" onclick={() => (added = null)}>Chercher plutôt dans l’arbre</button>
{:else}
  <div {@attach focus}>
    <Suggest label="Chercher dans l’arbre" bind:value={typed} {entries} first onchoose={(entry) => (chosen = entry.person!)} />
  </div>
  {#if typed.trim()}
    <p class="note" role="status">{nobody ? 'Personne de ce nom dans l’arbre.' : ''}</p>
    <button
      type="button"
      class="quiet"
      onclick={() => (added = { ...splitName(typed), call: '', prefix: '', sex: sex ?? 'U' })}
    >
      Créer « {typed.trim()} »
    </button>
  {/if}
{/if}

<style>
  .chosen {
    --face: 40px;
    display: flex;
    margin: 4px 0 0;
    align-items: center;
    gap: 12px;
  }

  span {
    min-width: 0;
    flex: 1;
    overflow-wrap: anywhere;
  }

  small {
    color: var(--ink-soft);
    font-size: 13px;
  }

  button {
    overflow-wrap: anywhere;
  }
</style>

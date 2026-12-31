<script lang="ts">
  import Icon from '../Icon.svelte'
  import Face from '../portrait/Face.svelte'
  import { search, type Entry } from '../search/search'

  /** A field that proposes what the tree has, under it. */
  interface Props {
    label: string
    value: string
    entries: Entry[]
    /** Enter takes the first one, instead of what is typed. */
    first?: boolean
    /** What to know of what was typed, once nothing is proposed any more. */
    note?: string
    oninput?: () => void
    onchoose: (entry: Entry) => void
  }
  let { label, value = $bindable(), entries, first = false, note = '', oninput, onchoose }: Props = $props()

  const MOST = 6
  const uid = $props.id()
  let open = $state(false)
  let at = $state(-1)

  const found = $derived(open && value.trim() ? search(entries, value).slice(0, MOST) : [])
  const active = $derived(Math.min(at, found.length - 1))

  function choose(entry: Entry) {
    open = false
    onchoose(entry)
  }

  function key(event: KeyboardEvent) {
    if (event.key === 'ArrowDown') {
      open = true
      at = active >= found.length - 1 ? 0 : active + 1
    } else if (event.key === 'ArrowUp' && found.length) at = active <= 0 ? found.length - 1 : active - 1
    // Not the Enter that ends a word being composed.
    else if (event.key === 'Enter' && found[active] && !event.isComposing) choose(found[active])
    else if (event.key === 'Escape' && found.length) open = false
    else return
    event.preventDefault()
  }

  $effect(() => {
    if (active >= 0) document.getElementById(`${uid}-${active}`)?.scrollIntoView({ block: 'nearest' })
  })
</script>

<label class="field">
  {label}
  <input
    type="text"
    role="combobox"
    aria-expanded={found.length > 0}
    aria-controls="{uid}-list"
    aria-autocomplete="list"
    aria-activedescendant={active >= 0 ? `${uid}-${active}` : undefined}
    autocomplete="off"
    spellcheck="false"
    bind:value
    oninput={() => {
      open = true
      at = first ? 0 : -1
      oninput?.()
    }}
    onkeydown={key}
    onblur={() => (open = false)}
  />
</label>
<!-- The arrows of the field move from one to the next. What is pressed does not take the focus. -->
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_interactive_supports_focus -->
<div id="{uid}-list" class={{ some: found.length }} role="listbox" aria-label="Propositions" onmousedown={(event) => event.preventDefault()}>
  {#each found as entry, i (entry.id)}
    <!-- svelte-ignore a11y_click_events_have_key_events -->
    <div role="option" id="{uid}-{i}" tabindex="-1" aria-selected={active === i} onclick={() => choose(entry)}>
      {#if entry.person}<Face person={entry.person} />{:else}<Icon name="place" />{/if}
      <span>{entry.label} <small>{entry.detail}</small></span>
    </div>
  {/each}
</div>
{#if note && !found.length}<p class="note">{note}</p>{/if}

<style>
  .some {
    margin-top: 6px;
    padding: 4px;
    border-radius: 18px;
    background: var(--surface);
  }

  [role='option'] {
    --face: 34px;
    display: flex;
    min-height: 44px;
    padding: 5px 10px;
    align-items: center;
    gap: 12px;
    border-radius: 14px;
    font-size: 14.5px;
    overflow-wrap: anywhere;
    cursor: pointer;
  }

  [role='option']:hover,
  [aria-selected='true'] {
    background: var(--surface-active);
  }

  span {
    min-width: 0;
  }

  small {
    color: var(--ink-soft);
    font-size: 13px;
  }
</style>

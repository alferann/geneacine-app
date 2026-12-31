<script lang="ts">
  import { NO_FILTER, type Route } from '../address'
  import Icon from '../Icon.svelte'
  import { choicesOf, readSort, SORTS, type Choice, type Library, type Sort } from './library'

  interface Props {
    library: Library
    route: Route
    onchange: (route: Partial<Route>) => void
  }
  let { library, route, onchange }: Props = $props()

  let open = $state(false)
  let box: HTMLElement
  let button: HTMLButtonElement

  const choices = $derived(choicesOf(library, route))
  const sort = $derived(readSort(route.sort))
  const used = $derived(
    [route.who, route.kind, route.place, route.since ?? route.until].filter((one) => one !== null).length,
  )

  function leave(event: FocusEvent) {
    // Nowhere: the mouse is pressing on something of ours.
    if (event.relatedTarget && !box.contains(event.relatedTarget as Node)) open = false
  }

  function close() {
    // Commit a year typed in an input before unmounting the menu.
    if (document.activeElement instanceof HTMLElement && box.contains(document.activeElement)) {
      document.activeElement.blur()
    }
    open = false
  }

  function key(event: KeyboardEvent) {
    if (!open || event.key !== 'Escape') return
    event.preventDefault()
    close()
    button.focus()
  }

  function year(event: Event) {
    const field = event.currentTarget as HTMLInputElement
    const said = field.value.trim()
    return /^\d{1,4}$/.test(said) ? Number(said) : ((field.value = ''), null)
  }

  function clear() {
    onchange(NO_FILTER)
    // This button goes away with the filters.
    start(box)
  }

  const start = (menu: HTMLElement) => menu.querySelector('select')?.focus()
</script>

{#snippet group(name: string, value: string | null, all: string, list: Choice[], pick: (id: string | null) => void)}
  <label>
    <span aria-hidden="true">{name}</span>
    <span class="field">
      <select aria-label={name} value={value ?? ''} onchange={(event) => pick(event.currentTarget.value || null)}>
        <option value="">{all}</option>
        {#each list as one (one.id)}<option value={one.id}>{one.name} ({one.count})</option>{/each}
      </select>
      <Icon name="chevron" />
    </span>
  </label>
{/snippet}

<svelte:window onpointerdown={(event) => open && !box.contains(event.target as Node) && close()} />

<div class="box" role="presentation" bind:this={box} onfocusout={leave} onkeydown={key}>
  <button class="pill" aria-expanded={open} bind:this={button} onclick={() => (open = !open)}>
    <Icon name="filter" /> Filtrer
    {#if used}<span class="used"><span class="unseen">, filtres actifs : </span>{used}</span>{/if}
  </button>
  {#if open}
    <div class="menu" role="group" aria-label="Filtrer et trier" {@attach start}>
      {@render group('Personne', route.who, 'Toutes', choices.who, (who) => onchange({ who }))}
      {@render group('Type', route.kind, 'Tous', choices.kind, (kind) => onchange({ kind }))}
      {@render group('Lieu', route.place, 'Tous', choices.place, (place) => onchange({ place }))}
      <fieldset>
        <legend>Période</legend>
        <input
          aria-label="De l’année"
          placeholder="de 1800"
          inputmode="numeric"
          maxlength="4"
          autocomplete="off"
          value={route.since ?? ''}
          onchange={(event) => onchange({ since: year(event) })}
        />
        <input
          aria-label="À l’année"
          placeholder="à 1850"
          inputmode="numeric"
          maxlength="4"
          autocomplete="off"
          value={route.until ?? ''}
          onchange={(event) => onchange({ until: year(event) })}
        />
      </fieldset>
      <label>
        <span aria-hidden="true">Trier par</span>
        <span class="field">
          <select
            aria-label="Trier par"
            value={(sort.down ? '-' : '') + sort.by}
            onchange={({ currentTarget: { value } }) => onchange({ sort: value === 'date' ? null : value })}
          >
            {#each Object.keys(SORTS) as Sort[] as by (by)}
              <option value={by}>{by === 'date' ? 'Date, la plus ancienne' : SORTS[by]}</option>
              {#if by !== 'type'}
                <option value="-{by}">{by === 'date' ? 'Date, la plus récente' : `${SORTS[by]}, de Z à A`}</option>
              {:else if sort.by === 'type' && sort.down}
                <option value="-type">Type, de Z à A</option>
              {/if}
            {/each}
          </select>
          <Icon name="chevron" />
        </span>
      </label>
      {#if used}<button class="clear" onclick={clear}>Tout montrer</button>{/if}
    </div>
  {/if}
</div>

<style>
  .box {
    position: relative;
    margin-left: auto;
  }

  .used {
    display: grid;
    min-width: 22px;
    height: 22px;
    margin-right: -6px;
    padding: 0 6px;
    place-items: center;
    border-radius: 999px;
    background: var(--ink);
    color: var(--surface);
    font-size: 12px;
  }

  .menu {
    position: absolute;
    right: 0;
    bottom: calc(100% + 10px);
    display: grid;
    width: min(340px, 100vw - 2 * var(--edge));
    max-height: calc(100dvh - 160px);
    padding: 18px;
    gap: 12px;
    overflow-y: auto;
    border-radius: 26px;
    background: var(--surface);
    box-shadow: var(--shadow-menu);
    font-size: 14px;
  }

  label > span:first-child,
  legend {
    display: block;
    padding: 0 0 4px 14px;
    color: var(--ink-soft);
    font-size: 13px;
  }

  .field {
    position: relative;
    display: block;
  }

  .field > :global(svg) {
    position: absolute;
    top: 13px;
    right: 14px;
    pointer-events: none;
  }

  select,
  input {
    width: 100%;
    height: 44px;
    padding: 0 40px 0 14px;
    border: 0;
    border-radius: 14px;
    appearance: none;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 55%);
    color: inherit;
    font: inherit;
    /* Smaller, a telephone would zoom in. */
    font-size: 16px;
    text-overflow: ellipsis;
  }

  input {
    padding: 0 14px;
  }

  input::placeholder {
    color: var(--ink-soft);
  }

  fieldset {
    display: grid;
    min-width: 0;
    margin: 0;
    padding: 0;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
    border: 0;
  }

  .clear {
    height: 44px;
    border: 0;
    border-radius: 999px;
    background: var(--ink);
    color: var(--surface);
  }
</style>

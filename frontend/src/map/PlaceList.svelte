<script lang="ts">
  import { byCountry, isLocated, many, peopleName, shortName, whereabouts, type Spot } from './places'

  interface Props {
    /** Those of the chosen years. */
    spots: Spot[]
    selected: string | null
    /** How many places have nothing in the chosen years. */
    left: number
    /** Why there is no map, when it was asked for. */
    notice: string | null
    /** The width that the panel hides, on the right. */
    covered: number
    /** The height of what is over the end of the list. */
    below: number
    onopen: (id: string) => void
  }
  let { spots, selected, left, notice, covered, below, onopen }: Props = $props()

  let title: HTMLElement
  let list: HTMLElement

  export function focus(id = selected) {
    const open = id !== null && list.querySelector<HTMLElement>(`[data-place="${CSS.escape(id)}"]`)
    ;(open || title).focus({ preventScroll: !open })
  }

  const sections = $derived(byCountry(spots))
</script>

<main style:padding-right="calc({covered}px + var(--side))" style:padding-bottom="calc({below}px + 60px)">
  <h2 class="unseen" tabindex="-1" bind:this={title}>Lieux</h2>
  {#if notice}<p class="notice" role="status">{notice} Voici la liste des lieux.</p>{/if}
  <p class="said" role="status">
    {many(spots.length, 'lieu', 'lieux')}{#if left}, sans compter {left} où rien n’est connu sur ces années{/if}
  </p>
  <div bind:this={list}>
    {#each sections as { name, spots: held } (name)}
      <section>
        <h3>{name} <small>{held.length}</small></h3>
        {#if !isLocated(held[0])}<p class="why">L’arbre ne dit pas où ils sont.</p>{/if}
        <ul>
          {#each held as { place, people, leads, undated } (place.id)}
            <li>
              <button data-place={place.id} aria-current={place.id === selected ? 'true' : undefined} onclick={() => onopen(place.id)}>
                <span class={['count', { none: !people.size }]} aria-hidden="true">{people.size || ''}</span>
                <span>
                  {shortName(place)}
                  <small>
                    {[
                      whereabouts(place),
                      people.size || leads.length ? peopleName(people.size, leads.length) : '',
                      place.approximate && isLocated(held[0]) && 'emplacement approximatif',
                      undated && `sans compter ${many(undated, 'événement')} sans date précise`,
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </small>
                </span>
              </button>
            </li>
          {/each}
        </ul>
      </section>
    {/each}
  </div>
</main>
<div class="fade" aria-hidden="true"></div>

<style>
  main {
    --side: clamp(var(--edge), 4vw, 72px);
    min-height: 100vh;
    padding: 96px var(--side) 0;
    container-type: inline-size;
  }

  p {
    margin: 0;
  }

  h2:focus {
    outline: none;
  }

  .said,
  .why {
    color: var(--ink-soft);
    font-size: 14px;
  }

  .said {
    text-align: center;
  }

  .notice {
    max-width: 620px;
    margin: 0 auto 20px;
    padding: 12px 20px;
    border-radius: 20px;
    background: var(--surface);
    text-align: center;
  }

  section {
    max-width: 1100px;
    margin: 34px auto 0;
  }

  h3 {
    margin: 0 0 8px;
    font: 400 26px/1.2 var(--serif);
    letter-spacing: -0.01em;
  }

  h3 small {
    margin-left: 4px;
  }

  small {
    color: var(--ink-soft);
    font: 400 13px/1.4 var(--sans);
    letter-spacing: 0;
  }

  .why {
    margin-bottom: 8px;
  }

  ul {
    display: grid;
    margin: 0 -10px;
    padding: 0;
    grid-template-columns: repeat(auto-fill, minmax(min(320px, 100%), 1fr));
    gap: 2px 18px;
    list-style: none;
  }

  li {
    /* Out of the screen, it costs nothing. */
    content-visibility: auto;
    contain-intrinsic-height: auto 60px;
  }

  li button {
    display: flex;
    width: 100%;
    min-height: 58px;
    padding: 8px 10px;
    align-items: center;
    gap: 14px;
    border: 0;
    border-radius: 18px;
    background: none;
    text-align: left;
    overflow-wrap: anywhere;
  }

  li button:focus-visible {
    outline-offset: -2px;
  }

  li button:hover,
  li button[aria-current] {
    background: var(--surface);
  }

  li small {
    display: block;
  }

  .count {
    display: grid;
    min-width: 34px;
    height: 34px;
    padding: 0 8px;
    flex: none;
    place-items: center;
    border-radius: 999px;
    background: var(--pin);
    color: var(--surface);
    font-size: 12px;
    font-variant-numeric: tabular-nums;
  }

  .none {
    border: 1.5px dashed color-mix(in srgb, var(--pin), transparent 40%);
    background: none;
  }

  @media (max-width: 640px) {
    main {
      padding-top: 74px;
    }
  }
</style>

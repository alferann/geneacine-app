<script lang="ts">
  import { onMount, tick } from 'svelte'
  import Icon from '../Icon.svelte'
  import { ordinal } from '../map/migrations'
  import { many } from '../map/places'
  import { dayOf, UNDATED, type Chronology, type Item, type Section } from './chronology'
  import FactLine from './FactLine.svelte'
  import StoryCard from './StoryCard.svelte'
  import Stretch from './Stretch.svelte'

  interface Props {
    found: Chronology
    /** What is shown of it. */
    sections: Section[]
    /** Whom the user follows, in words; null for everybody. */
    followed: string | null
    /** The chosen years; nothing for all of them. */
    years: string
    /** The fact or the story to start from. */
    start: string | null
    /** The width that the panel hides, on the right. */
    covered: number
    /** The height of what is over the end of the page. */
    below: number
    /** The century that is being read. */
    century: number | null
    /** What they open is in this fact or in this story. */
    onperson: (id: string, item: string) => void
    onplace: (id: string, item: string) => void
    ondocument: (id: string, item: string) => void
    /** Everybody again, on all the years. */
    onall: () => void
  }
  let {
    found, sections, followed, years, start, covered, below, century = $bindable(),
    onperson, onplace, ondocument, onall,
  }: Props = $props()

  /** How many facts and stories are drawn together. */
  const TOGETHER = 20
  /** How tall they are, more or less. */
  const FACT = 82
  const STORY = 210
  /** Where the eye starts, under the title. */
  const TOP = 110

  let main: HTMLElement
  let title: HTMLElement
  /** What the user pressed last: the keys come back to it. */
  let pressed: HTMLElement | null = null

  export function focus() {
    ;(pressed?.isConnected ? pressed : title).focus({ preventScroll: true })
  }

  const stretches = $derived(
    sections.map(({ items }) =>
      Array.from({ length: Math.ceil(items.length / TOGETHER) }, (_, i) => items.slice(i * TOGETHER, (i + 1) * TOGETHER)),
    ),
  )
  const guess = (items: Item[]) => items.reduce((sum, item) => sum + ('story' in item ? STORY : FACT), 0)
  const facts = $derived(sections.reduce((sum, one) => sum + one.facts, 0))
  const nameOf = (century: number) => (century === UNDATED ? 'Sans date' : `${ordinal(century)} siècle`)

  const frame = () => new Promise(requestAnimationFrame)
  let turn = 0

  /** At the top of the screen. What is around it takes its true height once it is drawn. */
  async function reach(find: () => Element | null | undefined) {
    const mine = ++turn
    let still = 0
    for (let tries = 0; tries < 20 && still < 3 && mine === turn; tries++) {
      const by = (find()?.getBoundingClientRect().top ?? TOP) - TOP
      still = Math.abs(by) < 1 ? still + 1 : 0
      scrollBy({ top: by, behavior: 'instant' })
      await frame()
    }
  }

  /** The first one that is right, whether it is drawn or not. */
  function find(wanted: (item: Item) => boolean): (() => Element) | null {
    const all = stretches.flat()
    const at = all.findIndex((items) => items.some(wanted))
    if (at < 0) return null
    const item = all[at].findIndex(wanted)
    return () => {
      const stretch = main.querySelectorAll('.stretch')[at]
      return stretch.children[item] ?? stretch
    }
  }

  /** Where the page was left by a jump: the last centuries may be too short to reach the top. */
  let landed: number | null = null

  export async function goTo(wanted: number) {
    century = wanted
    landed = NaN
    await reach(() => document.getElementById(`time-${wanted}`))
    landed = scrollY
  }

  export function focusCentury(wanted: number) {
    document.getElementById(`time-${wanted}`)?.focus({ preventScroll: true })
  }

  function look() {
    if (landed !== null && (isNaN(landed) || Math.abs(scrollY - landed) < 2)) return
    landed = null
    const above = sections.filter(({ century }) => document.getElementById(`time-${century}`)!.getBoundingClientRect().top < TOP + 60)
    century = (above.at(-1) ?? sections[0])?.century ?? null
  }
  $effect(() => {
    void sections
    look()
  })

  /** Shows something else, at the same year. */
  export async function stay(change: () => void) {
    const top = [...main.querySelectorAll('[data-day]')].find((one) => one.getBoundingClientRect().bottom > TOP)
    const day = scrollY > TOP ? top?.getAttribute('data-day') : null
    change()
    await tick()
    const there = day ? find((item) => (dayOf(item) ?? '9') >= day) : null
    if (there) await reach(there)
    else scrollTo(0, 0)
  }

  onMount(() => {
    if (start !== null) returnTo(start)
  })

  /** To the fact or the story that something was opened from. */
  export async function returnTo(key: string) {
    const there = find((item) => item.key === key)
    if (!there) return
    pressed = null
    await reach(there)
    pressed ??= there().querySelector('button')
    // What was open was closed meanwhile.
    if (document.activeElement === title) focus()
  }

  // A narrower page is taller: what is being read stays under the eyes.
  let reading: { element: Element; top: number } | null = null
  $effect.pre(() => {
    void covered
    const element = main && [...main.querySelectorAll('[data-day]')].find((one) => one.getBoundingClientRect().bottom > TOP)
    if (!element) return
    reading = { element, top: element.getBoundingClientRect().top }
    tick().then(() => {
      if (!reading?.element.isConnected) return
      scrollBy({ top: reading.element.getBoundingClientRect().top - reading.top, behavior: 'instant' })
    })
  })
</script>

<svelte:window onscroll={look} />

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions (only notes which button it was) -->
<main
  style:padding-right="calc({covered}px + var(--side))"
  style:--below="{below}px"
  style:padding-bottom="calc({below}px + 60px)"
  bind:this={main}
  onclickcapture={(event) => (pressed = (event.target as Element).closest('button') ?? pressed)}
>
  <h2 class="unseen" tabindex="-1" bind:this={title}>Chronologie</h2>
  {#if found.events.length}
    <div class="about">
      <p role="status">{followed && `${followed} : `}{many(facts, 'événement')}{years && `, ${years}`}</p>
      {#if followed || years}<button class="all" onclick={onall}>Voir toute la famille{years && ', toutes les années'}</button>{/if}
      {#if found.apart && !followed}
        <p>{many(found.apart, 'personne')} de l’arbre {found.apart > 1 ? 'n’y sont pas : rien ne les relie' : 'n’y est pas : rien ne la relie'} à la famille.</p>
      {/if}
      {#if found.untold}<p>{many(found.untold, 'récit')} de plus {found.untold > 1 ? 'seraient trop longs' : 'serait trop long'} : tous les événements sont là.</p>{/if}
      <ul aria-label="Signes">
        <li><i><Icon name="document" /></i> ouvre l’acte</li>
        <li><i><Icon name="reading" /></i> dit la source</li>
        <li><i class="none">?</i> aucun acte</li>
      </ul>
    </div>
  {/if}

  {#each sections as { century, facts }, at (century)}
    <section aria-labelledby="time-{century}">
      <h3 id="time-{century}" tabindex="-1">{nameOf(century)} <small>{many(facts, 'événement')}</small></h3>
      <div class="line">
        {#each stretches[at] as items, i (i)}
          <Stretch guess={guess(items)}>
            {#each items as item (item.key)}
              {const acts = $derived({
                found,
                onperson: (id: string) => onperson(id, item.key),
                onplace: (id: string) => onplace(id, item.key),
                ondocument: (id: string) => ondocument(id, item.key),
              })}
              <li data-day={dayOf(item) ?? '9'}>
                {#if 'story' in item}<StoryCard story={item.story} {...acts} />{:else}<FactLine versions={item.versions} {...acts} />{/if}
              </li>
            {/each}
          </Stretch>
        {/each}
      </div>
    </section>
  {:else}
    <div class="empty">
      <h3>{found.events.length ? 'Rien à montrer' : 'Aucun événement'}</h3>
      <p>{found.events.length ? 'Aucun événement connu avec ce choix.' : 'Ceux de votre arbre viennent ici quand vous l’importez.'}</p>
    </div>
  {/each}
</main>
<div class="fade" aria-hidden="true"></div>

<style>
  main {
    --side: clamp(var(--edge), 4vw, 72px);
    min-height: 100vh;
    padding: 96px var(--side) 0;
  }

  /* The keys bring nothing under the bars. */
  main :global(:is(button, a, summary)) {
    scroll-margin: 90px 0 calc(var(--below) + 20px);
  }

  h2:focus,
  h3:focus {
    outline: none;
  }

  .about,
  section {
    max-width: 860px;
    margin: 0 auto;
    container-type: inline-size;
  }

  .about {
    display: grid;
    justify-items: center;
    gap: 6px;
    color: var(--ink-soft);
    font-size: 14px;
    text-align: center;
  }

  p {
    margin: 0;
    overflow-wrap: anywhere;
  }

  .all {
    min-height: 40px;
    padding: 0 16px;
    border: 0;
    border-radius: 999px;
    background: var(--ink);
    color: var(--surface);
  }

  ul {
    display: flex;
    margin: 0;
    padding: 0;
    flex-wrap: wrap;
    justify-content: center;
    gap: 4px 18px;
    list-style: none;
  }

  .about li {
    display: flex;
    align-items: center;
    gap: 7px;
  }

  /* As the signs of the sentences. */
  i {
    display: grid;
    width: 24px;
    height: 24px;
    place-items: center;
    border-radius: 50%;
    background: color-mix(in srgb, var(--surface), var(--grandparent-2) 55%);
    color: var(--ink);
    font: 500 12px/1 var(--sans);
  }

  i :global(svg) {
    width: 14px;
    height: 14px;
  }

  .none {
    border: 1px dashed color-mix(in srgb, var(--ink-soft), transparent 30%);
    background: none;
    color: var(--ink-soft);
  }

  section > h3 {
    margin: 44px 0 14px 192px;
    font: 400 34px/1.15 var(--serif);
    letter-spacing: -0.02em;
  }

  small {
    margin-left: 6px;
    color: var(--ink-soft);
    font: 400 13px/1.4 var(--sans);
    letter-spacing: 0;
    white-space: nowrap;
  }

  .line {
    position: relative;
  }

  .line::before {
    position: absolute;
    inset: 0 auto 0 184.75px;
    width: 1.5px;
    background: var(--surface-active);
    content: '';
  }

  /* The names inside the sentences. */
  .line :global(.link) {
    padding: 0;
    border: 0;
    background: none;
    color: inherit;
    font: inherit;
    text-align: left;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }

  .line :global(.link:hover) {
    text-decoration-color: currentColor;
  }

  /* The documents of a source. */
  .line :global(li ul) {
    display: block;
    margin: 4px 0 0;
    padding: 0;
    list-style: none;
  }

  .empty {
    display: grid;
    padding-top: 16vh;
    justify-items: center;
    gap: 14px;
    color: var(--ink-soft);
    text-align: center;
  }

  .empty h3 {
    margin: 0;
    color: var(--ink);
    font: 400 34px/1.15 var(--serif);
    letter-spacing: -0.02em;
  }

  @container (max-width: 600px) {
    section > h3 {
      margin-left: 26px;
      font-size: 28px;
    }

    .line::before {
      left: 4.75px;
    }
  }

  @media (max-width: 640px) {
    main {
      padding-top: 74px;
    }
  }
</style>

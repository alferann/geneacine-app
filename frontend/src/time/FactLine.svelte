<script lang="ts">
  import { tick } from 'svelte'
  import { fullName, PROOFS } from '../ancestry'
  import { cssOf } from '../colours'
  import Picture from '../gallery/Picture.svelte'
  import { tintOf } from '../map/migrations'
  import { many, shortName, whereabouts } from '../map/places'
  import { eventName, roleName } from '../person/known'
  import Linked from '../person/Linked.svelte'
  import ProofTag from '../person/ProofTag.svelte'
  import { needsDetails, picturesOf, type Chronology, type Event } from './chronology'
  import Evidence from './Evidence.svelte'
  import Sign from './Sign.svelte'

  /** One fact of the family, all of its versions together. */
  interface Props {
    versions: Event[]
    found: Chronology
    onperson: (id: string) => void
    onplace: (id: string) => void
    ondocument: (id: string) => void
  }
  let { versions, found, onperson, onplace, ondocument }: Props = $props()

  /** At once: a file can note one event of thousands of people, or thousands of versions. */
  const MOST = 12
  /** The pictures beside the line. */
  const SEEN = 3

  let said = $state<string | null>(null)
  let most = $state(MOST)

  const shown = $derived(versions.slice(0, most))
  const pictures = $derived(picturesOf(found, versions[0]))
  /** Whose it is, then those who were only there. */
  const people = $derived.by(() => {
    const [own, others]: [Event['people'], Event['people']] = [[], []]
    for (const one of versions[0].people) (roleName(one.role) === null ? own : others).push(one)
    return { own, others }
  })
  const tint = $derived.by(() => {
    const branches = found.people[people.own[0]?.person]?.branches ?? []
    return branches.length === 1 ? cssOf(tintOf(branches[0])) : null
  })

  /** The button may go away: the keys go on with what is new. */
  async function more(event: MouseEvent & { currentTarget: HTMLElement }) {
    const box = event.currentTarget.parentElement!
    const at = [...box.querySelectorAll('button')].indexOf(event.currentTarget as HTMLButtonElement)
    most *= 5
    await tick()
    box.querySelectorAll('button')[at]?.focus()
  }
</script>

{#snippet names(some: Event['people'], separator: string)}
  {#each some.slice(0, MOST) as { person, role }, i (i)}
    {const one = $derived(found.people[person])}
    {i ? separator : ''}<button class="link" onclick={() => onperson(one.id)}>{fullName(one)}</button
    >{#if roleName(role)}{' '}({roleName(role)!.toLowerCase()}){/if}{#if one.doubt !== null}{' '}<span class="doubt"
        >(lien {PROOFS[found.doubts[one.doubt].proof]})</span
      >{/if}
  {/each}
  {#if some.length > MOST}et {many(some.length - MOST, 'autre')}{/if}
{/snippet}

<div class="fact" style:--dot={tint}>
  {#each shown as event, i (event.id)}
    {#if i}
      <p class={['version', { other: event.other }]}>{event.other ? 'Une autre version ne dit pas la même chose :' : 'Noté aussi :'}</p>
    {/if}
    <p class="when">{event.date || 'Sans date'}</p>
    <div class="what">
      <p>
        <strong>{eventName(event.type)}</strong>
        <ProofTag proof={event.proof} />
        {#if i || !pictures.length || (pictures.length <= SEEN && needsDetails(found, event))}
          <Sign {event} {found} open={said === event.id} onsay={() => (said = said === event.id ? null : event.id)} {ondocument} />
        {/if}
      </p>
      {#if !i}
        <p>{@render names(people.own, people.own.length === 2 ? ' et ' : ', ')}</p>
        {#if people.others.length}<p class="soft">Avec {@render names(people.others, ', ')}</p>{/if}
      {/if}
      {#if event.place !== null}
        {const place = $derived(found.places[event.place])}
        <p class="soft"><button class="link" onclick={() => onplace(place.id)}>{shortName(place)}</button>{whereabouts(place) && `, ${whereabouts(place)}`}</p>
      {/if}
      {#if event.description}<p class="soft"><Linked text={event.description} /></p>{/if}
      <div class="said" aria-live="polite">{#if said === event.id}<Evidence {event} {found} {ondocument} />{/if}</div>
    </div>
    {#if !i && pictures.length}
      <div class="pictures">
        {#each pictures.slice(0, SEEN) as document (document.id)}
          <button aria-label="Ouvrir : {document.title}" title={document.title} onclick={() => ondocument(document.id)}>
            <Picture {document} />
          </button>
        {/each}
        {#if pictures.length > SEEN}
          <button aria-expanded={said === event.id} onclick={() => (said = said === event.id ? null : event.id)}>
            <span class="unseen">Tous les documents</span>+{pictures.length - SEEN}
          </button>
        {/if}
      </div>
    {/if}
  {/each}
  {#if versions.length > shown.length}
    <button class="more" onclick={more}>Voir {many(versions.length - shown.length, 'autre version', 'autres versions')}</button>
  {/if}
</div>

<style>
  .fact {
    position: relative;
    display: grid;
    padding: 13px 0;
    grid-template-columns: 168px minmax(0, 1fr) auto;
    gap: 0 34px;
  }

  /* On the line of the time, between the date and what happened. */
  .fact::before {
    position: absolute;
    top: 20px;
    left: 180px;
    width: 11px;
    height: 11px;
    border-radius: 50%;
    background: var(--dot, var(--ink-soft));
    box-shadow: 0 0 0 4px var(--paper);
    content: '';
  }

  p {
    margin: 0;
    overflow-wrap: anywhere;
  }

  .when {
    grid-column: 1;
    color: var(--ink-soft);
    font-size: 14px;
    text-align: right;
  }

  .when::first-letter {
    text-transform: uppercase;
  }

  .what {
    grid-column: 2;
  }

  strong {
    font-weight: 600;
  }

  .soft,
  .doubt,
  .said {
    color: var(--ink-soft);
    font-size: 14px;
  }

  .said:not(:empty) {
    margin-top: 8px;
    padding: 12px 16px;
    border-radius: 16px;
    background: var(--surface);
  }

  .version {
    grid-column: 2;
    margin-top: 10px;
    color: var(--ink-soft);
    font-size: 13px;
  }

  .other {
    color: var(--alert);
  }

  .pictures {
    display: flex;
    gap: 8px;
    grid-column: 3;
    grid-row: 1;
  }

  .pictures button {
    display: grid;
    width: 60px;
    height: 60px;
    padding: 0;
    place-items: center;
    border: 0;
    border-radius: 10px;
    background: none;
    font-size: 13px;
  }

  .pictures button:hover {
    background: var(--surface);
  }

  .pictures :global(img) {
    max-width: 60px;
    max-height: 60px;
    border-radius: 4px;
    box-shadow: 0 2px 8px color-mix(in srgb, var(--shade), transparent 84%);
  }

  .more {
    min-height: 40px;
    margin-top: 8px;
    padding: 0 16px;
    grid-column: 2;
    justify-self: start;
    border: 0;
    border-radius: 999px;
    background: var(--surface);
    font-size: 14px;
  }

  /* The date over what happened. */
  @container (max-width: 600px) {
    .fact {
      padding-left: 26px;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 0 12px;
    }

    .fact::before {
      left: 0;
    }

    .when {
      text-align: left;
    }

    .when,
    .what,
    .version,
    .more {
      grid-column: 1;
    }

    .pictures {
      flex-direction: column;
      grid-column: 2;
      grid-row: 1 / span 2;
    }
  }
</style>

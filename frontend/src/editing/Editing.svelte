<script lang="ts">
  import { onMount, tick } from 'svelte'
  import { fullName } from '../ancestry'
  import { ApiError, clean, loadForm, loadIndex } from '../api'
  import Icon from '../Icon.svelte'
  import { eventName, relationName, roleName, type Known } from '../person/known'
  import ProofTag from '../person/ProofTag.svelte'
  import { readIndex, type Entry } from '../search/search'
  import { leave } from './draft.svelte'
  import EventForm from './EventForm.svelte'
  import { coupleName, hasParent, nameOf, names, SEXES, type EditedEvent, type Form, type Place, type Saved, type Tie } from './forms'
  import Line from './Line.svelte'
  import LinkForm from './LinkForm.svelte'
  import MarkForm from './MarkForm.svelte'
  import PersonForm from './PersonForm.svelte'
  import RemoveForm from './RemoveForm.svelte'

  /** All that can be corrected on somebody, a line each: a form opens in its place. */
  interface Props {
    known: Known
    onopen: (id: string) => void
    /** The tree is not what the page shows any more; null when it was changed elsewhere. */
    onchanged: (saved: Saved | null) => Promise<void>
    onclose: () => void
  }
  let { known, onopen, onchanged, onclose }: Props = $props()

  /** As it goes back to the server, and as it can be shown. */
  let form = $state.raw<Form | null>(null)
  const shown = $derived(form && (clean(form) as Form))
  let entries = $state.raw<Entry[]>([])
  let problem = $state<string | null>(null)
  /** The line whose form is open. */
  let opened = $state<string | null>(null)
  let removing = $state(false)
  let stale = false
  let list: HTMLElement | null
  let title: HTMLElement

  /** Where each event is in their life, and who was there. */
  const life = $derived([...known.events, ...known.undated, ...known.leads.events])
  const events = $derived.by(() => {
    const place = ({ id }: EditedEvent) => life.findIndex((one) => one.id === id)
    return shown?.events.toSorted((a, b) => (place(a) + 1 || Infinity) - (place(b) + 1 || Infinity)) ?? []
  })
  const ADDS = $derived(
    shown
      ? [
          { key: 'event', name: 'Événement' },
          ...(hasParent(shown, 'father') ? [] : [{ key: 'father', name: 'Père' }]),
          ...(hasParent(shown, 'mother') ? [] : [{ key: 'mother', name: 'Mère' }]),
          { key: 'partner', name: 'Conjoint' },
          { key: 'child', name: 'Enfant' },
        ]
      : [],
  )
  const adding = $derived(ADDS.find((one) => opened === `add:${one.key}`)?.key)

  export async function load() {
    problem = null
    const asked = known.id
    try {
      const [found, index] = await Promise.all([loadForm(asked), loadIndex()])
      if (asked !== known.id) return
      form = found
      entries = readIndex(index)
    } catch (error) {
      problem = error instanceof ApiError ? error.message : 'Cette page a un problème.'
    }
  }
  onMount(() => {
    load()
    title.focus()
    // « Terminé » closes no form: what the page shows is read again all the same.
    return () => void (stale && onchanged(null))
  })

  const show = (key: string) =>
    leave(() => {
      close()
      opened = key
    })

  /** The keys go back to the line, or to the next one when it is gone. */
  async function close(saved: Saved | null = null) {
    const key = saved?.event ? `event:${saved.event}` : opened
    const lines = [...(list?.querySelectorAll<HTMLElement>('[data-line]') ?? [])]
    const from = list?.querySelector('form')
    const next = lines.find((one) => from && from.compareDocumentPosition(one) & Node.DOCUMENT_POSITION_FOLLOWING)?.dataset.line
    const changed = saved !== null || stale
    opened = null
    removing = stale = false
    // Both first: a line that moves loses the keys.
    if (changed) await Promise.all([onchanged(saved), load()])
    await tick()
    // Something else was opened, or all of it was left.
    if (opened !== null || !list) return
    const line = (one?: string | null) => one && list?.querySelector<HTMLElement>(`[data-line="${CSS.escape(one)}"]`)
    ;(line(key) || line(next) || title).focus()
  }

  /** Without going back to the line. */
  export function drop() {
    opened = null
    removing = false
  }

  /** One step back: the form, then all of it. */
  export function back() {
    leave(() => (opened === null ? onclose() : close()))
  }

  const FREED =
    ' Un acte y est attaché, et une personne confidentielle l’a vécu\u00a0: sans cet événement, une IA pourra lire l’acte. S’il la nomme, laissez l’événement.'
  const ways = { onsaved: (saved: Saved) => close(saved), onclose: () => close(), onstale: () => (stale = true) }
  const remove = () => leave(() => (removing = true))

  const others = (key: string) => life.find((one) => one.id === key)?.people ?? []
  /** Who else has it on their panel once it is taken off this one, or loses it too. */
  function sayRemoved(event: EditedEvent): string {
    const partners = shown!.couples.flatMap((one) => one.partner?.id ?? [])
    const there = others(event.id).filter((one) => !event.stays || !event.couple || !partners.includes(one.id))
    if (!there.length) return 'Les actes attachés restent dans l’arbre.'
    return event.stays ? `Il reste sur la fiche de ${names(there)}.` : `Il part aussi de la fiche de ${names(there)}.`
  }
  function sayEvent({ id, type }: EditedEvent): string {
    const role = roleName(life.find((one) => one.id === id)?.role ?? 'Primary')
    return `${eventName(type)}${role ? `, comme ${role.toLowerCase()}` : ''}`
  }
  const keyOf = (one: Tie) => `link:${one.link}:${one.role}:${one.person.id}`
</script>

{#snippet line(key: string, what: string, detail: string, proof?: Tie['proof'])}
  <Line {key} {detail} onclick={() => show(key)}>{what}{#if proof}{' '}<ProofTag {proof} />{/if}</Line>
{/snippet}

<div bind:this={list}>
  <h3 tabindex="-1" bind:this={title}>Modifier</h3>
  {#if problem}
    <p class="problem" role="alert">{problem} <button class="pill" onclick={load}>Réessayer</button></p>
  {/if}
  {#if form && shown}
    <p class="nothing">Touchez une ligne pour la corriger. Tout peut s’annuler.</p>
    {#if opened === 'person'}<PersonForm {form} {...ways} />{:else}
      {@render line('person', nameOf(shown), `Nom et sexe · ${SEXES[shown.sex].toLowerCase()}`)}
    {/if}
    {#if opened === 'private'}<MarkForm {known} {...ways} />{:else}
      {@render line(
        'private',
        known.private ? 'Fiche confidentielle' : 'Garder confidentielle',
        known.private ? 'Recherches bloquées. Vous pouvez lever la marque.' : 'Bloquer les recherches et les envois aux IA.',
      )}
    {/if}

    <h4 id="editing-add">Ajouter</h4>
    <div class="adds" role="group" aria-labelledby="editing-add">
      {#each ADDS as { key, name } (key)}
        <button class="pill" data-line="add:{key}" aria-expanded={adding === key} onclick={() => show(`add:${key}`)}>
          <Icon name="plus" /> {name}
        </button>
      {/each}
    </div>
    {#key adding}
      {#if adding === 'event'}<EventForm form={shown} event={null} {entries} {...ways} />
      {:else if adding}<LinkForm form={shown} as={adding as Place} {entries} {...ways} />{/if}
    {/key}

    {#if shown.parents.length}<h4>Parents</h4>{/if}
    {#each shown.parents as tie (keyOf(tie))}
      {const key = $derived(keyOf(tie))}
      {const called = $derived(tie.role === 'father' ? 'Père' : 'Mère')}
      {#if opened !== key}
        {@render line(key, fullName(tie.person), [called, relationName(tie.relation), tie.person.years].filter(Boolean).join(' · '), tie.proof)}
      {:else if removing}
        <RemoveForm
          title="Retirer ce lien ?"
          what="parent"
          where={{ link: tie.link, role: tie.role, person: form.id }}
          version={form.links}
          told="{fullName(tie.person)} ne sera plus {tie.role === 'father' ? 'son père' : 'sa mère'}. Les deux fiches restent dans l’arbre."
          {...ways}
        />
      {:else}
        <LinkForm form={shown} as={tie.role} {tie} {entries} {...ways} onremove={remove} onopen={() => onopen(tie.person.id)} />
      {/if}
    {/each}

    {#each shown.couples as couple (couple.id)}
      {const key = $derived(`couple:${couple.id}`)}
      <h4>{couple.partner ? 'En couple' : 'Avec une personne inconnue'}</h4>
      {#if couple.partner}
        {const partner = $derived(couple.partner)}
        {#if opened !== key}{@render line(key, coupleName(couple), partner.years)}
        {:else if couple.removable}
          <RemoveForm
            title="Retirer ce couple ?"
            what="couple"
            where={{ id: couple.id, person: form.id }}
            version={form.links}
            told="{fullName(partner)} ne sera plus en couple ici. Les deux fiches restent dans l’arbre."
            {...ways}
          />
        {:else}{@render elsewhere(partner.id, coupleName(couple), 'Ce couple a un enfant ou un événement : pour le retirer, retirez-les d’abord.')}{/if}
      {/if}
      {#each couple.children as tie (keyOf(tie))}
        {const key = $derived(keyOf(tie))}
        {#if opened !== key}
          {@render line(key, fullName(tie.person), ['Enfant', relationName(tie.relation), tie.person.years].filter(Boolean).join(' · '), tie.proof)}
        {:else if removing}
          <RemoveForm
            title="Retirer ce lien ?"
            what="parent"
            where={{ link: tie.link, role: tie.role, person: form.id }}
            version={form.links}
            told="{fullName(tie.person)} ne sera plus son enfant. Les deux fiches restent dans l’arbre."
            {...ways}
          />
        {:else}{@render elsewhere(tie.person.id, fullName(tie.person), 'Ses parents se corrigent sur sa fiche.', remove)}{/if}
      {/each}
    {/each}

    {#if events.length}<h4>Sa vie</h4>{/if}
    {#each events as event (event.id)}
      {const key = $derived(`event:${event.id}`)}
      {const detail = $derived([event.date, event.place, event.description].filter(Boolean).join(' · '))}
      {#if opened !== key}{@render line(key, sayEvent(event), detail, event.proof)}
      {:else if removing}
        <RemoveForm
          title="Retirer cet événement ?"
          what="event"
          where={{ id: event.id, person: form.id }}
          version={event.version}
          told="{[sayEvent(event), detail].filter(Boolean).join(' · ')}. {sayRemoved(event)}{event.holds ? FREED : ''}"
          {...ways}
        />
      {:else}
        <EventForm
          form={shown}
          event={form.events.find((one) => one.id === event.id)!}
          others={names(others(event.id))}
          {entries}
          {...ways}
          onremove={remove}
        />
      {/if}
    {/each}
  {:else if !problem}
    <p class="slow" role="status">Chargement…</p>
  {/if}
</div>

<!-- What is not corrected from here: where it is. -->
{#snippet elsewhere(id: string, name: string, why: string, onremove?: () => void)}
  <div class="elsewhere" role="group" aria-label={name}>
    <p><strong>{name}</strong></p>
    <p>{why}</p>
    <button class="pill" {@attach (element) => element.focus()} onclick={() => onopen(id)}>Ouvrir sa fiche</button>
    {#if onremove}<button class="pill" onclick={onremove}>Retirer ce lien</button>{/if}
    <button class="pill" onclick={() => close()}>Revenir</button>
  </div>
{/snippet}

<style>
  h3 {
    margin: 0 0 4px;
    font: 400 25px/1.2 var(--serif);
    letter-spacing: -0.01em;
    outline: none;
    scroll-margin-top: 90px;
  }

  h4 {
    margin: 24px 0 4px;
    font: 400 20px/1.2 var(--serif);
  }

  p {
    margin: 2px 0 10px;
    overflow-wrap: anywhere;
  }

  .nothing {
    color: var(--ink-soft);
  }

  .adds {
    display: flex;
    margin: 8px 0 0;
    flex-wrap: wrap;
    gap: 8px;
  }

  .pill {
    height: 44px;
    padding: 0 16px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
    box-shadow: none;
  }

  .adds .pill {
    gap: 6px;
  }

  .pill[aria-expanded='true'] {
    background: var(--ink);
    color: var(--surface);
  }

  .elsewhere {
    display: flex;
    margin: 0 -10px 8px;
    padding: 14px 16px;
    flex-wrap: wrap;
    gap: 8px;
    border-radius: 22px;
    background: color-mix(in srgb, var(--surface), var(--lift) 45%);
  }

  .elsewhere p {
    width: 100%;
    margin: 0;
  }

  .problem {
    color: var(--alert);
  }

  .problem .pill {
    color: var(--ink);
  }

  .slow {
    color: var(--ink-soft);
    animation: appear 200ms 500ms backwards;
  }

  @keyframes appear {
    from {
      opacity: 0;
    }
  }
</style>

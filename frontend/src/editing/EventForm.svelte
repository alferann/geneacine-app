<script lang="ts">
  import { untrack, type ComponentProps } from 'svelte'
  import { clean, saveEvent } from '../api'
  import { eventName } from '../person/known'
  import { wordsOf, type Entry } from '../search/search'
  import { Check } from './check.svelte'
  import Choice from './Choice.svelte'
  import DateField from './DateField.svelte'
  import EditForm from './EditForm.svelte'
  import { coupleName, EVENT, FOUND, pick, rebase, same, tells, typeChoices, type EditedEvent, type EventValues, type Form, type Preview } from './forms'
  import Suggest from './Suggest.svelte'

  interface Props extends Pick<ComponentProps<typeof EditForm>, 'onsaved' | 'onstale' | 'onclose'> {
    form: Form
    /** Null to add one. */
    event: EditedEvent | null
    /** Who else lived it: "Paul et Jeanne". */
    others?: string
    entries: Entry[]
    onremove?: () => void
  }
  let { form, event, others = '', entries, onremove, ...ways }: Props = $props()

  const NOTHING: EventValues = { type: '', date: '', place: '', place_id: null, description: '' }
  /** What was there when it was opened, whatever comes under it. */
  let base = $state.raw<EventValues & Partial<EditedEvent>>(untrack(() => event ?? NOTHING))
  let values = $state(untrack(() => pick(base, EVENT)))
  /** « L’acte dit bien cela ». */
  let sure = $state(false)
  /** Of whom, for a fact of two people. */
  let family = $state<string | undefined>(untrack(() => (form.couples.length === 1 ? form.couples[0].id : undefined)))
  let conflict = $state(false)
  let date = $state<DateField>()
  /** What the dates of the others say of this one, asked once as it is about to be saved. */
  const check = new Check<Preview>()

  const other = $derived(!same(pick(base, EVENT), values))
  const proved = $derived(base.proof === 'prouve')
  const ofTwo = $derived(!event && values.type !== '' && !form.types.person.includes(values.type))
  const coupleEvent = $derived(
    event !== null && (event.couple || (form.types.couple.includes(base.type) && !form.types.person.includes(base.type))),
  )
  const types = $derived(
    typeChoices(
      event ? form.types[coupleEvent ? 'couple' : 'person'] : [...form.types.person, ...(form.couples.length ? form.types.couple : [])],
      base.type,
    ),
  )
  const places = $derived(entries.filter((one) => one.kind === 'place'))
  const isNew = $derived.by(() => {
    const words = wordsOf(values.place).join(' ')
    return places.length > 0 && words !== '' && values.place !== base.place && !places.some((one) => wordsOf(one.label).join(' ') === words)
  })
  const rows = $derived.by(() => {
    const said = (one: EventValues) => [one.type && eventName(one.type), one.date, one.place, one.description]
    const [tree, yours] = [said(clean(pick(base, EVENT)) as EventValues), said(values)]
    return ['Type', 'Date', 'Lieu', 'Précision'].map((name, i) => ({ name, tree: tree[i], yours: yours[i] }))
  })

  function start(now: unknown) {
    const tree = now as EditedEvent
    values = rebase(pick(base, EVENT), $state.snapshot(values), pick(tree, EVENT))
    base = tree
    // It was saved, and only the answer was lost.
    if (same(pick(tree, EVENT), values) && (!sure || tree.proof === 'prouve')) ways.onsaved(FOUND)
    else conflict = true
  }

  const said = $derived(
    event ? { version: base.version, ...values, proof: sure ? 'prouve' : null } : { person: form.id, ...values, family: ofTwo ? family : null },
  )
  // Of something else than what was asked.
  $effect(() => {
    void said
    untrack(() => check.soon(null))
  })

  async function isNews(): Promise<boolean> {
    if (await date?.read()) return true
    const dated = values.date !== base.date || values.type !== base.type
    if (!dated) return false
    const found = await saveEvent(event?.id ?? null, said, true)
    if (JSON.stringify(found) === JSON.stringify(check.said)) return false
    check.said = found
    return tells(found)
  }
</script>

<EditForm
  title={event ? eventName(event.type) : 'Ajouter un événement'}
  typed={other || (sure && !proved)}
  missing={values.type === '' ? 'Choisissez un type.' : ofTwo && family === undefined ? 'Choisissez avec qui.' : ''}
  before={isNews}
  {check}
  conflict={conflict ? rows : null}
  onconflict={start}
  send={(confirmed) => saveEvent(event?.id ?? null, { ...said, confirmed })}
  more={onremove && remove}
  {...ways}
>
  <label class="field">
    Type
    <select bind:value={values.type}>
      {#if !base.type}<option value="" disabled>Choisir…</option>{/if}
      <optgroup label="Les plus courants">
        {#each types.common as { type, name } (type)}<option value={type}>{name}</option>{/each}
      </optgroup>
      <optgroup label="Les autres">
        {#each types.others as { type, name } (type)}<option value={type}>{name}</option>{/each}
      </optgroup>
    </select>
  </label>
  {#if ofTwo}
    <Choice legend="Avec" options={form.couples.map((one) => ({ value: one.id, name: coupleName(one) }))} bind:value={family} />
  {:else if !event && !form.couples.length}
    <p class="note">Pour un mariage, ajoutez d’abord le conjoint.</p>
  {/if}
  <DateField bind:value={values.date} base={base.date} bind:this={date} />
  <Suggest
    label="Lieu"
    bind:value={values.place}
    entries={places}
    note={isNew ? 'Ce lieu sera ajouté : une recherche le placera sur la carte.' : ''}
    oninput={() => (values.place_id = values.place === base.place ? base.place_id : null)}
    onchoose={(entry) => {
      values.place = entry.label
      values.place_id = entry.id
    }}
  />
  <label class="field">Précision<textarea rows="2" bind:value={values.description}></textarea></label>
  {#if base.cited && (!proved || other)}
    <label class="tick">
      <input type="checkbox" bind:checked={sure} />
      <span>
        L’acte dit bien cela
        <small>{proved ? 'Sinon, ce ne sera plus « prouvé » : l’acte reste attaché.' : 'Ce sera « prouvé » par l’acte déjà attaché.'}</small>
      </span>
    </label>
  {/if}
  {#if others}<p class="note">Cela change aussi pour {others}.</p>{/if}
</EditForm>

{#snippet remove()}
  <button type="button" class="quiet" onclick={onremove}>Retirer cet événement</button>
{/snippet}

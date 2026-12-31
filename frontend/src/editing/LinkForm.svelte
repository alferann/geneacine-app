<script lang="ts">
  import { untrack, type ComponentProps } from 'svelte'
  import { fullName, type Person, type Proof } from '../ancestry'
  import { clean, saveLink } from '../api'
  import ProofTag from '../person/ProofTag.svelte'
  import Face from '../portrait/Face.svelte'
  import type { Entry } from '../search/search'
  import { Check } from './check.svelte'
  import Choice from './Choice.svelte'
  import EditForm from './EditForm.svelte'
  import { coupleName, FOUND, linkNow, nameOf, names, type Form, type Links, type Place, type Preview, type Somebody, type Tie } from './forms'
  import Who from './Who.svelte'

  interface Props extends Pick<ComponentProps<typeof EditForm>, 'onsaved' | 'onstale' | 'onclose'> {
    form: Form
    /** What they are to the person of the form. */
    as: Place
    /** The parent who is there already: to replace them, or to say how sure it is. */
    tie?: Tie
    entries: Entry[]
    onopen?: () => void
    onremove?: () => void
  }
  let { form, as, tie, entries, onopen, onremove, ...ways }: Props = $props()

  const PLACES = {
    father: { add: 'Ajouter un père', is: 'Son père', row: 'Père' },
    mother: { add: 'Ajouter une mère', is: 'Sa mère', row: 'Mère' },
    partner: { add: 'Ajouter un conjoint ou une conjointe', is: '', row: 'En couple avec' },
    child: { add: 'Ajouter un enfant', is: '', row: 'Enfants' },
  }
  /** « Prouvé » needs a record that is attached to the link already. */
  const PROOFS = [
    { value: 'connu' as const, name: 'Je le sais' },
    ...(untrack(() => tie?.cited) ? [{ value: 'prouve' as const, name: 'L’acte dit bien cela' }] : []),
    { value: 'sans_source' as const, name: 'Rien ne le dit encore' },
  ]

  /** What was there when it was opened, whatever comes under it. */
  let base = $state.raw<Links>(untrack(() => form))
  let link = $state(untrack(() => tie?.link ?? null))
  let who = $state.raw<Somebody | null>(null)
  let called = $state('')
  let replacing = $state(untrack(() => !tie))
  const labelOf = (one?: Tie) => PROOFS.find(({ value }) => value === one?.proof)?.value
  let proof = $state<Proof | undefined>(untrack(() => (tie ? labelOf(tie) : 'sans_source')))
  /** The other parent of a child, null when nobody knows them. */
  const couples = $derived(form.couples.filter((one) => one.partner))
  let family = $state<string | null | undefined>(untrack(() => (couples.length === 0 ? null : couples.length === 1 ? couples[0].id : undefined)))
  let known = $state<string[]>([])
  let conflict = $state(false)
  const check = new Check<Preview>()

  const parent = $derived(as === 'father' || as === 'mother' ? as : null)
  const changed = $derived(replacing ? who !== null : proof !== labelOf(tie))
  const missing = $derived(
    replacing && !who ? 'Choisissez quelqu’un de l’arbre, ou créez sa fiche.' : as === 'child' && family === undefined ? 'Choisissez l’autre parent.' : '',
  )
  /** Those who become the parents of this child. */
  const parents = $derived.by(() => {
    const partner = couples.find((one) => one.id === family)?.partner
    return [{ ...form, called: nameOf(form) }, ...(partner ? [{ ...partner, called: fullName(partner) }] : [])]
  })

  const what = $derived(parent ? 'parent' : as === 'child' ? 'child' : 'couple')
  const said = $derived.by(() => {
    if (!changed || missing) return null
    const all = { person: form.id, version: base.links, who: who ?? { id: tie!.person.id } }
    if (parent) return { ...all, role: parent, link, proof: proof ?? 'sans_source' }
    return as === 'child' ? { ...all, family, known: known.filter((one) => parents.some(({ id }) => id === one)) } : all
  })
  $effect(() => {
    const asked = said
    // Somebody who is chosen is not being typed.
    untrack(() => check.soon(asked && (() => saveLink(what, asked, true)), who && 'id' in who ? 0 : 500))
  })

  const rows = $derived.by(() => {
    const { parents, couples } = base
    const there = parent
      ? parents.filter((one) => one.role === parent).map((one) => one.person)
      : as === 'child'
        ? couples.flatMap((one) => one.children.map((child) => child.person))
        : couples.flatMap((one) => one.partner ?? [])
    return [{ name: PLACES[as].row, tree: names(there), yours: called || (tie ? fullName(tie.person) : '') }]
  })

  /** Whom a first try may have added, when only its answer was lost: a second one would
   * be a second person. */
  function addedSince(now: Links): { id: string; link?: number; proof?: string } | undefined {
    const all = (one: Links): { id: string; person: Person; link?: number; proof?: string }[] =>
      as === 'partner'
        ? one.couples.flatMap(({ partner }) => (partner ? [{ id: partner.id, person: partner }] : []))
        : (parent ? one.parents.filter(({ role }) => role === parent) : one.couples.flatMap(({ children }) => children)).map(
            ({ link, proof, person }) => ({ id: person.id, person, link, proof }),
          )
    const before = all(base)
    const wanted = who ?? { id: tie!.person.id }
    const plain = (said: string) => said.normalize('NFC').replace(/\s+/g, ' ').trim()
    return all(now).find(
      ({ id, person, proof }) =>
        ('id' in wanted ? id === wanted.id : plain(fullName(person)) === plain(nameOf(wanted))) &&
        !before.some((old) => old.id === id && old.proof === proof),
    )
  }

  function start(now: unknown) {
    const found = addedSince(clean(now) as Links)
    const label = parent ? (proof ?? 'sans_source') : known.includes(form.id) ? 'connu' : 'sans_source'
    if (found && (as === 'partner' || found.proof === label)) return ways.onsaved(FOUND)
    // Only what was said of it changed since.
    if (found && who) who = { id: found.id }
    if (parent) link = found?.link ?? linkNow(base, now as Links, parent, link)
    base = clean(now) as Links
    conflict = true
  }
  const theirs = (one: { sex: string }) => (one.sex === 'F' ? 'sa mère' : one.sex === 'M' ? 'son père' : 'son parent')
</script>

<EditForm
  title={tie ? PLACES[as].is : PLACES[as].add}
  typed={changed}
  {missing}
  {check}
  conflict={conflict ? rows : null}
  send={(confirmed) => saveLink(what, { ...said, confirmed })}
  onconflict={start}
  more={tie && more}
  {...ways}
>
  {#if tie && !replacing}
    <p class="now"><Face person={tie.person} /> <span>{fullName(tie.person)} <small>{tie.person.years}</small></span> <ProofTag proof={tie.proof} /></p>
  {:else}
    {#if tie}<p class="note">À la place de {fullName(tie.person)}.</p>{/if}
    <Who
      bind:who
      bind:called
      entries={entries.filter((one) => one.kind === 'person' && one.id !== form.id && one.id !== tie?.person.id)}
      sex={as === 'father' ? 'M' : as === 'mother' ? 'F' : undefined}
    />
  {/if}
  {#if parent && (who || !replacing)}
    <Choice legend="Comment le savez-vous ?" options={PROOFS} bind:value={proof} />
  {/if}
  {#if as === 'child' && who}
    {#if couples.length}
      <Choice
        legend="L’autre parent"
        options={[...couples.map((one) => ({ value: one.id, name: coupleName(one) })), { value: null, name: 'Pas connu' }]}
        bind:value={family}
      />
    {/if}
    {#each family === undefined ? [] : parents as one (one.id)}
      <label class="tick">
        <input type="checkbox" value={one.id} bind:group={known} />
        <span>Je sais que {one.called} est {theirs(one)}</span>
      </label>
    {/each}
  {/if}
</EditForm>

{#snippet more()}
  {#if !replacing && tie?.proof !== 'candidat'}
    <button
      type="button"
      class="quiet"
      onclick={() => {
        replacing = true
        proof = 'sans_source'
      }}>Mettre quelqu’un d’autre</button
    >
  {/if}
  <button type="button" class="quiet" onclick={onopen}>Ouvrir sa fiche</button>
  <button type="button" class="quiet" onclick={onremove}>Retirer ce lien</button>
{/snippet}

<style>
  .now {
    --face: 40px;
    display: flex;
    margin: 0;
    align-items: center;
    gap: 12px;
  }

  small {
    color: var(--ink-soft);
    font-size: 13px;
  }
</style>

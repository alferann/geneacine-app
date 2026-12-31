<script lang="ts">
  import { untrack, type ComponentProps } from 'svelte'
  import { clean, savePerson } from '../api'
  import EditForm from './EditForm.svelte'
  import { FOUND, NAME, pick, rebase, same, SEXES, type Form, type Name } from './forms'
  import NameFields from './NameFields.svelte'

  type Ways = Pick<ComponentProps<typeof EditForm>, 'onsaved' | 'onstale' | 'onclose'>
  let { form, ...ways }: { form: Form } & Ways = $props()

  /** What was there when it was opened, whatever comes under it. */
  let base = $state.raw<Name & { version: string }>(untrack(() => form))
  let name = $state(untrack(() => pick(form, NAME)))
  let conflict = $state(false)

  const rows = $derived.by(() => {
    const [tree, yours] = [clean(pick(base, NAME)) as Name, name]
    const said = (one: Name) => [one.given, one.call, one.prefix, one.surname, SEXES[one.sex]]
    return ['Prénoms', 'Prénom usuel', 'Particule', 'Nom', 'Sexe'].map((row, i) => ({ name: row, tree: said(tree)[i], yours: said(yours)[i] }))
  })

  function start(now: unknown) {
    const tree = now as Form
    name = rebase(pick(base, NAME), $state.snapshot(name), pick(tree, NAME))
    base = tree
    // It was saved, and only the answer was lost.
    if (same(pick(tree, NAME), name)) ways.onsaved(FOUND)
    else conflict = true
  }
</script>

<EditForm
  title="Nom et sexe"
  typed={!same(pick(base, NAME), name)}
  conflict={conflict ? rows : null}
  send={(confirmed) => savePerson(form.id, { version: base.version, ...name, confirmed })}
  onconflict={start}
  {...ways}
>
  <NameFields bind:name />
</EditForm>

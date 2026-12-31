<script lang="ts">
  import { untrack, type ComponentProps } from 'svelte'
  import { saveKind } from '../api'
  import Choice from '../editing/Choice.svelte'
  import EditForm from '../editing/EditForm.svelte'
  import { KIND, type Kind } from '../gallery/library'
  import type { DocumentForm } from './filing'

  /** What a document is. It is not in the tree: saving it again is what takes it back. */
  interface Props extends Pick<ComponentProps<typeof EditForm>, 'onsaved' | 'onstale' | 'onclose'> {
    form: DocumentForm
  }
  let { form, ...ways }: Props = $props()

  /** What was there when it was opened, whatever comes under it. */
  let base = $state.raw(untrack(() => form))
  let kind = $state<Kind>(untrack(() => form.kind ?? form.automatic))
  let conflict = $state(false)
  let automatic = $state(false)

  const known = $derived(base.kind ?? base.automatic)

  async function send() {
    const [before, after] = [base.kind, automatic ? null : kind]
    automatic = false
    await saveKind(base.id, after, before)
    return { undo: '', back: () => saveKind(base.id, before, after) }
  }

  function start(now: unknown) {
    base = now as DocumentForm
    if (known === kind) ways.onclose()
    else conflict = true
  }
</script>

<EditForm
  title="Type"
  typed={kind !== known}
  changed={automatic || kind !== known}
  conflict={conflict ? [{ name: 'Type', tree: KIND[known], yours: KIND[kind] }] : null}
  onconflict={start}
  {send}
  more={base.kind ? more : undefined}
  {...ways}
>
  <Choice legend="Ce document est" options={Object.entries(KIND).map(([value, name]) => ({ value: value as Kind, name }))} bind:value={kind} />
</EditForm>

{#snippet more()}
  <button class="quiet" onclick={() => (automatic = true)}>Revenir au calcul automatique : {KIND[base.automatic].toLowerCase()}</button>
{/snippet}

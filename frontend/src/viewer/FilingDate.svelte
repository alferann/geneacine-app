<script lang="ts">
  import { untrack, type ComponentProps } from 'svelte'
  import { clean, saveDocumentDate } from '../api'
  import DateField from '../editing/DateField.svelte'
  import EditForm from '../editing/EditForm.svelte'
  import { whenOf, type Detail } from '../gallery/library'
  import type { DocumentForm } from './filing'

  /** The date of a document itself: those of its source and of its event do not change. */
  interface Props extends Pick<ComponentProps<typeof EditForm>, 'onsaved' | 'onstale' | 'onclose'> {
    form: DocumentForm
    detail: Detail
  }
  let { form, detail, ...ways }: Props = $props()

  /** What was there when it was opened, whatever comes under it. */
  let base = $state.raw(untrack(() => form))
  let value = $state(untrack(() => form.date))
  let conflict = $state(false)
  let automatic = $state(false)
  let field = $state<DateField>()

  async function send() {
    const date = automatic ? null : value
    automatic = false
    return saveDocumentDate(base.id, { version: base.version, date })
  }

  function start(now: unknown) {
    const tree = now as DocumentForm
    // Something else of it changed: the date is still the one that was shown.
    if (value === base.date) value = tree.date
    base = tree
    if (value === tree.date) ways.onclose()
    else conflict = true
  }
</script>

<EditForm
  title="Date du document"
  typed={value !== base.date}
  changed={automatic || value !== base.date}
  before={async () => !automatic && ((await field?.read()) ?? false)}
  conflict={conflict ? [{ name: 'Date', tree: clean(base.date) as string, yours: value }] : null}
  onconflict={start}
  {send}
  more={base.corrected ? more : undefined}
  {...ways}
>
  <DateField bind:value base={base.date} bind:this={field} />
  <p class="note">
    {#if detail.dated && detail.dated !== 'document'}Sans date à lui, il prend celle qui le dit le mieux ({whenOf(detail)}).{/if}
    La date de sa source et celles des événements ne changent pas.
  </p>
</EditForm>

{#snippet more()}
  <button class="quiet" onclick={() => (automatic = true)}>
    Revenir au calcul automatique{base.first_date && ` : ${clean(base.first_date)}`}
  </button>
{/snippet}

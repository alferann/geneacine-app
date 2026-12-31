<script lang="ts">
  import { untrack, type ComponentProps } from 'svelte'
  import { takeOff } from '../api'
  import { Check } from './check.svelte'
  import EditForm from './EditForm.svelte'
  import type { EditedEvent, Links, Preview, Said } from './forms'

  /** Before something is taken off: what it is, and what goes or stays with it. */
  interface Props extends Pick<ComponentProps<typeof EditForm>, 'onsaved' | 'onstale' | 'onclose'> {
    title: string
    act?: string
    what: 'event' | 'parent' | 'couple' | 'document' | 'document/person'
    /** Which one, with the person of the form. */
    where: Said
    version: string
    /** What is known without asking. */
    told: string
    /** Until when it can come back. */
    back?: string
  }
  let { title, act = 'Retirer', what, where, version, told, back = 'Vous pourrez l’annuler.', ...ways }: Props = $props()

  let from = $state(untrack(() => version))
  let changed = $state(false)
  const check = new Check<Preview>()
  $effect(() => {
    const asked = { ...where, version: from }
    if (what === 'parent' || what === 'couple') untrack(() => check.soon(() => takeOff(what, asked, true), 0))
  })
</script>

<EditForm
  {title}
  {act}
  typed={false}
  changed
  {check}
  send={(confirmed) => takeOff(what, { ...where, version: from, confirmed })}
  onconflict={(now) => {
    const { links, version } = now as Partial<Links & EditedEvent>
    from = (links ?? version)!
    changed = true
  }}
  {...ways}
>
  {#if changed}<p class="note" role="alert">L’arbre a changé entre-temps. Relisez avant de continuer.</p>{/if}
  <p>{told} {back}</p>
</EditForm>

<style>
  p {
    margin: 0;
    overflow-wrap: anywhere;
  }
</style>

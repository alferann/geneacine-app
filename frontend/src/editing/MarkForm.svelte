<script lang="ts">
  import { untrack, type ComponentProps } from 'svelte'
  import { markPerson } from '../api'
  import type { Known } from '../person/known'
  import EditForm from './EditForm.svelte'
  import { LIFTED } from './forms'

  /** Keep somebody confidential, or not any more: what that changes is said before. */
  type Ways = Pick<ComponentProps<typeof EditForm>, 'onsaved' | 'onstale' | 'onclose'>
  let { known, ...ways }: { known: Known } & Ways = $props()

  /** As it was when it was opened. */
  const kept = untrack(() => known.private)
</script>

<EditForm
  title={kept ? 'Ne plus garder confidentielle ?' : 'Garder confidentielle ?'}
  act={kept ? 'Lever la marque' : 'Garder confidentielle'}
  typed={false}
  changed
  send={() => markPerson(known.id, !kept)}
  onconflict={() => {}}
  {...ways}
>
  {#if kept}
    <p>{LIFTED}</p>
  {:else}
    <p>
      Cette fiche ne partira plus vers aucune IA, recherches comprises. Ses événements, ses documents et les textes qui nomment cette personne
      ne seront plus envoyés aux IA ni aux sites.
    </p>
    <p class="note">Les recherches sur cette personne s’arrêteront. Ce qui est déjà parti ne peut pas être effacé à distance.</p>
  {/if}
</EditForm>

<style>
  p {
    margin: 0;
    overflow-wrap: anywhere;
  }
</style>

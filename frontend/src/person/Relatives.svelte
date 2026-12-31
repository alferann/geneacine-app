<script lang="ts">
  import { PROOFS } from '../ancestry'
  import { parentName, relationName, say, siblingName, UNIONS, type Known } from './known'
  import Leads from './Leads.svelte'
  import PersonRow from './PersonRow.svelte'

  interface Props {
    known: Known
    onopen: (id: string) => void
    ondocument: (id: string) => void
  }
  let { known, onopen, ondocument }: Props = $props()

  const join = (...said: string[]) => said.filter(Boolean).join(' · ')
</script>

<h3>Parents</h3>
<ul>
  {#each known.family.parents as person}
    <li><PersonRow {person} detail={join(parentName(person, known.family.parents), PROOFS[person.proof])} {onopen} /></li>
  {:else}
    <li class="nothing">Aucun parent connu.</li>
  {/each}
</ul>
{#if known.family.siblings.length}
  <h3>Frères et sœurs</h3>
  <ul>
    {#each known.family.siblings as person}
      <li><PersonRow {person} detail={siblingName(person)} {onopen} /></li>
    {/each}
  </ul>
{/if}
{#each known.family.unions as { type, partner, children }}
  <h3>{partner ? 'En couple' : 'Avec une personne inconnue'}</h3>
  <ul>
    {#if partner}<li><PersonRow person={partner} detail={say(UNIONS, type)} {onopen} /></li>{/if}
    {#if children.length}
      <li class="children">
        <h4>{children.length} enfant{children.length > 1 ? 's' : ''}</h4>
        <ul>
          {#each children as person}
            <li><PersonRow {person} detail={join(relationName(person.relation), PROOFS[person.proof])} {onopen} /></li>
          {/each}
        </ul>
      </li>
    {/if}
  </ul>
{/each}
<Leads leads={known.leads} {onopen} {ondocument} />

<style>
  ul {
    margin: 0 -10px;
  }

  .nothing {
    padding: 0 10px;
  }

  .children {
    padding-left: 30px;
  }

  h4 {
    margin: 0;
    padding: 8px 10px 2px;
    color: var(--ink-soft);
    font-size: 13px;
    font-weight: 400;
  }
</style>

<script lang="ts">
  import EventItem from './EventItem.svelte'
  import type { Known } from './known'
  import PersonRow from './PersonRow.svelte'

  interface Props {
    leads: Known['leads']
    onopen: (id: string) => void
    ondocument: (id: string) => void
  }
  let { leads, onopen, ondocument }: Props = $props()

  const AS = { father: 'père possible', mother: 'mère possible', child: 'enfant possible' }
</script>

{#if leads.events.length || leads.people.length}
  <section class="leads" tabindex="-1" aria-labelledby="leads">
    <h3 id="leads">Pistes</h3>
    <p>Hors de l’arbre : rien ne prouve encore qu’il s’agit des bonnes personnes.</p>
    <ul>
      {#each leads.people as person}
        <li>
          <PersonRow
            {person}
            detail={AS[person.as]}
            {onopen}
          />
        </li>
      {/each}
      {#each leads.events as event}<li class="event"><EventItem {event} {onopen} {ondocument} /></li>{/each}
    </ul>
  </section>
{/if}

<style>
  .leads {
    margin-top: 30px;
    padding: 18px 20px;
    border: 1.5px dashed color-mix(in srgb, var(--ink-soft), transparent 50%);
    border-radius: 22px;
    /* Under the bar and the tabs of the panel. */
    scroll-margin-top: 132px;
  }

  .leads h3 {
    margin: 0 0 4px;
  }

  .leads > p {
    color: var(--ink-soft);
    font-size: 13.5px;
  }

  .leads > ul {
    margin: 8px -10px 0;
  }

  .leads .event {
    padding: 8px 10px;
  }
</style>

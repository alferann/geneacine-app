<script lang="ts">
  import { fullName } from '../ancestry'
  import Documents from './Documents.svelte'
  import { companions, eventName, roleName, type LifeEvent } from './known'
  import Linked from './Linked.svelte'
  import ProofTag from './ProofTag.svelte'

  interface Props {
    event: LifeEvent
    /** Under a heading that says it once for all. */
    undated?: boolean
    onopen: (id: string) => void
    ondocument: (id: string) => void
  }
  let { event, undated = false, onopen, ondocument }: Props = $props()

  const when = $derived([event.date || (undated ? '' : 'Date inconnue'), event.place].filter(Boolean).join(' · '))
  const role = $derived(roleName(event.role))
</script>

{#if when}<p class="when">{when}</p>{/if}
<h4>
  {eventName(event.type)}{role ? (event.role === 'Unknown' ? ', rôle inconnu' : `, comme ${role.toLowerCase()}`) : ''}
  <ProofTag proof={event.proof} />
  {#if event.other}<span class="other">autre version</span>{/if}
</h4>
{#if event.description}<p><Linked text={event.description} /></p>{/if}
{#each companions(event) as [label, people]}
  <p>
    {label}{#each people as one, i}{i ? ', ' : ''}<button onclick={() => onopen(one.id)}>{fullName(one)}</button
      >{/each}
  </p>
{/each}
{#if event.documents.length}<Documents documents={event.documents} {ondocument} />{/if}

<style>
  p {
    margin: 2px 0;
    overflow-wrap: anywhere;
  }

  p:first-letter {
    text-transform: uppercase;
  }

  .when {
    color: var(--ink-soft);
    font-size: 13.5px;
  }

  h4 {
    margin: 2px 0;
    font-size: 15px;
    font-weight: 600;
  }

  h4 > :global(span) {
    margin-left: 4px;
  }

  .other {
    color: var(--alert);
    font-size: 12px;
    font-weight: 400;
    white-space: nowrap;
  }

  /* High enough for a finger. */
  p button {
    min-height: 32px;
    padding: 0;
    border: 0;
    background: none;
    text-align: left;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }

  p button:hover {
    text-decoration-color: currentColor;
  }
</style>

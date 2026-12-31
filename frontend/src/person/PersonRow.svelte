<script lang="ts">
  import { fullName, type Person } from '../ancestry'
  import Face from '../portrait/Face.svelte'

  interface Props {
    person: Person
    /** Beside the years: how they are related, how sure it is. */
    detail?: string
    onopen: (id: string) => void
  }
  let { person, detail = '', onopen }: Props = $props()
</script>

<button onclick={() => onopen(person.id)}>
  <Face {person} />
  <span>
    {fullName(person)}
    <small>{[person.years, detail].filter(Boolean).join(' · ')}</small>
  </span>
</button>

<style>
  button {
    display: flex;
    width: 100%;
    padding: 8px 10px;
    align-items: center;
    gap: 14px;
    border: 0;
    border-radius: 18px;
    background: none;
    text-align: left;
    overflow-wrap: anywhere;
  }

  button:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }

  small {
    display: block;
    color: var(--ink-soft);
    font-size: 13px;
  }
</style>

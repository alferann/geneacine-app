<script lang="ts">
  /** The tree changed while something was typed: both, side by side. */
  let { rows }: { rows: { name: string; tree: string; yours: string }[] } = $props()
</script>

<div class="compare">
  <p role="alert">L’arbre a changé pendant votre saisie. Rien n’est enregistré : comparez, puis choisissez.</p>
  <table>
    <thead>
      <tr><td></td><th scope="col">Dans l’arbre</th><th scope="col">Votre saisie</th></tr>
    </thead>
    <tbody>
      {#each rows.filter((one) => one.tree || one.yours) as { name, tree, yours }}
        <tr class={{ other: tree !== yours }}>
          <th scope="row">{name}</th>
          <td>{tree || 'rien'}</td>
          <td>{yours || 'rien'}</td>
        </tr>
      {/each}
    </tbody>
  </table>
</div>

<style>
  .compare {
    margin-bottom: 14px;
    padding: 12px 14px;
    border-radius: 16px;
    background: color-mix(in srgb, var(--surface), var(--grandparent-1) 35%);
    font-size: 14px;
  }

  p {
    margin: 0 0 8px;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }

  th,
  td {
    padding: 5px 6px 5px 0;
    font-weight: 400;
    text-align: left;
    vertical-align: top;
    overflow-wrap: anywhere;
  }

  th {
    color: color-mix(in srgb, var(--ink), var(--ink-soft) 60%);
    font-size: 13px;
  }

  .other td {
    font-weight: 600;
  }

  tbody tr {
    border-top: 1px solid color-mix(in srgb, var(--ink), transparent 85%);
  }
</style>

<script lang="ts" generics="T extends string | null">
  /** One answer among a few, all in sight. */
  interface Props {
    legend: string
    options: { value: T; name: string }[]
    /** Undefined until the user says it. */
    value: T | undefined
  }
  let { legend, options, value = $bindable() }: Props = $props()

  const uid = $props.id()
</script>

<fieldset>
  <legend>{legend}</legend>
  {#each options as one (one.value)}
    <label><input type="radio" name={uid} value={one.value} bind:group={value} /><span>{one.name}</span></label>
  {/each}
</fieldset>

<style>
  fieldset {
    display: flex;
    min-width: 0;
    margin: 0;
    padding: 0;
    flex-wrap: wrap;
    gap: 6px;
    border: 0;
  }

  label {
    position: relative;
    display: grid;
    min-height: 44px;
    padding: 6px 16px;
    align-items: center;
    border: 1px solid color-mix(in srgb, var(--ink-soft), transparent 60%);
    border-radius: 22px;
    font-size: 14px;
    overflow-wrap: anywhere;
    cursor: pointer;
  }

  label:has(:checked) {
    border-color: var(--ink);
    background: var(--ink);
    color: var(--surface);
  }

  label:has(:focus-visible) {
    outline: 2px solid var(--ink);
    outline-offset: 2px;
  }

  input {
    position: absolute;
    inset: 0;
    margin: 0;
    opacity: 0;
    cursor: pointer;
  }
</style>

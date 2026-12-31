<script lang="ts">
  import type { Snippet } from 'svelte'
  import Icon from '../Icon.svelte'

  /** One thing that can be corrected: its form opens in its place. */
  interface Props {
    /** What finds it again, once its form is closed. */
    key: string
    detail: string
    onclick: () => void
    children: Snippet
  }
  let { key, detail, onclick, children }: Props = $props()
</script>

<button class="line" data-line={key} {onclick}>
  <span>{@render children()}{#if detail}<small>{detail}</small>{/if}</span>
  <Icon name="edit" />
</button>

<style>
  .line {
    display: flex;
    width: calc(100% + 20px);
    min-height: 52px;
    margin: 0 -10px 4px;
    padding: 8px 14px 8px 10px;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    border: 0;
    border-radius: 16px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 32%);
    text-align: left;
    overflow-wrap: anywhere;
    scroll-margin: 90px 0;
  }

  .line:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 75%);
  }

  .line > span {
    min-width: 0;
  }

  .line > :global(svg) {
    color: var(--ink-soft);
  }

  small {
    display: block;
    color: var(--ink-soft);
    font-size: 13px;
  }
</style>

<script lang="ts">
  import type { Snippet } from 'svelte'
  import Icon from '../Icon.svelte'

  /** Something to read over the controls of the fan, and the button that opens it. */
  interface Props {
    label: string
    title: string
    /** Under the title. */
    why?: string
    open: boolean
    ontoggle: () => void
    /** What takes the keys once it is closed by them: the button, without it. */
    back?: () => HTMLElement | null
    /** On the left, small: what it is about stays in sight. */
    beside?: boolean
    onleft?: boolean
    children: Snippet
  }
  let { label, title, why, open = $bindable(), ontoggle, back, beside = false, onleft = false, children }: Props = $props()

  let box: HTMLElement
  let opener: HTMLElement
  let list = $state<HTMLElement>()
  let height = $state(0)
  let titleHeight = $state(0)
  const uid = $props.id()

  /** Something else is said there: from its start. */
  export function focus() {
    list?.focus()
    list?.scrollTo(0, 0)
  }

  /** The height that it takes, right now. */
  export const measure = () => list?.offsetHeight ?? 0

  function close() {
    open = false
    ;(back?.() ?? opener).focus()
  }

  function leave(event: FocusEvent) {
    const to = event.relatedTarget as Element | null
    // Nowhere: the mouse is pressing on something. The search gives the keys back here.
    if (to && !box.contains(to) && !to.closest('dialog')) open = false
  }

  function key(event: KeyboardEvent) {
    if (!open || event.key !== 'Escape') return
    event.preventDefault()
    close()
  }
</script>

<svelte:window onpointerdown={(event) => box.contains(event.target as Node) || (open = false)} />

<div class="box" role="presentation" bind:this={box} onfocusout={leave} onkeydown={key}>
  <button class="opener" aria-expanded={open} bind:this={opener} onclick={ontoggle}>{label}</button>
  {#if open}
    <div
      class={['list', { beside, onleft }]}
      role="dialog"
      aria-labelledby="{uid}-title"
      aria-describedby={why && `${uid}-why`}
      tabindex="-1"
      bind:this={list}
      bind:offsetHeight={height}
      {@attach (list) => list.focus()}
    >
      <div class={["top", { long: titleHeight > height / 2 }]} bind:offsetHeight={titleHeight}>
        <h2 id="{uid}-title">{title}</h2>
        <button class="close" aria-label="Fermer" onclick={close}><Icon name="close" /></button>
      </div>
      {#if why}<p id="{uid}-why">{why}</p>{/if}
      {@render children()}
    </div>
  {/if}
</div>

<style>
  /* As far from the end of the legend as from its top. */
  .box {
    margin-right: -9px;
  }

  button {
    border: 0;
    background: none;
  }

  .opener {
    display: inline-flex;
    min-height: 36px;
    padding: 0 14px;
    flex: none;
    align-items: center;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 70%);
    color: var(--ink);
    white-space: nowrap;
  }

  .opener:hover {
    background: var(--surface-active);
  }

  .list {
    position: absolute;
    z-index: 1;
    right: 0;
    bottom: calc(100% + 10px);
    width: 520px;
    /* Under the header, over the legend and the controls. */
    max-height: min(600px, 100dvh - 290px);
    padding: 0 18px 10px;
    overflow: hidden auto;
    border-radius: 22px;
    background: var(--surface);
    box-shadow: var(--shadow-menu);
    color: var(--ink);
    font-size: 14px;
    outline: none;
    overscroll-behavior: contain;
    /* What the keys reach is not under the title. */
    scroll-padding: 60px 0 12px;
    scrollbar-color: var(--surface-active) transparent;
    scrollbar-width: thin;
    white-space: normal;
  }

  .beside {
    width: 380px;
  }

  .onleft {
    position: fixed;
    right: auto;
    bottom: calc(var(--edge) + 60px);
    left: var(--edge);
  }

  .top {
    position: sticky;
    z-index: 1;
    top: 0;
    display: flex;
    margin-right: -10px;
    padding: 8px 0 2px;
    align-items: center;
    justify-content: space-between;
    background: var(--surface);
  }

  /* A long quotation must scroll away so the evidence and actions are reachable. */
  .top.long {
    position: static;
  }

  h2 {
    margin: 0;
    font: 400 22px/1.2 var(--serif);
    letter-spacing: -0.01em;
    overflow-wrap: anywhere;
  }

  p {
    margin: 0;
    color: var(--ink-soft);
    font-size: 13px;
  }

  .close {
    display: grid;
    width: 44px;
    height: 44px;
    padding: 0;
    flex: none;
    align-self: start;
    place-items: center;
    border-radius: 50%;
  }

  .close:hover {
    background: var(--surface-active);
  }

  /* All the room there is, over the controls. */
  :global(.tight) .list {
    position: fixed;
    right: calc(var(--edge) + var(--covered));
    bottom: var(--edge);
    left: var(--edge);
    width: auto;
    max-width: 520px;
    max-height: calc(100dvh - 2 * var(--edge));
    margin-left: auto;
  }

  @media (max-height: 640px) {
    .list {
      position: fixed;
      right: calc(var(--edge) + var(--covered));
      bottom: var(--edge);
      max-height: calc(100dvh - 2 * var(--edge));
    }

    .onleft {
      right: auto;
    }
  }

  /* The cell stays in sight over it. */
  :global(.tight) .beside {
    max-height: 55dvh;
  }

  :global(.tight) .box {
    margin-right: 0;
  }

  :global(.tight) .opener {
    min-height: 44px;
  }
</style>

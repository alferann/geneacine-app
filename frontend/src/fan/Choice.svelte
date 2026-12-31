<script lang="ts" generics="T">
  import type { Snippet } from 'svelte'
  import { cssOf, type Tint } from '../colours'
  import Icon from '../Icon.svelte'

  /** A control that opens a short list, one of which is chosen. */
  interface Props {
    /** What is chosen, said to those who do not see it. */
    legend: string
    /** `tint` is the colour it has on the page. */
    options: { value: T; label: string; tint?: Tint }[]
    value: T
    onchange: (value: T) => void
    /** Once the menu closes on a choice, to take the keys. */
    onchosen?: (value: T) => void
    /** The name of the button, when `children` do not say it. */
    label?: string
    /** What the menu has under the choices. It is then the one of the page: its legend is
     * seen, and it opens downwards. */
    more?: Snippet
    children: Snippet
  }
  let { legend, options, value, onchange, onchosen, label, more, children }: Props = $props()

  const uid = $props.id()
  let open = $state(false)
  let box: HTMLElement

  function leave(event: FocusEvent) {
    // Nowhere: the mouse is pressing on a choice.
    if (event.relatedTarget && !box.contains(event.relatedTarget as Node)) open = false
  }

  // The arrows choose and leave the menu open; a click closes it, once it has chosen.
  function key(event: KeyboardEvent) {
    if (!open || (event.key !== 'Escape' && !(event.key === 'Enter' && event.target instanceof HTMLInputElement))) return
    event.preventDefault()
    close(event.key === 'Enter')
  }

  function click(event: MouseEvent) {
    // Not on the radio: a browser may forward the click of its label as one of the keyboard, whose detail is 0.
    if (!open || !event.detail) return
    if (event.target instanceof Element && event.target.closest('.menu > fieldset > label')) {
      setTimeout(() => close(true))
    }
  }

  /** The keys go to what was chosen, or back to the button. */
  function close(chosen: boolean) {
    if (!open) return
    open = false
    if (chosen && onchosen) onchosen(value)
    else box.querySelector('button')?.focus()
  }

  function start(menu: HTMLElement) {
    menu.querySelector<HTMLElement>('input:checked')?.focus()
  }
</script>

<svelte:window onpointerdown={(event) => box.contains(event.target as Node) || (open = false)} />

<div class="box" role="presentation" bind:this={box} onfocusout={leave} onkeydown={key} onclick={click}>
  <button class="pill" aria-expanded={open} aria-label={label} title={label} onclick={() => (open = !open)}>
    {@render children()}
  </button>
  {#if open}
    <div class={['menu', { down: more }]} {@attach start}>
      <fieldset>
        <legend class={{ unseen: !more }}>{legend}</legend>
        {#each options as option (option.value)}
          <label>
            <input
              type="radio"
              class="unseen"
              name={uid}
              checked={option.value === value}
              onchange={() => onchange(option.value)}
            />
            {#if option.tint}<i style:background={cssOf(option.tint)}></i>{/if}
            <span>{option.label}</span>
            {#if option.value === value}<Icon name="check" />{/if}
          </label>
        {/each}
      </fieldset>
      {@render more?.()}
    </div>
  {/if}
</div>

<style>
  .box {
    position: relative;
  }

  .menu {
    position: absolute;
    right: 0;
    bottom: calc(100% + 10px);
    width: max-content;
    min-width: 170px;
    max-width: calc(100vw - var(--covered) - 2 * var(--edge));
    max-height: min(440px, 60vh);
    padding: 6px;
    overflow-y: auto;
    border-radius: 22px;
    background: var(--surface);
    box-shadow: var(--shadow-menu);
    font-size: 14px;
  }

  fieldset {
    margin: 0;
    padding: 0;
    border: 0;
  }

  legend:not(.unseen) {
    padding: 6px 12px 4px;
    color: var(--ink-soft);
    font-size: 13px;
  }

  label {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 7px 12px;
    border-radius: 16px;
    cursor: pointer;
  }

  i {
    width: 11px;
    height: 11px;
    margin-right: 9px;
    flex: none;
    border-radius: 50%;
  }

  i + span {
    margin-right: auto;
  }

  label:hover {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 60%);
  }

  label:has(input:focus-visible) {
    outline: 2px solid var(--ink);
    outline-offset: -2px;
  }

  :global(.tight) .menu:not(.down) {
    right: auto;
    left: 0;
  }

  .down {
    top: calc(100% + 10px);
    bottom: auto;
  }
</style>

<script module lang="ts">
  /** One observer for all thumbnails: what is scrolled past before it loads makes room for what is on the screen. */
  const seen = new WeakMap<Element, (shown: boolean) => void>()
  let watcher: IntersectionObserver | undefined

  function watch(element: Element, onseen: (shown: boolean) => void) {
    if (typeof IntersectionObserver === 'undefined') {
      onseen(true)
      return
    }
    watcher ??= new IntersectionObserver(
      (entries) => {
        for (const entry of entries) seen.get(entry.target)?.(entry.isIntersecting)
      },
      { rootMargin: '200px 0px' },
    )
    seen.set(element, onseen)
    watcher.observe(element)
    return () => {
      watcher?.unobserve(element)
      seen.delete(element)
    }
  }
</script>

<script lang="ts">
  import type { Attachment } from 'svelte/attachments'
  import { ApiError, checkImage, imageAddress } from '../api'
  import Icon from '../Icon.svelte'
  import type { Titled } from '../person/known'
  import { turned } from './turned.svelte'

  interface Props {
    document: Titled
    /** Says why there is no image, when there is room for it. */
    said?: boolean
  }
  let { document, said = false }: Props = $props()

  const address = $derived(imageAddress(document.id, 'small', { turn: turned[document.id] }))
  /** The address that gave nothing: another one may. */
  let failed = $state<string | null>(null)
  /** How many times it did not come though the document may be good. */
  let tries = $state(0)
  let again: ReturnType<typeof setTimeout> | undefined
  /** Already drawn once: stays there when scrolled away so it does not blink on return. */
  let loaded = $state<string | null>(null)
  let shown = $state(false)

  const observe: Attachment<HTMLElement> = (element) => {
    const box = element.parentElement
    return box ? watch(box, (on) => (shown = on)) : undefined
  }

  /** The network or the server may come back: only the document itself is final. */
  async function why() {
    const asked = address
    failed = asked
    try {
      await checkImage(asked)
    } catch (error) {
      if (error instanceof ApiError && [404, 422].includes(error.status)) return
    }
    if (asked === address) again = setTimeout(retry, Math.min(60, 4 * 2 ** tries++) * 1000)
  }

  function retry() {
    clearTimeout(again)
    again = undefined
    failed = null
  }
  $effect(() => () => clearTimeout(again))
</script>

<svelte:window ononline={() => again !== undefined && retry()} />

{#if document.missing || failed === address}
  <span class={['nothing', said && 'said']}>
    <Icon name="document" />
    {#if said}{document.missing ? 'Fichier introuvable' : 'Aperçu impossible'}{/if}
  </span>
{:else}
  <!-- Its title is always written beside it. -->
  <img
    src={shown || loaded === address ? address : undefined}
    alt=""
    decoding="async"
    draggable="false"
    {@attach observe}
    onload={() => ((loaded = address), (tries = 0))}
    onerror={() => (shown || loaded === address) && why()}
  />
  {#if said && loaded === null}<span class="coming"></span>{/if}
{/if}

<style>
  img {
    max-width: 100%;
    max-height: 100%;
    object-fit: contain;
  }

  img:not([src]) {
    display: none;
  }

  .coming {
    height: 100%;
    aspect-ratio: 4 / 5;
    border-radius: 2px;
    background: color-mix(in srgb, var(--paper), var(--ink) 4%);
  }

  /* Not over the place that it takes until it is there. */
  img:has(+ .coming) {
    position: absolute;
    visibility: hidden;
  }

  .nothing {
    display: grid;
    place-items: center;
    color: var(--ink-soft);
  }

  .said {
    height: 100%;
    aspect-ratio: 4 / 5;
    align-content: center;
    gap: 10px;
    border: 1px dashed color-mix(in srgb, var(--ink-soft), transparent 40%);
    border-radius: 6px;
    font-size: 13px;
  }
</style>

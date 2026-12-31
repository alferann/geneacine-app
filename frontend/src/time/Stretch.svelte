<script lang="ts">
  import type { Snippet } from 'svelte'
  import type { Attachment } from 'svelte/attachments'

  /** A part of a long list: drawn only near the screen, and as tall when it is not. */
  interface Props {
    /** How tall it should be, until it was drawn once. */
    guess: number
    children: Snippet
  }
  let { guess, children }: Props = $props()

  let near = $state(false)
  let height = $derived(guess)

  const watch: Attachment<HTMLElement> = (element) => {
    const watcher = new IntersectionObserver(
      (entries) => {
        const { isIntersecting, boundingClientRect } = entries.at(-1)!
        // What has the keys stays.
        if (!isIntersecting && element.contains(document.activeElement)) return
        if (near && !isIntersecting) height = boundingClientRect.height
        near = isIntersecting
      },
      // Far enough for a fast finger.
      { rootMargin: '1200px 0px' },
    )
    watcher.observe(element)
    return () => watcher.disconnect()
  }
</script>

<ol class="stretch" style:height={near ? null : `${height}px`} {@attach watch}>
  {#if near}{@render children()}{/if}
</ol>

<style>
  ol {
    margin: 0;
    padding: 0;
    list-style: none;
  }
</style>

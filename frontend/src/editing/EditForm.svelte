<script lang="ts">
  import { tick, untrack, type ComponentProps, type Snippet } from 'svelte'
  import { ApiError } from '../api'
  import type { Check } from './check.svelte'
  import Compare from './Compare.svelte'
  import { draft, leave } from './draft.svelte'
  import Dying from './Dying.svelte'
  import { tells, type Preview, type Saved } from './forms'

  /** What every form does: tell what will change, save, and lose nothing of what was typed. */
  interface Props {
    title: string
    /** What the last button does. */
    act?: string
    /** Something would be lost by leaving. */
    typed: boolean
    /** There is something to save. */
    changed?: boolean
    /** What the user still has to say, nothing when it can be saved. */
    missing?: string
    /** What it changes elsewhere, for a link. */
    check?: Check<Preview>
    /** Whether there is something new to read before it is saved. */
    before?: () => Promise<boolean>
    /** Both versions, once the tree changed in between. */
    conflict?: ComponentProps<typeof Compare>['rows'] | null
    send: (confirmed: string[]) => Promise<Saved>
    onsaved: (saved: Saved) => void
    /** What the tree says now: the next try starts from it. */
    onconflict: (now: unknown) => void
    /** What the panel shows is not true any more. */
    onstale: () => void
    onclose: () => void
    children?: Snippet
    /** Beside the buttons that every form has. */
    more?: Snippet
  }
  let {
    title,
    act = 'Enregistrer',
    typed,
    changed = typed,
    missing = '',
    check,
    before = async () => (await check?.now()) === true && (check!.refused !== null || tells(check!.said)),
    conflict = null,
    send,
    onsaved,
    onconflict,
    onstale,
    onclose,
    children,
    more,
  }: Props = $props()

  let sending = $state(false)
  let conflicts = 0
  let refused = $state<string | null>(null)
  /** Those that only saving could tell. */
  let found = $state.raw<Preview['dead']>([])
  let agreed = $state(false)
  let dying = $state<Dying>()
  const uid = $props.id()

  const preview = $derived(check?.said ?? null)
  const dead = $derived(found.length ? found : (preview?.dead ?? []))
  const problem = $derived(refused ?? (check?.refused ? say(check.refused) : null))

  $effect(() => {
    draft.typed = typed
    return () => (draft.typed = false)
  })
  // Asked about something else: who was confirmed is not the same any more.
  $effect(() => {
    void preview
    agreed = false
  })
  // What a link changes elsewhere may already say that the tree is not the same.
  $effect(() => {
    const why = check?.refused
    if (why) untrack(() => isConflict(why))
  })

  function say(error: unknown): string | null {
    if (error instanceof ApiError) return error.more.now ? null : error.message
    return 'Cette page a un problème.'
  }

  function isConflict(error: unknown): boolean {
    if (!(error instanceof ApiError)) return false
    // « Déjà sur la fiche », « plus dans l’arbre »: it is to be read again.
    if (error.status === 404 || (error.status === 409 && !error.more.dead)) onstale()
    if (error.more.now) {
      conflicts++
      onconflict(error.more.now)
    }
    return !!error.more.now
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault()
    if (sending) return
    if (missing) return void (refused = missing)
    if (!changed) return onclose()
    sending = true
    refused = null
    try {
      const seen = conflicts
      // A conflict found on the way starts again from the tree: it is to be read first.
      if ((await before()) || conflicts !== seen) {
        await tick()
        return dying?.focus()
      }
      if (dead.length && !agreed) return dying?.focus()
      const saved = await send(agreed ? dead.map((one) => one.id) : [])
      draft.typed = false
      onsaved(saved)
    } catch (error) {
      if (isConflict(error)) return
      if (error instanceof ApiError && error.more.dead) {
        found = error.more.dead
        agreed = false
        await tick()
        dying?.focus()
      } else {
        // It may be written all the same: nobody said that it was not.
        if (!(error instanceof ApiError) || error.status < 400 || error.status >= 500) onstale()
        refused = say(error)
      }
    } finally {
      sending = false
    }
  }

  /** What was said of another date or of another name is not true any more. */
  function changing(event: Event) {
    if ((event.target as HTMLElement).closest('.dying')) return
    refused = null
    found = []
  }
</script>

<form aria-labelledby="{uid}-title" onsubmit={submit} oninput={changing} autocomplete="off">
  <h4 id="{uid}-title" tabindex="-1" {@attach (element) => element.focus()}>{title}</h4>
  {#if conflict}<Compare rows={conflict} />{/if}
  {@render children?.()}
  <div role="status">
    {#if preview}
      {#each preview.told as one}<p class="told">{one}</p>{/each}
      {#each preview.doubts as one}<p class="told doubt">{one} À&nbsp;vérifier.</p>{/each}
    {/if}
  </div>
  {#if dead.length}<Dying {dead} bind:agreed bind:this={dying} />{/if}
  {#if problem}<p class="refused" role="alert">{problem}</p>{/if}
  <div class="buttons">
    <button class="pill main" aria-disabled={sending}>{sending ? 'Un instant…' : conflict ? 'Garder ma saisie' : act}</button>
    {#if conflict}
      <button type="button" class="pill" onclick={onclose}>Garder l’arbre</button>
    {:else}
      <button type="button" class="pill" onclick={() => leave(onclose)}>Ne rien changer</button>
    {/if}
  </div>
  {#if more}<div class="more">{@render more()}</div>{/if}
</form>

<style>
  form {
    margin: 8px -10px 14px;
    padding: 16px 18px;
    border-radius: 22px;
    background: color-mix(in srgb, var(--surface), var(--lift) 45%);
    box-shadow: 0 1px 6px color-mix(in srgb, var(--shade), transparent 90%);
    scroll-margin-top: 80px;
  }

  h4 {
    margin: 0 0 10px;
    font: 400 21px/1.25 var(--serif);
    letter-spacing: -0.01em;
    outline: none;
    overflow-wrap: anywhere;
    /* Under the bar of the panel. */
    scroll-margin: 90px 0 260px;
  }

  p {
    margin: 0;
    overflow-wrap: anywhere;
  }

  .told {
    margin-top: 10px;
    padding: 9px 14px;
    border-radius: 14px;
    background: color-mix(in srgb, var(--surface), var(--grandparent-3) 35%);
    font-size: 14px;
  }

  .doubt {
    background: color-mix(in srgb, var(--surface), var(--grandparent-1) 45%);
  }

  .refused {
    margin-top: 12px;
    color: var(--alert);
  }

  .buttons,
  .more {
    display: flex;
    margin-top: 16px;
    flex-wrap: wrap;
    gap: 10px;
  }

  .more {
    margin: 8px -10px -6px;
    gap: 0 4px;
  }

  .pill {
    height: 44px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 40%);
    box-shadow: none;
  }

  .main {
    background: var(--ink);
    color: var(--surface);
  }

  button.main:hover {
    background: color-mix(in srgb, var(--ink), var(--surface) 15%);
  }

  .main[aria-disabled='true'] {
    opacity: 0.6;
    cursor: default;
  }

  /* What the fields of all the forms share. */
  form :global(:where(label.field)) {
    display: block;
    min-width: 0;
    margin-top: 10px;
    color: color-mix(in srgb, var(--ink), var(--ink-soft) 70%);
    font-size: 13.5px;
  }

  form :global(:where(input:not([type='radio'], [type='checkbox']), select, textarea)) {
    display: block;
    width: 100%;
    min-height: 46px;
    margin-top: 3px;
    padding: 0 14px;
    border: 1px solid color-mix(in srgb, var(--ink-soft), transparent 55%);
    border-radius: 14px;
    background: color-mix(in srgb, var(--surface), var(--lift) 80%);
    color: var(--ink);
    /* Smaller, a phone would zoom on it. */
    font: 400 16px/1.4 var(--sans);
  }

  form :global(:where(textarea)) {
    padding: 11px 14px;
    resize: vertical;
  }

  form :global(:where(fieldset)) {
    margin-top: 14px;
  }

  form :global(:where(legend)) {
    margin-bottom: 5px;
    padding: 0;
    color: color-mix(in srgb, var(--ink), var(--ink-soft) 70%);
    font-size: 13.5px;
  }

  form :global(:where(.note)) {
    margin: 6px 0 0;
    color: var(--ink-soft);
    font-size: 13.5px;
  }

  form :global(:where(label.tick)) {
    display: flex;
    min-height: 44px;
    margin-top: 8px;
    align-items: center;
    gap: 12px;
    cursor: pointer;
  }

  form :global(:where(label.tick input)) {
    width: 20px;
    height: 20px;
    margin: 0;
    flex: none;
    accent-color: var(--ink);
  }

  form :global(:where(label.tick small)) {
    display: block;
    color: var(--ink-soft);
    font-size: 13px;
  }

  form :global(:where(.quiet)) {
    min-height: 44px;
    padding: 0 10px;
    border: 0;
    border-radius: 999px;
    background: none;
    font-size: 14px;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor, transparent 65%);
    text-underline-offset: 3px;
  }

  form :global(:where(.quiet:hover)) {
    background: color-mix(in srgb, var(--surface), var(--surface-active) 50%);
  }
</style>

<script lang="ts">
  import { untrack, type ComponentProps } from 'svelte'
  import { saveCaption } from '../api'
  import EditForm from '../editing/EditForm.svelte'
  import type { DocumentForm } from './filing'
  import { captionOf, type Words } from './reading'

  /** What a document is called and what it says. It is not in the tree, whose title stays under this one. */
  interface Props extends Pick<ComponentProps<typeof EditForm>, 'onsaved' | 'onstale' | 'onclose'> {
    form: DocumentForm
    /** Its title in the tree. */
    original: string
  }
  let { form, original, ...ways }: Props = $props()

  /** What was there when it was opened, whatever comes under it. */
  let base = $state.raw(untrack(() => form))
  let title = $state(untrack(() => captionOf(form.caption).title))
  let summary = $state(untrack(() => captionOf(form.caption).summary))
  let conflict = $state(false)
  let automatic = $state(false)

  const known = $derived(captionOf(base.caption))
  const typed = $derived(title !== known.title || summary !== known.summary)

  /** Left as it was, it stays whose it was; as the model wrote it, it follows the next readings. */
  function said(word: keyof Words, text: string): string | null {
    const { own, [word]: read } = base.caption
    return text === known[word] ? own[word] : text.trim() === read ? null : text.trim()
  }

  async function send() {
    const before = base.caption.own
    const after = automatic ? { title: null, summary: null } : { title: said('title', title), summary: said('summary', summary) }
    automatic = false
    await saveCaption(base.id, after, before)
    return { undo: '', back: () => saveCaption(base.id, before, after) }
  }

  function start(now: unknown) {
    base = now as DocumentForm
    if (typed) conflict = true
    else ways.onclose()
  }
</script>

<EditForm
  title="Titre et résumé"
  {typed}
  changed={automatic || typed}
  conflict={conflict
    ? [
        { name: 'Titre', tree: known.title, yours: title },
        { name: 'Résumé', tree: known.summary, yours: summary },
      ]
    : null}
  onconflict={start}
  {send}
  more={base.caption.reading !== null && (base.caption.own.title ?? base.caption.own.summary) !== null ? more : undefined}
  {...ways}
>
  <label class="field">Titre<textarea rows="2" maxlength="200" bind:value={title}></textarea></label>
  <p class="note">Sans titre, celui d’origine est montré&nbsp;: {original}</p>
  <label class="field">Résumé<textarea rows="6" maxlength="2000" bind:value={summary}></textarea></label>
  <p class="note">Ce que vous écrivez ici n’est plus jamais remplacé par une IA.</p>
</EditForm>

{#snippet more()}
  <button class="quiet" onclick={() => (automatic = true)}>Revenir à ce que l’IA a écrit</button>
{/snippet}

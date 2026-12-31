<script lang="ts">
  import { addSearch, ApiError } from '../api'
  import Icon from '../Icon.svelte'
  import { findLine, type Line, type Research } from './words'

  /** A question for the searches: one touch adds it, the next one shows it there. Then what became of it. */
  interface Props {
    question: string
    /** Whom it is about, by their identifier. */
    person: string
    /** The other end of a doubtful link. */
    other?: string | null
    /** What the button is about, for who does not see what is beside it. */
    name: string
    /** Null as long as the searches are not known. */
    research: Research | null
    /** Something was added to the searches. */
    onsearch: () => void
    /** To see them. */
    onresearch: () => void
  }
  let { question, person, other = null, name, research, onsearch, onresearch }: Props = $props()

  const ASKED: Partial<Record<Line['state'], string>> = {
    finie: 'Recherche déjà faite.',
    de_cote: 'Recherche mise de côté.',
  }

  /** What became of « Chercher ». */
  let answered = $state<{ said: string; refused?: boolean; there?: boolean }>()
  let seeking = false

  const line = $derived(research && findLine(research, question, person))
  const answer = $derived(answered ?? (line && { said: ASKED[line.state] ?? 'Déjà dans vos recherches.' }))
  const there = $derived(line !== null || answered?.there)

  async function search() {
    if (seeking) return
    seeking = true
    answered = { said: 'Ajout…' }
    try {
      await addSearch(question, other === null ? person : { person, other })
      const stopped = research !== null && !research.pace.running
      answered = { said: `Ajoutée à la fin de vos recherches.${stopped ? ' Les recherches sont à l’arrêt.' : ''}`, there: true }
      onsearch()
    } catch (error) {
      const known = error instanceof ApiError
      // Somebody asked for it already, and its line is not in what was loaded.
      answered = { said: known ? error.message : 'Cette page a un problème.', refused: true, there: known && error.status === 409 }
    } finally {
      seeking = false
    }
  }
</script>

<!-- The same button all along: the keys stay on it. -->
<button aria-label="{there ? 'Voir les recherches' : 'Chercher'} : {name}" onclick={() => (there ? onresearch() : search())}>
  <Icon name="research" /> {there ? 'Voir les recherches' : 'Chercher'}
</button>
<p class={{ refused: answered?.refused }} role="status">{answer?.said ?? ''}</p>

<style>
  button {
    display: inline-flex;
    min-height: 36px;
    padding: 0 14px;
    flex: none;
    align-items: center;
    gap: 8px;
    border: 0;
    border-radius: 999px;
    background: color-mix(in srgb, var(--surface), var(--surface-active) 70%);
    color: var(--ink);
    white-space: nowrap;
  }

  button:hover {
    background: var(--surface-active);
  }

  p {
    margin: 0;
    flex: 1 1 100%;
    color: var(--ink-soft);
    font-size: 13px;
    line-height: 1.35;
  }

  .refused {
    color: var(--alert);
  }

  /* No room beside what it is about: under it, then what became of it. */
  :global(.tight) button {
    min-height: 44px;
  }

  :global(.tight) p {
    flex-basis: 180px;
  }
</style>

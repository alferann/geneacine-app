import { SvelteMap } from 'svelte/reactivity'
import type { Person } from '../ancestry'
import { portraitAddress } from '../api'
import { turned } from '../gallery/turned.svelte'

type Portrait = Pick<Person, 'portrait' | 'photo'>

/** What the user chose since the page is open: the answers that came before do not know
 * it. Null when they took the portrait away. */
const chosen = new SvelteMap<string, Portrait | null>()

/** Where the face of somebody is, null when they have none. It turns with its document. */
export function portraitOf(person: Person): string | null {
  const { portrait, photo = '' } = (chosen.has(person.id) ? chosen.get(person.id) : person) ?? {}
  return portrait === undefined ? null : portraitAddress(person.id, `${portrait}.${turned[photo] ?? ''}`)
}

/** A photo was deleted, or came back: only the server knows whose portrait it was. */
export function forgetPortraits() {
  chosen.clear()
}

export function setPortrait(id: string, portrait: Portrait | null) {
  chosen.set(id, portrait)
}

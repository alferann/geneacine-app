/** What is being typed, and what waits for the user to agree to lose it. */
export const draft = $state<{ typed: boolean; then: (() => void) | null }>({ typed: false, then: null })

/** At once when nothing would be lost, else once the user said so. */
export function leave(then: () => void) {
  if (draft.typed) draft.then = then
  else then()
}

/** The theme of the page, which opening.js gives it, and the choices of its menu. */
import { createSubscriber } from 'svelte/reactivity'

export const THEMES = { auto: 'Automatique', light: 'Clair', dark: 'Sombre' }
export type Choice = keyof typeof THEMES

const subscribe = createSubscriber((update) => {
  addEventListener('theme', update)
  return () => removeEventListener('theme', update)
})

/** What was chosen on this device. */
export function chosenTheme(): Choice {
  subscribe()
  return document.documentElement.dataset.choice as Choice
}

/** What it gives now. Whoever draws with the tokens asks for it, to draw again. */
export function shownTheme(): string | undefined {
  subscribe()
  return document.documentElement.dataset.theme
}

export function chooseTheme(choice: Choice): void {
  dispatchEvent(new CustomEvent('choose-theme', { detail: choice }))
}

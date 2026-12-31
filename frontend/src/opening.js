/**
 * Gives the page its theme before anything is painted, then follows the device, what the
 * user chooses and their other tabs. A file of its own, which the browser waits for: the
 * content security policy refuses a script written in the page. The menu is theme.svelte.ts.
 */
{
  const KEPT = 'affichage'
  /** --paper of app.css, for what the browser draws around the page. */
  const PAPER = { light: '#dfe0da', dark: '#121311' }
  const root = document.documentElement
  const device = matchMedia('(prefers-color-scheme: dark)')
  let saved = read() ?? 'auto'
  let choice = saved
  let printing = false

  /** @returns {'auto' | 'light' | 'dark' | undefined} */
  function read() {
    try {
      const kept = localStorage.getItem(KEPT)
      return kept === 'light' || kept === 'dark' ? kept : 'auto'
    } catch {
      // A refusal says nothing about a choice already made on this page.
      return undefined
    }
  }

  function refresh() {
    // Keep an unsaved choice unless the stored one actually changed while we were away.
    const kept = read()
    if (kept && kept !== saved) choice = saved = kept
    apply()
  }

  function apply() {
    const screen = choice === 'auto' ? (device.matches ? 'dark' : 'light') : choice
    const theme = printing ? 'light' : screen
    if (root.dataset.choice === choice && root.dataset.theme === theme) return
    root.dataset.choice = choice
    root.dataset.theme = theme
    for (const [name, content] of [['theme-color', PAPER[theme]], ['color-scheme', theme]]) {
      document.querySelector(`meta[name="${name}"]`)?.setAttribute('content', content)
    }
    dispatchEvent(new Event('theme'))
  }

  apply()
  device.addEventListener('change', apply)
  // A page in the back/forward cache may have missed both device and storage changes.
  addEventListener('pageshow', ({ persisted }) => {
    if (persisted) refresh()
  })
  addEventListener('beforeprint', () => {
    printing = true
    apply()
  })
  addEventListener('afterprint', () => {
    printing = false
    apply()
  })
  addEventListener('storage', ({ key }) => {
    // Null: all of it was forgotten.
    if (key === KEPT || key === null) refresh()
  })
  addEventListener('choose-theme', (event) => {
    choice = /** @type {CustomEvent<typeof choice>} */ (event).detail
    apply()
    try {
      localStorage.setItem(KEPT, choice)
      saved = choice
    } catch {
      // It holds until the page is closed.
    }
  })
}

/** What the server says of what is being typed, before it is saved. */
export class Check<T> {
  said = $state.raw<T | null>(null)
  refused = $state.raw<unknown>(null)
  /** What was not answered yet, and the answer on its way. */
  #ask: (() => Promise<T>) | null = null
  #answer: Promise<boolean> | null = null
  #timer: ReturnType<typeof setTimeout> | undefined

  /** After a short pause, so that nobody is told about half a word. Null to ask nothing.
   * What was said stays until the next answer: the page does not move for nothing. */
  soon(ask: (() => Promise<T>) | null, pause = 400) {
    clearTimeout(this.#timer)
    this.#ask = ask
    this.#answer = null
    this.refused = null
    if (ask) this.#timer = setTimeout(() => this.now(), pause)
    else this.said = null
  }

  /** Without the pause: whether it says something that was not shown yet. */
  now(): Promise<boolean> {
    clearTimeout(this.#timer)
    return (this.#answer ??= this.#read(this.#ask))
  }

  async #read(ask: (() => Promise<T>) | null): Promise<boolean> {
    if (!ask) return false
    let said: T | null = null
    let refused: unknown = null
    try {
      said = await ask()
    } catch (error) {
      refused = error
    }
    // Something else was typed since.
    if (ask !== this.#ask) return true
    const same = !refused && JSON.stringify(said) === JSON.stringify(this.said)
    if (!same) this.said = said
    this.refused = refused
    this.#answer = null
    // What failed is asked again.
    if (!refused) this.#ask = null
    return !same
  }
}

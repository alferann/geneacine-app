/** The portraits as the canvas draws them: round, and asked for as they come in sight. */

/** The rest of the page needs the server too. */
const AT_ONCE = 4
/** Drawing a large image small costs more, and looks worse. */
const SIZES = [320, 160, 80, 40]
/** Before asking again for one that did not come. */
const REST = 60_000

/** By person, for as long as the page is open: a new portrait or a rotation replaces the old one. */
const kept = new Map<string, { address: string; canvases: HTMLCanvasElement[] }>()
const failed = new Map<string, number>()

const keyOf = (address: string) => address.split('&version=')[0]

export class Faces {
  #wanted = new Set<string>()
  #coming = new Set<string>()

  /** `onchange` must draw the fan again: only what it still shows is asked for next. */
  constructor(readonly onchange: () => void) {}

  /** Null until it is there. Those of the last image drawn are asked for by `load`. */
  get(address: string, size: number): HTMLCanvasElement | null {
    const found = kept.get(keyOf(address))
    if (found?.address === address) return found.canvases.findLast((one) => one.width >= size) ?? found.canvases[0]
    if (!this.#coming.has(address) && (failed.get(address) ?? 0) <= Date.now()) this.#wanted.add(address)
    return null
  }

  load(still: boolean) {
    if (still) {
      for (const address of this.#wanted) {
        if (this.#coming.size >= AT_ONCE) break
        if (!this.#coming.has(address)) this.#ask(address)
      }
    }
    this.#wanted.clear()
  }

  async #ask(address: string) {
    this.#coming.add(address)
    const image = new Image()
    image.src = address
    try {
      await image.decode()
      kept.set(keyOf(address), { address, canvases: round(image) })
    } catch {
      failed.set(address, Date.now() + REST)
    }
    this.#coming.delete(address)
    this.onchange()
  }
}

/** Cut once: cutting a circle at each image would slow the fan down. */
function round(image: HTMLImageElement): HTMLCanvasElement[] {
  let from: CanvasImageSource = image
  return SIZES.map((size, i) => {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = size
    const context = canvas.getContext('2d')!
    if (i === 0) {
      context.arc(size / 2, size / 2, size / 2 - 0.5, 0, Math.PI * 2)
      context.clip()
    }
    context.imageSmoothingQuality = 'high'
    context.drawImage(from, 0, 0, size, size)
    from = canvas
    return canvas
  })
}

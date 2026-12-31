// What a page shows and what can be touched there, for chrome.py, in each frame. It runs
// in a world apart: the scripts of the page change nothing here. All that it gives was
// still written by the site: data, never an instruction.
globalThis.ours = (() => {
  const TOUCHED =
    'a[href], button, summary, [onclick], [role=button], [role=link], [role=tab], [role=option],' +
    ' [role=menuitem], [role=treeitem], [role=checkbox], [role=radio],' +
    ' input:is([type=submit], [type=button], [type=reset], [type=image], [type=checkbox], [type=radio])'
  // Neither a password nor a file is ever given to a site, nor the answer that proves
  // that somebody is there.
  const FIELD =
    ':is(select, textarea, [contenteditable=""], [contenteditable=true], input):not([type=submit],' +
    ' [type=button], [type=reset], [type=image], [type=checkbox], [type=radio], [type=password],' +
    ' [type=file], [type=hidden], [name*=captcha i], [id*=captcha i])'
  const SKIPPED = new Set(['script', 'style', 'noscript', 'template', 'head', 'svg', 'iframe', 'frame'])
  // In characters, for a whole page and for one name; and of the choices of a list.
  const LONGEST = 300_000
  const NAME = 150
  const CHOICES = 80
  // In pixels: below, an image is a button or a preview.
  const SMALLEST = 400
  // The pieces of a drawn image are laid side by side: as many, of this size at least.
  const PIECE = 128
  const PIECES = 4
  let shown = []
  const sources = new WeakMap()

  // How much of it is in the view, in pixels.
  const seenOf = (one) => {
    const { left, right, top, bottom } = one.getBoundingClientRect()
    const side = (from, to, most) => Math.max(0, Math.min(to, most) - Math.max(from, 0))
    return Math.round(side(left, right, innerWidth) * side(top, bottom, innerHeight))
  }
  const plain = (text) => String(text ?? '').replace(/[⟦⟧]/g, '')
  const clean = (text) => plain(text).replace(/\s+/g, ' ').trim().slice(0, NAME)
  const nameOf = (one) =>
    clean(one.labels?.[0]?.innerText || one.ariaLabel || one.placeholder || one.title || one.alt || one.name)
  const isLarge = (width, height) => width >= SMALLEST && height >= SMALLEST

  // Whether an image touches another one edge to edge: 2 in both directions, as the
  // pieces of a drawn one do, those of the edges being smaller; 1 in one of them: two
  // pages, or two pieces, and nothing here tells which.
  const joinOf = (one, all) => {
    const near = (a, b) => Math.abs(a - b) <= 2
    const at = one.getBoundingClientRect()
    let beside = false
    let below = false
    for (const [other, its] of all) {
      if (other === one) continue
      if (near(at.top, its.top) && near(at.bottom, its.bottom))
        beside ||= near(at.right, its.left) || near(at.left, its.right)
      else if (near(at.left, its.left) && near(at.right, its.right))
        below ||= near(at.bottom, its.top) || near(at.top, its.bottom)
    }
    return beside + below
  }

  function read(first) {
    shown = []
    if (first > 1 && (innerWidth < 50 || innerHeight < 50)) return null
    const fields = []
    const images = []
    const large = []
    const laid = []
    let said = ''
    let drawn = false
    let pieces = 0
    const line = () => (said += '\n')
    const add = (one) => first + shown.push(one) - 1

    const sayField = (one) => {
      const field = { numero: add(one), genre: one.localName === 'select' ? 'liste' : one.type || 'texte' }
      field.nom = nameOf(one)
      if (one.localName === 'select') {
        field.valeur = clean(one.selectedOptions[0]?.text)
        field.choix = [...one.options].slice(0, CHOICES).map((option) => clean(option.text))
        if (one.options.length > CHOICES) field.choix_en_tout = one.options.length
      } else field.valeur = clean(one.value ?? one.innerText)
      fields.push(field)
      said += ` ⟦${field.numero}⟧ `
    }
    const walk = (node, around) => {
      if (said.length > LONGEST) return
      if (node.nodeType === Node.TEXT_NODE) {
        if (around.visibility !== 'visible') return
        const kept = around.whiteSpaceCollapse?.startsWith('preserve')
        said += kept ? plain(node.data) : plain(node.data).replace(/\s+/g, ' ')
        return
      }
      if (node.nodeType !== Node.ELEMENT_NODE || SKIPPED.has(node.localName)) return
      if (node.localName === 'br') return line()
      const style = getComputedStyle(node)
      if (style.display === 'none') return
      const block = !/^(inline|contents|table-cell)/.test(style.display)
      if (block) line()
      else if (style.display === 'table-cell') said += ' | '
      const visible = style.visibility === 'visible'
      if (visible && node.matches(FIELD)) sayField(node)
      else {
        const touched = visible && node.matches(TOUCHED)
        if (touched) said += ` ⟦${add(node)}⟧ `
        if (touched && 'checked' in node) said += node.checked ? '[x] ' : '[ ] '
        const inside = said.length
        if (node.localName === 'img' && style.position === 'absolute' && node.naturalWidth >= PIECE)
          drawn ||= ++pieces >= PIECES
        if (visible && node.localName === 'img' && Math.max(node.naturalWidth, node.naturalHeight) >= PIECE)
          laid.push([node, node.getBoundingClientRect()])
        if (visible && node.localName === 'img' && isLarge(node.naturalWidth, node.naturalHeight)) {
          sources.set(node, node.currentSrc)
          const size = [node.naturalWidth, node.naturalHeight]
          images.push([add(node), ...size, seenOf(node)])
          large.push(node)
          said += ` ⟦${images.at(-1)[0]} image ${size.join(' x ')}⟧ `
        } else if (visible && node.localName === 'canvas' && isLarge(node.clientWidth, node.clientHeight)) {
          drawn = true
          said += ` ⟦${add(node)} dessin⟧ `
        }
        for (const child of node.childNodes) walk(child, style)
        // An arrow or a picture: only its name says what it is.
        if (touched && !said.slice(inside).trim())
          said += clean(node.value) || nameOf(node) || clean(node.querySelector('[alt]')?.alt)
      }
      if (block) line()
    }
    const all = document.body ?? document.documentElement
    if (all) walk(all, getComputedStyle(all))
    large.forEach((one, at) => images[at].push(joinOf(one, laid)))
    const lines = said.split('\n').map((one) => one.replace(/[ \t]+/g, ' ').trim())
    // The picture to sort, that only comes once a visitor is suspected.
    const asks = [...document.querySelectorAll('iframe[src*="/recaptcha/"][src*="/bframe"]')].some(
      (one) => one.checkVisibility({ visibilityProperty: true }) && one.getBoundingClientRect().bottom > 100,
    )
    return {
      adresse: location.href,
      titre: clean(document.title),
      texte: lines.filter((one) => one.replace(/[| ]/g, '')).join('\n').slice(0, LONGEST),
      champs: fields.slice(0, 200),
      images: images,
      dessin: drawn,
      controle: asks,
      nombre: shown.length,
    }
  }

  const tell = (one) => {
    for (const name of ['input', 'change']) one.dispatchEvent(new Event(name, { bubbles: true }))
    one.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }))
  }
  const same = (text) => text.replace(/\s+/g, ' ').trim().toLowerCase()

  return {
    read,
    at: (place) => (shown[place]?.isConnected ? shown[place] : null),
    leads: (place) => shown[place]?.closest('a[href]')?.href ?? '',
    press: (place) => shown[place].click(),
    focus: (place) => shown[place].focus(),
    // All that would leave with the form, but what is about to be replaced.
    written: (place) =>
      [...document.querySelectorAll(FIELD)]
        .filter((one) => one !== shown[place])
        .map((one) => one.selectedOptions?.[0]?.text ?? one.value ?? one.innerText)
        .join(' '),
    fill: (place, text) => {
      const one = shown[place]
      if (!one?.isConnected || !one.matches(FIELD) || one.localName === 'select' || one.disabled || one.readOnly)
        return false
      one.focus()
      if ('value' in one) one.value = text
      else one.textContent = text
      tell(one)
      return true
    },
    choose: (place, text) => {
      const one = shown[place]
      if (!one?.isConnected || !one.matches(FIELD) || one.localName !== 'select' || one.disabled) return false
      const found = [...one.options].findIndex((option) => same(option.text).slice(0, NAME) === same(text))
      if (found < 0) return false
      one.selectedIndex = found
      tell(one)
      return true
    },
    source: (place) => {
      const one = shown[place]
      if (!sources.has(one)) return ''
      if (!one.isConnected || one.currentSrc !== sources.get(one)) throw new Error('Image changed')
      return one.currentSrc
    },
  }
})()

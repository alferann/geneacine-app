/**
 * What the invented family does not show: awkward names, an ancestor in two places,
 * trees with almost nobody, fingers, and a server or a session that goes away.
 */
import assert from 'node:assert/strict'

const person = (given, surname, father, mother) => ({
  id: given || surname || 'nobody',
  sex: 'U',
  given,
  surname,
  years: '1760/1765 – 1820/1830',
  ...(father && { father }),
  ...(mother && { mother }),
})
const link = (at, proof = 'probable') => ({ person: at, proof })
const PHONE_SCREEN = { width: 390, height: 844 }
const tree = (...people) => ({ you: people[0].id, people, choices: [] })

/** Long names, other spellings, half a name, none, other alphabets, then a long line. */
const AWKWARD = tree(
  person('Maximilienne-Alexandrine Bérengère', 'de Quatrevignes-Chantebise de Lormerai', link(1), link(2)),
  person('Jean-Baptiste-Emmanuel-Théodore', 'Chantebise (ou Chantebize, Cantebise)', link(3), link(4)),
  person('', 'Quatrevignes (ou Quatrevigne, Katrevigne)', link(5), link(6)),
  person('Donatien (dit le Grand Donatien de la Combe)', '', link(7), link(8)),
  person('', ''),
  person('W'.repeat(30), 'M'.repeat(25)),
  person('Łucja Žofie', 'Đorđević-Őrség (ou Дмитриев)'),
  person('李', '小龍'),
  ...Array.from({ length: 12 }, (_, i) =>
    person(`Marie Apolline ${i}`, 'Vaudoré (ou Vaudorey, Vaudorez)', i < 11 ? link(9 + i) : null),
  ),
)

/** Zoé is the parent of both parents; only one of the two ways to her holds. */
const COUSINS = tree(
  person('Camille', 'Valombre', link(1), link(2)),
  person('Ada', 'Valombre', link(3, 'recit')),
  person('Bob', 'Valombre', link(3)),
  person('Zoé', 'Valombre'),
)

export async function checkOdd(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  for (const options of [COMPUTER, PHONE]) {
    await names(await open({ ...options, ...still }, AWKWARD), options.viewport)
  }
  await proofs(await open({ ...COMPUTER, ...still }, COUSINS))
  await fingers(await open({ ...PHONE, ...still }, COUSINS))
  await fewPeople(open, address, { ...COMPUTER, ...still })
  await nobodyAbove(await open({ ...PHONE, ...still, viewport: { width: 320, height: 568 } }, tree(person('Camille', 'Valombre'))))
  await sessionEnds(await open({ ...COMPUTER, ...still }), address)
}

/** Notes the cells and the texts of the last image, as the canvas gets them. */
function record() {
  const { moveTo, arc } = Path2D.prototype
  const { clearRect, fillText } = CanvasRenderingContext2D.prototype
  let outer = 0
  // The line around a cell: from its outer edge, then along its inner arc.
  Path2D.prototype.moveTo = function (x, y) {
    outer = Math.hypot(x, y)
    return moveTo.call(this, x, y)
  }
  Path2D.prototype.arc = function (x, y, inner, start, end, back) {
    if (!back && outer > inner + 1) window.image.cells.push({ inner, outer, start, end })
    return arc.call(this, x, y, inner, start, end, back)
  }
  CanvasRenderingContext2D.prototype.clearRect = function (...area) {
    window.image = { cells: [], texts: [] }
    return clearRect.apply(this, area)
  }
  CanvasRenderingContext2D.prototype.fillText = function (text, x, y) {
    const ink = this.measureText(text)
    window.image.texts.push({
      text,
      italic: this.font.startsWith('italic'),
      transform: this.getTransform(),
      left: x - ink.actualBoundingBoxLeft,
      right: x + ink.actualBoundingBoxRight,
      top: y - ink.actualBoundingBoxAscent,
      bottom: y + ink.actualBoundingBoxDescent,
    })
    return fillText.call(this, text, x, y)
  }
}

/** How many names are on the image, and those whose ink leaves their cell. */
function readImage() {
  const { cells, texts } = window.image
  // The initials at the centre are the first text of the chart itself.
  const centre = texts.findIndex((one) => one.italic)
  const back = texts[centre].transform.inverse()
  const outside = []
  for (const { text, transform, left, right, top, bottom } of texts.slice(0, centre)) {
    const at = (x, y) => {
      const point = back.multiply(transform).transformPoint(new DOMPoint(x, y))
      return { radius: Math.hypot(point.x, point.y), angle: Math.atan2(point.y, point.x) }
    }
    const holds = ({ inner, outer, start, end }, { radius, angle }) => {
      const middle = (start + end) / 2
      const turn = angle - middle - 2 * Math.PI * Math.round((angle - middle) / (2 * Math.PI))
      return radius >= inner && radius <= outer && Math.abs(turn) <= (end - start) / 2
    }
    const cell = cells.find((one) => holds(one, at((left + right) / 2, (top + bottom) / 2)))
    const corners = [at(left, top), at(right, top), at(left, bottom), at(right, bottom)]
    if (!cell || !corners.every((corner) => holds(cell, corner))) outside.push(text)
  }
  const [initials] = texts.slice(centre)
  return {
    written: centre,
    outside,
    zoom: initials.transform.a / devicePixelRatio,
    x: initials.transform.e / devicePixelRatio,
    y: initials.transform.f / devicePixelRatio,
  }
}

const drawn = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

async function image(page) {
  await drawn(page)
  return page.evaluate(readImage)
}

/** With the letters really drawn, not only with the widths they should have. */
async function names(page, { width, height }) {
  await page.evaluate(record)
  await page.locator('canvas').focus()
  let written = 0
  for (const [across, down] of [[0.5, 0.5], [0.2, 0.4], [0.7, 0.3], [0.4, 0.8]]) {
    await page.keyboard.press('0')
    for (let i = 0; i < 12; i++) {
      await page.evaluate(
        ([clientX, clientY]) =>
          document
            .querySelector('canvas')
            .dispatchEvent(new WheelEvent('wheel', { deltaY: -130, clientX, clientY, cancelable: true })),
        [across * width, down * height],
      )
      const seen = await image(page)
      assert.deepEqual(seen.outside, [], `out of their cell at ${seen.zoom.toFixed(2)}`)
      written += seen.written
    }
  }
  assert.ok(written > 100, `only ${written} names were checked`)
  assert.deepEqual(page.errors, [])
  await page.close()
}

async function proofs(page) {
  await page.evaluate(record)
  const button = page.getByRole('button', { name: 'Preuves' })
  await button.click()
  // Counted once, and linked since one of the ways holds.
  await page.getByText('3 ancêtres sur 3').waitFor()
  const { x, y, zoom } = await image(page)
  const over = (side, radius) => page.mouse.move(x + side * radius * zoom * 0.87, y - radius * zoom * 0.5)
  const reason = page.getByText('Le lien entre Ada Valombre et son père Zoé Valombre est connu par un récit.')
  const colour = (side) =>
    page.evaluate(
      ([left, top]) => {
        const canvas = document.querySelector('canvas')
        return [...canvas.getContext('2d').getImageData(left * devicePixelRatio, top * devicePixelRatio, 1, 1).data]
      },
      // Away from the name, in the middle of the cell.
      [x + side * 650 * zoom * 0.96, y - 650 * zoom * 0.26],
    )

  const alone = [await colour(-1), await colour(1)]
  await over(-1, 730)
  await reason.waitFor()
  await drawn(page)
  // Both places of Zoé are lit.
  assert.notDeepEqual(await colour(-1), alone[0])
  assert.notDeepEqual(await colour(1), alone[1])
  await over(1, 730)
  await reason.waitFor({ state: 'detached' })
  await over(-1, 950)
  await page.getByText('Père de Zoé Valombre : inconnu').waitFor()
  await button.click()
  await over(-1, 951)
  await page.getByText('Père de Zoé Valombre : inconnu').waitFor({ state: 'detached' })
  assert.deepEqual(page.errors, [])
  await page.close()
}

async function fingers(page) {
  await page.evaluate(record)
  const card = page.getByRole('dialog')
  const canvas = page.locator('canvas')
  // Chrome cannot be asked to lift one finger out of two: the events are made here.
  await canvas.evaluate((element) => (element.setPointerCapture = () => {}))
  const finger = (type, pointerId, clientX, clientY) =>
    canvas.dispatchEvent(`pointer${type}`, { pointerId, clientX, clientY, pointerType: 'touch', button: 0 })
  await page.getByRole('button', { name: 'Agrandir' }).tap()
  const before = await image(page)
  await finger('down', 1, 150, 400)
  await finger('down', 2, 200, 400)
  await finger('move', 1, 125, 400)
  await finger('move', 2, 225, 400)
  const closer = await image(page)
  assert.ok(Math.abs(closer.zoom / before.zoom - 2) < 0.01, 'twice as far apart, twice as large')
  // What was between the fingers is still there.
  assert.ok(Math.abs((175 - closer.x) / closer.zoom - (175 - before.x) / before.zoom) < 1)
  await finger('up', 2, 225, 400)
  await finger('move', 1, 145, 410)
  const moved = await image(page)
  assert.equal(moved.zoom, closer.zoom)
  assert.ok(Math.abs(moved.x - closer.x - 20) < 1 && Math.abs(moved.y - closer.y - 10) < 1)
  await finger('up', 1, 145, 410)
  assert.equal(await card.count(), 0)

  await page.keyboard.press('Escape')
  await canvas.press('0')
  const { x, y, zoom } = await image(page)
  await page.touchscreen.tap(x - 400 * zoom, y - 200 * zoom)
  await card.getByRole('heading', { name: 'Ada Valombre' }).waitFor()
  // On a phone it takes the whole screen.
  assert.deepEqual(await card.boundingBox(), { x: 0, y: 0, ...PHONE_SCREEN })
  await card.getByRole('button', { name: 'Centrer ici' }).tap()
  await page.getByRole('button', { name: 'Revenir à Camille' }).tap()
  await page.getByRole('button', { name: '3 gén' }).waitFor()
  assert.deepEqual(page.errors, [])
  await page.close()
}

/** What is said of it is under the circle, never over it. */
async function nobodyAbove(page) {
  await page.getByText('Aucun parent de Camille n’est encore dans l’arbre.').waitFor()
  await page.waitForFunction(
    () => {
      const canvas = document.querySelector('canvas')
      const ratio = canvas.width / canvas.clientWidth
      const { top } = document.querySelector('.alone').getBoundingClientRect()
      const at = (x) => String(canvas.getContext('2d').getImageData(Math.round(x * ratio), Math.round(top * ratio), 1, 1).data)
      return at(innerWidth / 2) === at(2)
    },
    null,
    { timeout: 10_000 },
  )
  await page.close()
}

async function fewPeople(open, address, options) {
  const alone = await open(options, tree(person('Camille', 'Valombre')))
  await alone.getByText('Aucun parent de Camille n’est encore dans l’arbre.').waitFor()
  assert.equal(await alone.getByRole('button', { name: /génération/ }).count(), 0)
  // The searches can find them: from there to what that means, before it starts.
  await alone.getByRole('button', { name: 'Chercher ses parents' }).click()
  const before = alone.getByRole('group', { name: 'Remonter depuis cette personne' })
  await before.and(alone.locator(':focus')).waitFor()
  await alone.keyboard.press('Escape')
  await alone.close()

  const page = await open(options)
  let answer = { you: null, people: [], choices: [] }
  await page.route('**/api/ancestry*', (route) =>
    answer ? route.fulfill({ json: answer }) : route.abort(),
  )
  await page.goto(address)
  await page.getByRole('heading', { name: 'L’arbre est vide' }).waitFor()
  await page.getByText('geneacine importer mon_arbre.gramps').waitFor()

  // Imported since, but the tree does not say who is at the centre.
  const choices = [person('Camille', 'Valombre')]
  answer = { you: null, people: [], choices }
  await page.getByRole('button', { name: 'C’est fait' }).click()
  await page.getByRole('heading', { name: 'Qui mettre au centre ?' }).waitFor()

  // The server stops, then comes back.
  answer = null
  await page.getByRole('button', { name: 'Camille Valombre' }).click()
  await page.getByRole('heading', { name: 'Le serveur ne répond pas.' }).waitFor()
  answer = { you: null, people: choices, choices: [] }
  await page.getByRole('button', { name: 'Réessayer' }).click()
  await page.locator('canvas').waitFor()
  assert.match(page.url(), /centre=Camille$/)
  answer = { you: null, people: [], choices }
  await page.goBack()
  await page.getByRole('heading', { name: 'Qui mettre au centre ?' }).waitFor()
  await page.close()
}

/** The page asks the server again only for somebody it does not have. */
async function sessionEnds(page, address) {
  let stopped = false
  await page.route('**/api/ancestry*', (route) =>
    stopped
      ? route.abort()
      : route.fulfill({
          json: { you: 'other', people: [person('Ada', 'Valombre')], choices: [] },
        }),
  )
  await page.goto(`${address}/?centre=Ada`)
  await page.locator('canvas').waitFor()

  // The server stops: the fan stays, and the page says why nothing else comes.
  stopped = true
  await page.getByRole('button', { name: 'Revenir à vous' }).click()
  const alert = page.getByRole('alert')
  await alert.getByText('Le serveur ne répond pas.').waitFor()

  // It is back, but the session has ended: the login, then the person asked for.
  await page.unroute('**/api/ancestry*')
  await page.context().clearCookies()
  await alert.getByRole('button', { name: 'Réessayer' }).click()
  await page.getByLabel('Mot de passe').waitFor()
  await page.goto(`${address}/?centre=I0046`)
  await page.getByLabel('Mot de passe').fill('famille fictive')
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: 'Revenir à Camille' }).waitFor()
  assert.match(page.url(), /centre=I0046$/)
  await page.close()
}

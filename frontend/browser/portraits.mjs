/**
 * The portraits of the invented family. Camille, at the centre, has none; the miller
 * (I0007), his wife (I0008) and their son share one picture. The last of the checks: it
 * adds a document.
 */
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const MEDIA = fileURLToPath(new URL('../../demo/media/', import.meta.url))
const GROUP = 'La famille devant la maison'
const CENTRE = 'I0000'

export async function checkPortraits(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  const page = await open({ ...COMPUTER, ...still })
  await inTheFan(page)
  await byKeyboard(page, address)
  await everywhere(page, address)
  await sentAndTurned(page, address)
  await turnedTooSoon(page, address)
  await goesWrong(page, address)
  await takenAway(page, address)
  const phone = await open({ ...PHONE, ...still })
  await byFinger(phone, address)
  await wayBack(phone, address)
  await networkLost(page, address)
  await oneStepAtATime(page, address)
  await goneTooSoon(page, address)
  await narrow(phone, address)
  await phone.close()
}

const panel = (page) => page.locator('.panel')
const face = (page) => panel(page).locator('.portrait img')
const camera = (page) => panel(page).getByRole('button', { name: /^(Mettre une|Changer la) photo$/ })
const chooser = (page) => page.getByRole('dialog', { name: /^Portrait d/ })
const stage = (page) => chooser(page).getByRole('group', { name: 'Photo sous le cercle' })
const save = (page) => chooser(page).getByRole('button', { name: 'Enregistrer' })
const picture = (page, title) => chooser(page).getByRole('button', { name: title })

const isLoaded = (image) => image.evaluate((one) => one.complete && one.naturalWidth === one.naturalHeight && one.naturalWidth > 0)

async function shown(image) {
  await image.waitFor()
  for (let i = 0; i < 100 && !(await isLoaded(image)); i++) await image.page().waitForTimeout(50)
  assert.ok(await isLoaded(image), 'the portrait did not come')
}

/** Until the picture is under the circle. */
async function framing(page) {
  await page.waitForFunction(() => {
    const images = [...document.querySelectorAll('dialog .stage img')]
    return images.length === 2 && images.every((one) => one.complete && one.naturalWidth)
  })
}

/** The corners that the browser asks the server to keep. */
async function kept(page, act) {
  const asked = page.waitForRequest((one) => one.method() === 'PUT' && one.url().includes('/api/portrait'))
  await act()
  const said = new URL((await asked).url()).searchParams
  await chooser(page).waitFor({ state: 'detached' })
  return ['x1', 'y1', 'x2', 'y2'].map((name) => Number(said.get(name)))
}

/** How many round images the last drawing of the fan has, and where. */
async function facesDrawn(page) {
  return page.evaluate(async () => {
    const { drawImage, clearRect } = CanvasRenderingContext2D.prototype
    let found = []
    CanvasRenderingContext2D.prototype.clearRect = function (...area) {
      found = []
      return clearRect.apply(this, area)
    }
    CanvasRenderingContext2D.prototype.drawImage = function (image, x, y, width, height) {
      const { a, e, f } = this.getTransform()
      if (this.canvas.isConnected) found.push([e + a * (x + width / 2), f + a * (y + height / 2), a * width].map(Math.round))
      return drawImage.call(this, image, x, y, width, height)
    }
    dispatchEvent(new Event('resize'))
    document.querySelector('[aria-label="Agrandir"]').click()
    await new Promise((resolve) => setTimeout(resolve, 300))
    document.querySelector('[aria-label="Voir tout l’éventail"]').click()
    await new Promise((resolve) => setTimeout(resolve, 300))
    Object.assign(CanvasRenderingContext2D.prototype, { drawImage, clearRect })
    return found
  })
}

async function inTheFan(page) {
  await page.waitForLoadState('networkidle')
  // They come four at a time: a busy machine rests in between.
  for (let i = 0; i < 20 && (await facesDrawn(page)).length < 8; i++) await page.waitForTimeout(200)
  const asked = []
  page.on('request', (one) => one.url().includes('/api/portrait/image') && asked.push(one.url()))
  // All of those that have one, and nobody at the centre.
  const faces = await facesDrawn(page)
  assert.equal(faces.length, 8, JSON.stringify(faces))
  const [width, height] = [1600, 1000]
  assert.ok(faces.every(([x, y, size]) => size >= 18 && x > 0 && y > 0 && x < width && y < height))
  // Asked once, however often the fan is drawn.
  assert.deepEqual(asked, [])
}

async function byKeyboard(page, address) {
  await page.goto(`${address}/?personne=${CENTRE}`)
  await camera(page).waitFor()
  assert.equal(await face(page).count(), 0)
  assert.equal(await panel(page).locator('.portrait .face').innerText(), 'CV')
  assert.equal(await camera(page).getAttribute('aria-label'), 'Mettre une photo')
  await camera(page).focus()
  await page.keyboard.press('Enter')
  await chooser(page).getByRole('heading', { name: 'Portrait de Camille Valombre' }).waitFor()
  await picture(page, GROUP).waitFor()
  // One whose file is missing cannot be framed.
  assert.equal(await picture(page, /image manque/).count(), 0)
  await picture(page, GROUP).focus()
  await page.keyboard.press('Enter')
  await framing(page)
  await stage(page).and(page.locator(':focus')).waitFor()
  // Neither the search nor the panel take the keys.
  await page.keyboard.press('Control+k')
  assert.equal(await page.getByRole('combobox').count(), 0)
  for (let i = 0; i < 9; i++) await page.keyboard.press('+')
  for (let i = 0; i < 40; i++) await page.keyboard.press('ArrowRight')
  await page.keyboard.press('Shift+ArrowLeft')
  // One step at a time, back to the pictures, then out.
  await page.keyboard.press('Escape')
  await picture(page, GROUP).waitFor()
  await page.keyboard.press('Escape')
  await chooser(page).waitFor({ state: 'detached' })
  await camera(page).and(page.locator(':focus')).waitFor()
  assert.equal(await face(page).count(), 0)

  await page.keyboard.press('Enter')
  await picture(page, GROUP).click()
  await framing(page)
  for (let i = 0; i < 9; i++) await page.keyboard.press('+')
  for (let i = 0; i < 60; i++) await page.keyboard.press('ArrowRight')
  const [x1, y1, x2, y2] = await kept(page, () => page.keyboard.press('Enter'))
  // Against the right edge, and a square of the picture.
  assert.ok(x2 > 99.9 && x1 > 50, `${x1} ${x2}`)
  assert.ok(Math.abs((x2 - x1) * 1600 - (y2 - y1) * 1100) < 20)
  await shown(face(page))
  await camera(page).and(page.locator(':focus')).waitFor()
  // Without leaving the page: the centre of the fan has it too.
  assert.equal((await facesDrawn(page)).length, 9)
}

async function everywhere(page, address) {
  await page.goto(`${address}/?personne=I0001`)
  await panel(page).getByRole('tab', { name: 'Famille' }).click()
  await shown(panel(page).getByRole('button', { name: /Camille Valombre/ }).locator('img'))
  await page.keyboard.press('Control+k')
  await page.getByRole('combobox').fill('camille valombre')
  await shown(page.getByRole('option').first().locator('.face img'))
  await page.keyboard.press('Escape')

  // Two people of one picture, each with a frame of their own.
  const images = []
  for (const id of ['I0007', 'I0008']) {
    await page.goto(`${address}/?personne=${id}`)
    await shown(face(page))
    images.push(await face(page).screenshot())
    await camera(page).click()
    assert.match(await chooser(page).locator('[aria-current]').textContent(), /La famille devant[^]*portrait actuel/)
    await page.keyboard.press('Escape')
  }
  assert.ok(!images[0].equals(images[1]))
  assert.deepEqual(page.errors, [])
}

/** A photo of a telephone, that lies on its side and says so. */
async function sentAndTurned(page, address) {
  await page.goto(`${address}/?personne=I0002`)
  await camera(page).click()
  const [files] = await Promise.all([
    page.waitForEvent('filechooser'),
    chooser(page).getByRole('button', { name: 'Ajouter une photo' }).click(),
  ])
  await files.setFiles(`${MEDIA}photos/moulin.jpg`)
  await framing(page)
  const shape = () =>
    chooser(page).locator('.stage img').last().evaluate((one) => [one.naturalWidth, one.naturalHeight])
  const upright = await shape()
  assert.ok(upright[1] > upright[0], 'the photo lies on its side')
  await page.mouse.move(800, 480)
  for (let i = 0; i < 6; i++) await page.mouse.wheel(0, -150)
  await page.mouse.down()
  await page.mouse.move(700, 380, { steps: 4 })
  await page.mouse.up()
  // Turned here, the frame that is kept stays the one of the upright picture.
  await chooser(page).getByRole('button', { name: /^Tourner/ }).click()
  await page.waitForFunction(() => {
    const image = [...document.querySelectorAll('dialog .stage img')].at(-1)
    return image?.complete && image.naturalWidth > image.naturalHeight
  })
  const corners = await kept(page, () => save(page).click())
  assert.ok(corners[0] + corners[2] > 100 && corners[1] + corners[3] > 80, `${corners}`)
  await shown(face(page))

  // Among the documents, theirs, and a photo.
  const title = /^Photo ajoutée pour .*Vaudoré/
  await panel(page).getByRole('button', { name: title }).waitFor()
  await page.goto(`${address}/?vue=documents&qui=I0002&type=photo`)
  await page.getByText(title).first().waitFor()
  await page.goto(`${address}/?personne=I0002`)
  // Framed again: it starts where it was.
  await camera(page).click()
  await chooser(page).locator('li [aria-current]').click()
  await framing(page)
  const same = await kept(page, () => save(page).click())
  same.forEach((at, i) => assert.ok(Math.abs(at - corners[i]) < 0.2, `${same} is not ${corners}`))
  assert.deepEqual(page.errors, [])
}

/** Turned before the fine image is there: the one of the turn before comes all the same. */
async function turnedTooSoon(page, address) {
  const held = []
  const fine = '**/api/document/image?id=O0006&size=screen*'
  await page.route(fine, (route) => held.push(route))
  await page.goto(`${address}/?personne=I0011`)
  await camera(page).click()
  await picture(page, /La noce sort/).click()
  const small = chooser(page).locator('.stage img').first()
  const lies = (wanted) =>
    page.waitForFunction((wanted) => {
      const image = document.querySelector('dialog .stage img')
      return image?.complete && image.naturalWidth && image.naturalWidth > image.naturalHeight === wanted
    }, wanted)
  await lies(true)
  await chooser(page).getByRole('button', { name: /^Tourner/ }).click()
  await lies(false)
  while (held.length < 2) await page.waitForTimeout(20)
  for (const route of held) {
    const gone = page.waitForResponse(route.request().url())
    await route.continue()
    await (await gone).finished()
    await page.waitForTimeout(200)
  }
  await framing(page)
  const { width, height } = await small.boundingBox()
  assert.ok(Math.abs(width / height - 0.5) < 0.02, `stretched: ${width} x ${height}`)
  const [x1, y1, x2, y2] = await kept(page, () => save(page).click())
  assert.ok(Math.abs((x2 - x1) * 1600 - (y2 - y1) * 800) < 20, `${[x1, y1, x2, y2]} is not a square`)
  await page.unroute(fine)
  await shown(face(page))
  assert.deepEqual(page.errors, [])
}

async function goesWrong(page, address) {
  await page.goto(`${address}/?personne=I0009`)
  await camera(page).click()
  const field = chooser(page).locator('input[type=file]')
  await field.setInputFiles({ name: 'x.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('not a photo') })
  await chooser(page).getByRole('alert').getByText('Cette photo ne peut pas être lue').waitFor()

  // Closed while it is on its way: nothing opens later, nothing is said.
  const { promise: coming, resolve } = Promise.withResolvers()
  await page.route('**/api/photo*', resolve, { times: 1 })
  await field.setInputFiles(`${MEDIA}photos/noce.jpg`)
  const late = await coming
  await chooser(page).getByRole('button', { name: 'Envoi de la photo…' }).waitFor()
  await page.keyboard.press('Escape')
  await chooser(page).waitFor({ state: 'detached' })
  await late.abort().catch(() => {})

  // The tree cannot be written: the frame stays there for another try.
  await camera(page).click()
  await picture(page, GROUP).click()
  await framing(page)
  const refused = { status: 503, json: { detail: 'L’arbre ne peut pas être modifié pour l’instant. Rien n’a changé.' } }
  await page.route('**/api/portrait?*', (route) => route.fulfill(refused), { times: 1 })
  await save(page).click()
  await chooser(page).getByRole('alert').getByText('Rien n’a changé').waitFor()
  // Kept, but arbre.ged does not follow: it is said, and only once.
  await page.route('**/api/portrait?*', async (route) => {
    const answer = await route.fetch()
    await route.fulfill({ response: answer, headers: { ...answer.headers(), 'x-copy': 'late' } })
  })
  const copy = page.getByRole('alert').filter({ hasText: 'arbre.ged' })
  await kept(page, () => save(page).click())
  await shown(face(page))
  await copy.getByRole('button', { name: 'Compris' }).click()
  await copy.waitFor({ state: 'detached' })
  await camera(page).click()
  await chooser(page).locator('li [aria-current]').click()
  await framing(page)
  await kept(page, () => save(page).click())
  await page.waitForTimeout(200)
  assert.equal(await copy.count(), 0)
  await page.unroute('**/api/portrait?*')

  // Its file is gone: the initials are there again.
  await page.route('**/api/portrait/image?person=I0007*', (route) => route.fulfill({ status: 404, json: {} }))
  await page.goto(`${address}/?personne=I0007`)
  await face(page).waitFor({ state: 'detached' })
  assert.equal(await panel(page).locator('.portrait .face').innerText(), 'BV')
  await page.unroute('**/api/portrait/image?person=I0007*')
  // The browser itself notes these answers.
  page.errors.length = 0
}

async function takenAway(page, address) {
  await page.goto(`${address}/?personne=I0009`)
  await shown(face(page))
  await camera(page).click()
  await chooser(page).getByRole('button', { name: 'Retirer le portrait' }).click()
  await chooser(page).waitFor({ state: 'detached' })
  await face(page).waitFor({ state: 'detached' })
  assert.equal(await panel(page).locator('.portrait .face').innerText(), 'PD')
  await page.reload()
  await camera(page).waitFor()
  assert.equal(await face(page).count(), 0)
  // The picture is still the portrait of the others.
  await page.goto(`${address}/?personne=I0008`)
  await shown(face(page))
  assert.deepEqual(page.errors, [])
}

async function byFinger(page, address) {
  // The shortest way: a photo, and nothing else to do than to keep it.
  await page.goto(`${address}/?personne=I0012`)
  await camera(page).tap()
  const [files] = await Promise.all([
    page.waitForEvent('filechooser'),
    chooser(page).getByRole('button', { name: 'Ajouter une photo' }).tap(),
  ])
  await files.setFiles(`${MEDIA}portraits/chapeau.jpg`)
  await kept(page, () => save(page).tap())
  await shown(face(page))

  await page.goto(`${address}/?personne=I0010`)
  await camera(page).tap()
  const width = await page.evaluate(() => innerWidth)
  assert.equal((await chooser(page).boundingBox()).width, width)
  await picture(page, GROUP).tap()
  await framing(page)
  const box = await stage(page).boundingBox()
  const [x, y] = [box.x + box.width / 2, box.y + box.height / 2]
  const client = await page.context().newCDPSession(page)
  const touch = (type, ...points) =>
    client.send('Input.dispatchTouchEvent', { type, touchPoints: points.map(([x, y], id) => ({ x, y, id })) })
  const zoomed = () => chooser(page).getByRole('slider', { name: 'Zoom' }).inputValue().then(Number)
  const before = await zoomed()
  await touch('touchStart', [x - 30, y], [x + 30, y])
  for (let apart = 40; apart <= 120; apart += 20) await touch('touchMove', [x - apart, y], [x + apart, y])
  await touch('touchEnd')
  assert.ok((await zoomed()) > before + 10, 'two fingers do not zoom')
  // The picture follows the finger to the left: the circle goes to the right.
  await touch('touchStart', [x + 100, y])
  for (let by = 0; by <= 200; by += 40) await touch('touchMove', [x + 100 - by, y])
  await touch('touchEnd')
  for (const one of await chooser(page).getByRole('button').all()) {
    const { x, width: wide } = await one.boundingBox()
    assert.ok(x >= 0 && x + wide <= width, `${await one.innerText()} is cut`)
  }
  const [x1, , x2] = await kept(page, () => save(page).tap())
  assert.ok(x2 - x1 < 30 && (x1 + x2) / 2 > 55, `${x1} ${x2}`)
  await shown(face(page))
  assert.deepEqual(page.errors, [])
}

/** The way back of a telephone closes a dialog without any key: the page must not see one. */
async function wayBack(page, address) {
  await page.goto(`${address}/?personne=${CENTRE}`)
  await page.evaluate(() =>
    addEventListener('keydown', (event) => event.key === 'Escape' && event.stopImmediatePropagation(), true),
  )
  await camera(page).tap()
  await picture(page, GROUP).tap()
  await framing(page)
  await page.keyboard.press('Escape')
  await picture(page, GROUP).waitFor()
  await page.keyboard.press('Escape')
  await chooser(page).waitFor({ state: 'detached' })
  // It opens again.
  await camera(page).tap()
  await picture(page, GROUP).waitFor()
  assert.deepEqual(page.errors, [])
}

async function networkLost(page, address) {
  const network = page.context()
  const again = chooser(page).getByRole('button', { name: 'Réessayer' })
  await page.goto(`${address}/?personne=${CENTRE}`)
  await network.setOffline(true)
  await camera(page).click()
  await again.waitFor()
  await network.setOffline(false)
  await again.click()
  await picture(page, GROUP).waitFor()
  await network.setOffline(true)
  await picture(page, GROUP).click()
  await again.waitFor()
  await network.setOffline(false)
  await again.click()
  await framing(page)
  for (let i = 0; i < 5; i++) await stage(page).press('+')
  await network.setOffline(true)
  await save(page).click()
  await chooser(page).getByRole('alert').getByText('Le serveur ne répond pas').waitFor()
  await network.setOffline(false)
  // The frame is still the one that was chosen.
  const [x1, , x2] = await kept(page, () => save(page).click())
  assert.ok(x2 - x1 < 50, `${x1} ${x2}`)
  // The browser itself notes these failures.
  page.errors.length = 0
}

/** A button that goes away takes the focus with it: Escape still closes only one thing. */
async function oneStepAtATime(page, address) {
  const start = async () => {
    await page.goto(`${address}/?personne=${CENTRE}`)
    await camera(page).click()
    await picture(page, GROUP).waitFor()
  }
  const closes = async (gone, after) => {
    await page.keyboard.press('Escape')
    await gone.waitFor({ state: 'detached' })
    assert.equal(await panel(page).count(), 1, `Escape ${after} also closes the person`)
  }
  await start()
  await chooser(page).getByRole('button', { name: /^Chercher aussi dans/ }).click()
  await closes(chooser(page), 'once the records are there')

  await start()
  await page.route('**/api/photo*', () => {}, { times: 1 })
  const [files] = await Promise.all([
    page.waitForEvent('filechooser'),
    chooser(page).getByRole('button', { name: 'Ajouter une photo' }).click(),
  ])
  await files.setFiles(`${MEDIA}photos/noce.jpg`)
  await chooser(page).getByRole('button', { name: 'Envoi de la photo…' }).waitFor()
  await closes(chooser(page), 'while a photo is on its way')

  await start()
  await picture(page, GROUP).click()
  await framing(page)
  await page.route('**/api/portrait?*', (route) => route.fulfill({ status: 503, json: {} }), { times: 1 })
  await save(page).click()
  await chooser(page).getByRole('alert').waitFor()
  await closes(stage(page), 'after a refusal')
  await picture(page, GROUP).waitFor()
  page.errors.length = 0
}

/** Gone back without waiting for the answer: the portrait is there all the same. */
async function goneTooSoon(page, address) {
  await page.goto(`${address}/?personne=${CENTRE}`)
  await camera(page).click()
  await picture(page, GROUP).click()
  await framing(page)
  let answer
  const held = new Promise((resolve) => (answer = resolve))
  await page.route('**/api/portrait?*', async (route) => (await held, route.continue()), { times: 1 })
  const before = await face(page).getAttribute('src').catch(() => null)
  await save(page).click()
  await page.keyboard.press('Escape')
  await picture(page, GROUP).waitFor()
  answer()
  await page.waitForFunction((old) => document.querySelector('.panel .portrait img')?.getAttribute('src') !== old, before)
  assert.equal(await chooser(page).count(), 1, 'the photos close by themselves')
  await page.keyboard.press('Escape')
  await chooser(page).waitFor({ state: 'detached' })
}

async function narrow(page, address) {
  await page.setViewportSize({ width: 320, height: 568 })
  await page.goto(`${address}/?personne=${CENTRE}`)
  await camera(page).tap()
  await picture(page, GROUP).tap()
  await framing(page)
  const { x, width } = await save(page).boundingBox()
  assert.ok(x + width <= 320, `Enregistrer is cut: it ends at ${x + width}`)
}

/** Any portrait, for a tree that the server does not know. */
export async function invented(page) {
  const body = await readFile(`${MEDIA}portraits/chapeau.jpg`)
  await page.route('**/api/portrait/image*', (route) => route.fulfill({ body, contentType: 'image/jpeg' }))
}

/**
 * The documents of the invented family: twelve, of which one has lost its file (O0005),
 * one is a PDF of two pages (O0004) and one is only perhaps about somebody (O0007).
 */
import assert from 'node:assert/strict'

const LOST = 'Acte dont l\'image manque'
const BOOKLET = 'Livret de famille'
const GROUP = 'La famille devant la maison'

export async function checkDocuments(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  const page = await open({ ...COMPUTER, ...still })
  await gallery(page)
  await filters(page)
  await index(page, address)
  await moving(page, address)
  await turning(page, address)
  await comparing(page, address)
  await around(page, address)
  await lateAnswers(page, address)
  await noFile(page, address)
  await searchedFromAFilter(page, address)
  await backOnline(page, address)
  await manyDocuments(page, address)
  await onPhone(await open({ ...PHONE, ...still }), address)
  await signedOut(page, address)
}

const viewer = (page) => page.getByRole('dialog', { name: 'Visionneuse' })
const cards = (page) => page.locator('main li')
const count = (page) => viewer(page).locator('.count')
const caption = (page) => viewer(page).locator('.caption h2')
const drawn = (page) => viewer(page).locator('.document')
const waitAddress = (page, asked) => page.waitForURL((url) => url.search === asked)

async function shows(page, title) {
  await caption(page).first().and(page.getByText(title, { exact: true })).waitFor()
}

/** Until the image is there and nothing moves. */
async function isDrawn(page, slot = 0) {
  await page.waitForFunction((slot) => {
    const shown = document.querySelectorAll('dialog .document')[slot]
    const images = shown?.querySelectorAll('img') ?? []
    return shown?.clientWidth && images.length > 1 && [...images].every((one) => one.complete && one.naturalWidth)
  }, slot)
}

async function gallery(page) {
  const asked = []
  const note = (request) => request.url().includes('/document/image') && asked.push(new URL(request.url()).searchParams.get('size'))
  page.on('request', note)
  await page.getByRole('button', { name: 'Documents' }).click()
  await waitAddress(page, '?vue=documents')
  await cards(page).nth(11).waitFor()
  // Every one that has a file is seen, a PDF too; the one that has none says it.
  await page.waitForFunction(
    () => [...document.querySelectorAll('main img')].filter((one) => one.complete && one.naturalWidth).length === 11,
  )
  await cards(page).filter({ hasText: LOST }).getByText('Fichier introuvable').waitFor()
  page.off('request', note)
  assert.deepEqual([...new Set(asked)], ['small'])
  // The date of an event is not said to be the one of the document.
  assert.match(await cards(page).filter({ hasText: 'La noce sort' }).innerText(), /événement : 27 mai 1960/)
  await page.goBack()
  await page.locator('canvas').waitFor()
  await page.goForward()
  await cards(page).first().waitFor()
  assert.deepEqual(page.errors, [])
}

async function filters(page) {
  const button = page.getByRole('button', { name: /^Filtrer/ })
  const menu = page.getByRole('group', { name: 'Filtrer et trier' })
  const shown = async (number) => {
    await page.waitForFunction((number) => document.querySelectorAll('main li').length === number, number)
  }
  await button.click()
  await menu.getByRole('combobox', { name: 'Type' }).selectOption({ label: 'Actes et sources (5)' })
  await shown(5)
  await menu.getByRole('combobox', { name: 'Personne' }).selectOption({ label: 'Barnabé Valombre, 1901 – 1958 (3)' })
  await shown(3)
  await page.getByText('3 documents sur 12').waitFor()
  // Only identifiers: an address stays in the history of the browser.
  await waitAddress(page, '?vue=documents&qui=I0007&type=acte')
  await page.reload()
  await shown(3)
  await page.goBack()
  await shown(5)
  await page.getByRole('button', { name: 'Retirer le filtre : Actes et sources' }).click()
  await shown(12)

  await button.click()
  await menu.getByLabel('De l’année').fill('1890')
  await menu.getByLabel('À l’année').fill('1900')
  await menu.getByLabel('À l’année').press('Enter')
  await page.getByText('3 documents sur 12, sans compter 3 sans date précise').waitFor()
  await menu.getByRole('combobox', { name: 'Lieu' }).selectOption({ index: 1 })
  await page.keyboard.press('Escape')
  await menu.waitFor({ state: 'detached' })
  await button.and(page.locator(':focus')).waitFor()
  await page.getByRole('button', { name: /^Retirer le filtre/ }).first().waitFor()
  await page.goto(`${page.url().split('?')[0]}?vue=documents&qui=I0001&type=lieu`)
  await page.getByText('Rien avec ces filtres').waitFor()
  // The keyboard is never lost with what goes away.
  const said = page.locator('.said')
  await page.getByRole('button', { name: 'Tout montrer' }).press('Enter')
  await shown(12)
  await said.and(page.locator(':focus')).waitFor()
  await page.goto(`${page.url().split('?')[0]}?vue=documents&qui=I0007&type=acte`)
  for (const left of ['Actes et sources', null]) {
    await page.getByRole('button', { name: /^Retirer le filtre/ }).first().press('Enter')
    if (left) await page.getByRole('button', { name: `Retirer le filtre : ${left}` }).and(page.locator(':focus')).waitFor()
  }
  await said.and(page.locator(':focus')).waitFor()
  await button.click()
  await menu.getByRole('combobox', { name: 'Type' }).selectOption('acte')
  await menu.getByRole('button', { name: 'Tout montrer' }).press('Enter')
  await menu.getByRole('combobox', { name: 'Personne' }).and(page.locator(':focus')).waitFor()
  // What the open filters leave out, in the viewer then closed.
  await page.goto(`${page.url().split('?')[0]}?vue=documents&type=acte&document=O0010`)
  await isDrawn(page)
  await page.keyboard.press('Escape')
  await page.locator('.said button:focus').press('Enter')
  await shown(12)
  assert.deepEqual(page.errors, [])
}

async function index(page, address) {
  await page.getByRole('button', { name: 'Index' }).click()
  const titles = () => page.locator('td.title button').allInnerTexts()
  const heading = page.getByRole('columnheader', { name: 'Titre' })
  await page.getByRole('columnheader', { name: 'Date' }).and(page.locator('[aria-sort=ascending]')).waitFor()
  await heading.getByRole('button').click()
  await heading.and(page.locator('[aria-sort=ascending]')).waitFor()
  const sorted = await titles()
  assert.deepEqual(sorted, [...sorted].sort(new Intl.Collator('fr').compare))
  await heading.getByRole('button').click()
  await waitAddress(page, '?vue=index&tri=-titre')
  await page.reload()
  await heading.and(page.locator('[aria-sort=descending]')).waitFor()
  assert.deepEqual(await titles(), sorted.reverse())
  // The viewer follows the same order.
  await page.locator('tbody tr').nth(1).click({ position: { x: 700, y: 30 } })
  assert.match(await count(page).innerText(), /2\s*\/\s*12|2.*12/s)
  await shows(page, sorted[1])
  await page.keyboard.press('Escape')
  await viewer(page).waitFor({ state: 'detached' })
  assert.deepEqual(page.errors, [])
}

/** Zoom, moves and pages, on the booklet. */
async function moving(page, address) {
  await page.goto(`${address}/?vue=documents`)
  await cards(page).filter({ hasText: BOOKLET }).getByRole('button').focus()
  await page.keyboard.press('Enter')
  await shows(page, BOOKLET)
  await isDrawn(page)
  await waitAddress(page, '?vue=documents&document=O0004')
  assert.ok(await page.evaluate(() => document.activeElement.closest('dialog')))
  const box = () => drawn(page).boundingBox()
  const whole = await box()
  const [x, y] = [whole.x + whole.width * 0.25, whole.y + whole.height * 0.3]
  const under = async () => {
    const { x: left, y: top, width, height } = await box()
    return [(x - left) / width, (y - top) / height]
  }
  const larger = page.waitForRequest((request) => request.url().includes('size=full'))
  await page.mouse.move(x, y)
  for (let i = 0; i < 6; i++) await page.mouse.wheel(0, -150)
  await larger
  await page.waitForTimeout(100)
  const [across, down] = await under()
  assert.ok(Math.abs(across - 0.25) < 0.01 && Math.abs(down - 0.3) < 0.01, `${across}, ${down}`)
  const close = await box()
  assert.ok(close.width > 3 * whole.width)
  await page.mouse.down()
  await page.mouse.move(x + 40, y + 30, { steps: 4 })
  await page.mouse.up()
  const moved = await box()
  assert.deepEqual([moved.x - close.x, moved.y - close.y].map(Math.round), [40, 30])
  // It never leaves the screen, however far it is pushed.
  for (let i = 0; i < 80; i++) await page.keyboard.press('ArrowUp')
  assert.ok((await box()).y < 100)
  await page.keyboard.press('0')
  assert.deepEqual(await box(), whole)

  await viewer(page).getByRole('status').getByText('1 / 2').waitFor()
  await page.keyboard.press('PageDown')
  await viewer(page).getByRole('status').getByText('2 / 2').waitFor()
  await isDrawn(page)
  assert.ok(await viewer(page).getByRole('button', { name: 'Page suivante' }).isDisabled())

  // From one to the next, then back at once to the gallery.
  await page.keyboard.press('ArrowRight')
  await page.waitForURL(/document=O0002$/)
  await shows(page, 'Carte postale de Valbrume')
  await viewer(page).getByRole('button', { name: 'Document précédent' }).click()
  await shows(page, BOOKLET)
  await page.goBack()
  await viewer(page).waitFor({ state: 'detached' })
  await waitAddress(page, '?vue=documents')
  await page.locator('[data-document=O0004]:focus').waitFor()
  assert.deepEqual(page.errors, [])
}

async function turning(page, address) {
  await page.goto(`${address}/?vue=documents&document=O0001`)
  await isDrawn(page)
  const turn = viewer(page).getByRole('button', { name: 'Tourner d’un quart de tour' })
  const upright = async () => {
    const { width, height } = await drawn(page).boundingBox()
    return height > width
  }
  assert.ok(!(await upright()))
  // It cannot be kept: it says so, and is as before.
  await page.route('**/turn?*', (route) => route.abort(), { times: 1 })
  await turn.click()
  await viewer(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  assert.ok(!(await upright()))
  page.errors.length = 0
  const kept = page.waitForResponse((answer) => answer.request().method() === 'PUT')
  await page.keyboard.press('r')
  assert.ok(await upright())
  assert.equal((await kept).status(), 204)
  // In the gallery behind, then after a reload.
  const thumbnail = () =>
    page.waitForFunction(() => {
      const image = document.querySelector('[data-document=O0001] img')
      return image?.complete && image.naturalHeight > image.naturalWidth
    })
  await thumbnail()
  await page.reload()
  await isDrawn(page)
  await page.waitForFunction(() => {
    const { width, height } = document.querySelector('dialog .document').getBoundingClientRect()
    return height > width
  })
  await thumbnail()
  // Pressed fast, the last one stays.
  const last = page.waitForResponse((answer) => answer.url().endsWith('degrees=0'))
  for (let i = 0; i < 3; i++) await page.keyboard.press('r')
  await last
  assert.ok(!(await upright()))
  assert.deepEqual(page.errors, [])
}

async function comparing(page, address) {
  await page.goto(`${address}/?vue=documents&document=O0001`)
  await isDrawn(page)
  await viewer(page).getByRole('button', { name: 'Comparer' }).click()
  const options = page.getByRole('option')
  await options.first().waitFor()
  assert.equal(await options.count(), 11)
  await page.keyboard.type('chapeau')
  await page.waitForFunction(() => document.querySelectorAll('[role=option]').length === 1)
  await page.keyboard.press('Enter')
  await waitAddress(page, '?vue=documents&document=O0001&avec=O0010')
  // The keys are for the one that just came, and the frame says so.
  await page.waitForFunction(() => document.querySelectorAll('.stage')[1] === document.activeElement)
  await page.reload()
  await isDrawn(page, 0)
  await isDrawn(page, 1)
  assert.deepEqual(await caption(page).allInnerTexts(), [GROUP, 'Portrait au chapeau'])
  const [one, other] = await Promise.all([0, 1].map((slot) => drawn(page).nth(slot).boundingBox()))
  assert.ok(one.x + one.width <= 800 && other.x >= 800)
  // However long, a title is not over its document.
  await page.goto(`${address}/?vue=documents&document=O0001&avec=O0009`)
  await isDrawn(page, 1)
  const [under, title] = [await drawn(page).nth(1).boundingBox(), await caption(page).nth(1).boundingBox()]
  assert.ok(under.y + under.height <= title.y, `${under.y + under.height}, ${title.y}`)
  await page.goBack()
  await isDrawn(page, 1)
  // The keys are for the one that was touched last.
  await page.mouse.click(1200, 400)
  await page.keyboard.press('+')
  assert.deepEqual(await viewer(page).getByRole('button', { name: 'Voir tout' }).allInnerTexts(), ['100 %', '140 %'])
  await page.keyboard.press('i')
  await viewer(page).getByRole('complementary').getByRole('heading', { name: 'Portrait au chapeau' }).waitFor()
  // One thing at a time.
  await page.keyboard.press('Escape')
  await waitAddress(page, '?vue=documents&document=O0001')
  await page.keyboard.press('Escape')
  await viewer(page).waitFor({ state: 'detached' })

  // The comparison leaves nothing in the history: Back leaves the viewer.
  await page.goto(`${address}/?vue=documents`)
  await cards(page).filter({ hasText: GROUP }).getByRole('button').click()
  await viewer(page).getByRole('button', { name: 'Comparer' }).click()
  await options.first().waitFor()
  await page.keyboard.type('chapeau')
  await page.keyboard.press('Enter')
  await isDrawn(page, 1)
  await page.keyboard.press('Escape')
  await waitAddress(page, '?vue=documents&document=O0001')
  await page.goBack()
  await waitAddress(page, '?vue=documents')

  // Too narrow for two side by side: one over the other.
  await page.setViewportSize({ width: 800, height: 900 })
  await page.goto(`${address}/?vue=documents&document=O0001&avec=O0010`)
  await isDrawn(page)
  await isDrawn(page, 1)
  const [above, below] = await Promise.all([0, 1].map((slot) => drawn(page).nth(slot).boundingBox()))
  assert.ok(above.y + above.height < below.y)
  await page.setViewportSize({ width: 1600, height: 1000 })
  await isDrawn(page, 1)
  assert.deepEqual(page.errors, [])
}

/** To the people, from the panel, from the search. */
async function around(page, address) {
  const panel = page.locator('.panel')
  const name = panel.getByRole('heading', { level: 2 })
  const about = viewer(page).getByRole('complementary')
  await page.goto(`${address}/?document=O0007`)
  // Only perhaps about the miller: never among those it is about.
  await about.getByRole('heading', { name: 'Pistes' }).waitFor()
  const said = await about.innerText()
  assert.match(said, /Personnes\s+PD\s+Phelim Dunmorrin[^]*Pistes[^]*Rien ne prouve encore[^]*Barnabé Valombre[^]*\(piste\)/)
  // The documents to compare name him too, a moment later.
  await about.getByRole('button', { name: /^Barnabé Valombre\s+1901/ }).click()
  await name.getByText('Barnabé Valombre').waitFor()
  await viewer(page).waitFor({ state: 'detached' })
  await waitAddress(page, '?personne=I0007')
  await page.goBack()
  await about.waitFor()
  await page.goForward()

  // His documents only, one after the other, then back to his panel.
  const booklet = panel.getByRole('button', { name: BOOKLET }).first()
  await booklet.click()
  await isDrawn(page)
  await waitAddress(page, '?personne=I0007&document=O0004')
  assert.match(await count(page).innerText(), /\b5\s*$/)
  await page.keyboard.press('Escape')
  await viewer(page).waitFor({ state: 'detached' })
  await booklet.and(page.locator(':focus')).waitFor()

  // The same ones when the panel is over the gallery.
  await page.goto(`${address}/?vue=documents&personne=I0007&document=O0004`)
  await isDrawn(page)
  assert.match(await count(page).innerText(), /\b5\s*$/)
  await page.goto(`${address}/?personne=I0007`)
  await name.waitFor()

  await page.keyboard.press('Control+k')
  await page.keyboard.type('carte postale')
  await page.getByRole('option').first().waitFor()
  await page.keyboard.press('Enter')
  await shows(page, 'Carte postale de Valbrume')
  await about.getByText('L’arbre ne le rattache à personne.').waitFor()
  // Over the viewer too, and Escape closes the search first.
  await page.keyboard.press('Control+k')
  await page.getByRole('combobox').waitFor()
  await page.keyboard.press('Escape')
  await page.getByRole('combobox').waitFor({ state: 'detached' })
  await shows(page, 'Carte postale de Valbrume')
  await viewer(page).getByRole('button', { name: 'Fermer la visionneuse' }).click()
  await viewer(page).waitFor({ state: 'detached' })
  await name.waitFor()
  assert.deepEqual(page.errors, [])
}

/** The answer about a document comes when another one is already shown. */
async function lateAnswers(page, address) {
  await page.goto(`${address}/?vue=documents`)
  await cards(page).first().waitFor()
  const { promise: asked, resolve } = Promise.withResolvers()
  await page.route('**/api/document?id=O0010', resolve, { times: 1 })
  await cards(page).filter({ hasText: 'Portrait au chapeau' }).getByRole('button').click()
  const late = await asked
  // What the gallery knows is there at once.
  await shows(page, 'Portrait au chapeau')
  await page.keyboard.press('ArrowRight')
  const title = viewer(page).getByRole('complementary').getByRole('heading', { level: 2 })
  await title.getByText('Contrat de mariage').waitFor()
  await late.continue()
  await (await late.request().response()).finished()
  await page.waitForTimeout(100)
  assert.match(await title.innerText(), /^Contrat de mariage/)
  await page.keyboard.press('Escape')
  assert.deepEqual(page.errors, [])
}

async function noFile(page, address) {
  await page.goto(`${address}/?document=O0005`)
  await viewer(page).getByText('Fichier introuvable').waitFor()
  await shows(page, LOST)
  await viewer(page).getByRole('complementary').getByText('Registres de Valbrume').waitFor()
  assert.deepEqual(page.errors, [])

  // One that is there and cannot be read.
  await page.route('**/image?id=O0003*', (route) => route.fulfill({ status: 422, json: {} }))
  await page.goto(`${address}/?vue=documents&document=O0003`)
  await viewer(page).getByText('Ce document ne peut pas être affiché').waitFor()
  await page.keyboard.press('Escape')
  await cards(page).filter({ hasText: 'Page de registre' }).getByText('Aperçu impossible').waitFor()
  await page.unroute('**/image?id=O0003*')
  await page.goto(`${address}/?document=O9999`)
  await viewer(page).getByText('Ce document n’est pas dans l’arbre.').waitFor()
  await viewer(page).getByText('Document inconnu').waitFor()
  assert.equal(await viewer(page).getByText('abîmé').count(), 0)
  await viewer(page).getByRole('complementary').getByText('Aucune information').waitFor()
  assert.equal(await viewer(page).getByText('Chargement…').count(), 0)
  await page.keyboard.press('Escape')
  await viewer(page).waitFor({ state: 'detached' })
  // The browser itself notes these answers.
  page.errors.length = 0

  // The server cannot for now: it is not the fault of the file, and it comes back.
  const busy = (route) => route.fulfill({ status: 503, json: { detail: 'Ce document ne peut pas être lu pour l’instant.' } })
  await page.route('**/image?id=O0003*', busy)
  await page.goto(`${address}/?vue=documents&document=O0003`)
  await viewer(page).getByRole('alert').getByText('ne peut pas être lu pour l’instant').waitFor()
  assert.equal(await viewer(page).getByText('abîmé').count(), 0)
  await page.unroute('**/image?id=O0003*')
  await viewer(page).getByRole('button', { name: 'Réessayer' }).click()
  await isDrawn(page)
  // The keys still answer, though the button is gone.
  assert(await page.evaluate(() => document.activeElement.classList.contains('stage')))
  await page.keyboard.press('Escape')
  // Its thumbnail comes back by itself.
  await page.waitForFunction(() => document.querySelector('[data-document=O0003] img')?.naturalWidth)

  // Its pages could not be counted: the first one is there, and the others come back.
  await page.route(
    '**/api/document?id=O0004',
    async (route) => {
      const found = await (await route.fetch()).json()
      await route.fulfill({ json: { ...found, pages: null, all_pages: null } })
    },
    { times: 1 },
  )
  await page.goto(`${address}/?vue=documents&document=O0004`)
  await viewer(page).getByRole('alert').getByText('Le nombre de pages n’est pas connu').waitFor()
  await isDrawn(page)
  assert.equal(await viewer(page).getByRole('button', { name: 'Page suivante' }).count(), 0)
  await viewer(page).getByRole('button', { name: 'Réessayer' }).click()
  await viewer(page).getByRole('button', { name: 'Page suivante' }).click()
  await isDrawn(page)
  assert.equal(await viewer(page).getByRole('alert').count(), 0)

  // Without the list of the others, the viewer says it.
  await page.route('**/api/documents', (route) => route.abort(), { times: 1 })
  await page.goto(`${address}/?document=O0001`)
  await viewer(page).getByRole('button', { name: /^Liste non chargée/ }).click()
  await count(page).waitFor()

  await page.route('**/api/documents', (route) => route.abort(), { times: 1 })
  await page.goto(`${address}/?vue=documents`)
  await page.getByText('Le serveur ne répond pas.').waitFor()
  await page.getByRole('button', { name: 'Réessayer' }).click()
  await cards(page).first().waitFor()
  page.errors.length = 0
}

/** A document that the filter leaves out, found by the search: the filter is still there after. */
async function searchedFromAFilter(page, address) {
  await page.goto(`${address}/?vue=documents&type=acte`)
  await cards(page).nth(4).waitFor()
  await page.keyboard.press('Control+k')
  await page.keyboard.type('noce')
  await page.waitForFunction(() => document.querySelectorAll('[role=option]').length === 1)
  await page.keyboard.press('Enter')
  await shows(page, 'La noce sort de l\'église')
  // Among all of them, since it is not one of the five.
  assert.match(await count(page).innerText(), /\b12\s*$/)
  await page.goBack()
  await viewer(page).waitFor({ state: 'detached' })
  await waitAddress(page, '?vue=documents&type=acte')
  assert.equal(await cards(page).count(), 5)
  assert.deepEqual(page.errors, [])
}

/** The network goes away between two documents, then comes back. */
async function backOnline(page, address) {
  await page.goto(`${address}/?vue=documents&document=O0010`)
  await isDrawn(page)
  // The list too: without it, there is no next one.
  await count(page).waitFor()
  await page.context().setOffline(true)
  await page.keyboard.press('ArrowRight')
  await viewer(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  await shows(page, 'Contrat de mariage passé devant le notaire de Sainte-Orline, avec la liste du trousseau, des outils du moulin et des deux prés du bord de l\'eau')
  await page.context().setOffline(false)
  await viewer(page).getByRole('button', { name: 'Réessayer' }).click()
  await viewer(page).getByRole('complementary').getByText('Léonard de Valombre').waitFor()
  await viewer(page).getByRole('alert').waitFor({ state: 'detached' })
  // Nothing is wrong with the document: it is there again.
  await isDrawn(page)
  // The browser itself notes that it was offline.
  page.errors.length = 0
}

/** As many documents as a real tree can have: copies of one, a year apart. */
async function showMany(page) {
  // One in five is a wide one.
  const copied = (route) =>
    route.continue({ url: route.request().url().replace(/id=C(\d+)/, (_, i) => `id=${i % 5 ? 'O0001' : 'O0007'}`) })
  await page.route('**/api/document?id=C*', copied)
  await page.route('**/image?id=C*', copied)
  await page.route('**/api/documents', async (route) => {
    const library = await (await route.fetch()).json()
    const one = library.documents.find(({ id }) => id === 'O0001')
    library.documents = Array.from({ length: 170 }, (_, i) => ({
      ...one,
      id: `C${i}`,
      title: i % 7 === 3 ? 'Anticonstitutionnellement'.repeat(6) : `Lettre ${i}, où il est question du moulin, de la grange et du partage des prés du bord de l’eau`,
      date: `${1700 + i}`,
      from: `${1700 + i}-01-01`,
      to: `${1700 + i}-12-31`,
    }))
    await route.fulfill({ json: library })
  })
}

async function manyDocuments(page, address) {
  await showMany(page)
  const asked = []
  const note = (request) => /image\?id=C/.test(request.url()) && asked.push(new URL(request.url()).searchParams)
  page.on('request', note)
  await page.goto(`${address}/?vue=documents`)
  await cards(page).nth(169).waitFor({ state: 'attached' })
  // On a busy machine, the network is quiet before the first image is asked for.
  for (let i = 0; i < 100 && asked.length < 12; i++) await page.waitForTimeout(100)
  await page.waitForLoadState('networkidle')
  page.off('request', note)
  // Only what is near the screen, the first ones first, and never the document itself.
  assert.ok(asked.length >= 12 && asked.length < 85, `${asked.length} thumbnails for the first screen`)
  assert.ok(asked.slice(0, 6).every((one) => Number(one.get('id').slice(1)) < 12), 'the first screen waits')
  assert.deepEqual([...new Set(asked.map((one) => one.get('size')))], ['small'])

  // Closed, the viewer leaves the page where it was.
  await page.evaluate(() => scrollTo(0, 3000))
  await page.waitForTimeout(300)
  const from = await page.evaluate(
    () => [...document.querySelectorAll('main li button')].find((one) => one.getBoundingClientRect().top > 200).dataset.document,
  )
  const clicked = page.locator(`[data-document=${from}]`)
  // Its place on the screen: the scroll moves by itself when a line above takes its height late.
  const { y } = await clicked.boundingBox()
  await clicked.click()
  await isDrawn(page)
  await page.keyboard.press('Escape')
  await page.locator(`[data-document=${from}]:focus`).waitFor()
  const moved = Math.abs((await clicked.boundingBox()).y - y)
  assert.ok(moved <= 1, `the page moved by ${moved} px`)
  // Forty documents further, the last one that was seen is on the screen.
  await page.keyboard.press('Enter')
  await isDrawn(page)
  for (let i = 0; i < 40; i++) await page.keyboard.press('ArrowRight')
  await page.keyboard.press('Escape')
  const last = page.locator(`[data-document=C${Number(from.slice(1)) + 40}]:focus`)
  await last.waitFor()
  const box = await last.boundingBox()
  assert.ok(box.y >= 0 && box.y + box.height <= page.viewportSize().height, `${box.y}, out of the screen`)
  // What was only passed over is not even asked for.
  asked.length = 0
  page.on('request', note)
  await page.keyboard.press('Enter')
  await page.evaluate(() => {
    window.pressed = []
    addEventListener('keydown', () => window.pressed.push(performance.now()), true)
  })
  for (let i = 0; i < 60; i++) await page.keyboard.press('ArrowRight')
  await isDrawn(page)
  page.off('request', note)
  // On a busy machine, a key that comes late leaves the time to look.
  const looks = await page.evaluate(() => window.pressed.filter((at, i, all) => at - all[i - 1] > 200).length)
  const large = asked.filter((one) => one.get('size') === 'screen')
  assert.ok(large.length <= 4 + looks, `${large.length} large images for ${1 + looks} looked at`)
  await page.keyboard.press('Escape')

  // Filtered from far down, the documents are seen from the first one.
  await page.evaluate(() => scrollTo(0, 3000))
  await page.getByRole('button', { name: /^Filtrer/ }).click()
  await page.getByRole('combobox', { name: 'Type' }).selectOption('photo')
  await page.waitForFunction(() => scrollY === 0)
  // The invented documents that are still on their way must not reach the server.
  await page.goto('about:blank')
  // A page that comes slowly says so.
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  await page.route('**/api/documents', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500))
    await route.continue()
  })
  await page.goto(`${address}/?vue=documents`)
  await page.getByText('Chargement…').waitFor()
  await cards(page).first().waitFor()
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  assert.deepEqual(page.errors, [])
}

async function onPhone(page, address) {
  /** Nothing too small for a finger, nothing out of the screen, nothing under another. */
  const fits = async (where, inside) => {
    const { width } = page.viewportSize()
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0, where)
    for (const one of await page.locator(inside).all()) {
      if (!(await one.isVisible())) continue
      const box = await one.boundingBox()
      const said = `${where} at ${width}: ${(await one.getAttribute('aria-label')) ?? (await one.innerText())}`
      assert.ok(box.width >= 40 && box.height >= 40, `${said} is small, ${box.width} x ${box.height}`)
      assert.ok(box.x >= 0 && box.x + box.width <= width + 0.5, `${said} is cut`)
    }
  }
  const controls = 'header button, footer button, nav button, .menu select, .menu input, .filter'
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 780 })
    for (const view of ['documents', 'index']) {
      await page.goto(`${address}/?vue=${view}&type=acte`)
      await page.locator('[data-document]').first().waitFor()
      await page.getByRole('button', { name: /^Filtrer/ }).tap()
      await fits(view, controls)
      await page.keyboard.press('Escape')
    }
    await page.goto(`${address}/?vue=documents&document=O0004`)
    await isDrawn(page)
    await fits('viewer', 'dialog button')
    // The controls of the page are not on each other.
    const boxes = await Promise.all((await page.locator('dialog button:visible').all()).map((one) => one.boundingBox()))
    for (const [i, a] of boxes.entries()) {
      for (const b of boxes.slice(i + 1)) {
        const apart =
          a.x + a.width <= b.x + 1 || b.x + b.width <= a.x + 1 || a.y + a.height <= b.y + 1 || b.y + b.height <= a.y + 1
        assert.ok(apart, `two controls are on each other at ${width}`)
      }
    }
  }
  // A document without its file: its title is not under the buttons either.
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 780 })
    await page.goto(`${address}/?vue=documents&document=O0005`)
    await viewer(page).getByText('Fichier introuvable').waitFor()
    await viewer(page).getByText(/^source : 9 décembre 1960/).waitFor()
    const text = await viewer(page).locator('.caption').boundingBox()
    for (const name of ['Document précédent', 'Document suivant']) {
      const button = await viewer(page).getByRole('button', { name }).boundingBox()
      assert.ok(text.y + text.height <= button.y + 1, `the title is under "${name}" at ${width}`)
    }
  }
  // On its side, or zoomed twice: the document has most of the height.
  for (const [width, height] of [[844, 390], [640, 360]]) {
    await page.setViewportSize({ width, height })
    for (const id of ['O0004', 'O0009']) {
      await page.goto(`${address}/?vue=documents&document=${id}`)
      await isDrawn(page)
      const [box, title] = [await drawn(page).boundingBox(), await viewer(page).locator('.caption').boundingBox()]
      assert.ok(box.height > 0.6 * height, `${box.height} px high at ${width} x ${height}`)
      assert.ok(title.y + title.height <= box.y, `the title is over the document at ${width} x ${height}`)
      await fits('viewer', 'dialog button')
    }
  }
  await page.setViewportSize({ width: 390, height: 844 })
  // However many documents, the page is as wide as the telephone.
  await showMany(page)
  for (const width of [320, 360, 390]) {
    await page.setViewportSize({ width, height: 844 })
    for (const view of ['documents', 'index']) {
      await page.goto(`${address}/?vue=${view}`)
      await page.locator('[data-document]').nth(169).waitFor({ state: 'attached' })
      await page.waitForFunction(() => document.querySelector('main img')?.naturalWidth)
      await fits(`many ${view}`, `${controls}, [data-document=C0], [data-document=C3]`)
    }
  }
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  await page.goto(`${address}/?vue=documents&document=O0004`)
  await isDrawn(page)

  const touch = await page.context().newCDPSession(page)
  const send = (type, ...points) =>
    touch.send('Input.dispatchTouchEvent', { type, touchPoints: points.map(([x, y], id) => ({ x, y, id })) })
  const zoom = viewer(page).getByRole('button', { name: 'Voir tout' })
  // Two fingers that part, then one that swipes.
  await send('touchStart', [170, 400], [220, 400])
  for (let i = 1; i <= 5; i++) await send('touchMove', [170 - 10 * i, 400], [220 + 10 * i, 400])
  await send('touchEnd')
  assert.match(await zoom.innerText(), /^(29|30|31)\d %$/)
  await zoom.tap()
  // Two taps come closer, two more show the whole again.
  for (const wanted of ['300 %', '100 %']) {
    for (let i = 0; i < 2; i++) {
      await send('touchStart', [200, 400])
      await send('touchEnd')
    }
    await zoom.getByText(wanted).waitFor()
    // Not a third tap of the same series.
    await page.waitForTimeout(600)
  }
  // A finger that goes down the screen does not change the document.
  await send('touchStart', [200, 300])
  for (let i = 1; i <= 5; i++) await send('touchMove', [200 + 14 * i, 300 + 40 * i])
  await send('touchEnd')
  assert.match(page.url(), /document=O0004$/)
  await send('touchStart', [300, 400])
  for (let i = 1; i <= 5; i++) await send('touchMove', [300 - 30 * i, 402])
  await send('touchEnd')
  await page.waitForURL(/document=O0002$/)

  // At once after the swipe. The information is over the document: it closes first.
  await viewer(page).getByRole('button', { name: 'Informations' }).tap()
  await viewer(page).getByRole('complementary').getByText('L’arbre ne le rattache à personne.').waitFor()
  await page.keyboard.press('Escape')
  await viewer(page).getByRole('complementary').waitFor({ state: 'detached' })
  await page.keyboard.press('Escape')
  await viewer(page).waitFor({ state: 'detached' })
  assert.deepEqual(page.errors, [])
  await page.close()
}

/** Signed in again, the same document is open; signed out, nothing can be asked for. */
async function signedOut(page, address) {
  await page.goto(`${address}/?vue=documents&type=photo&document=O0001`)
  await isDrawn(page)
  await page.context().clearCookies()
  await page.keyboard.press('ArrowRight')
  await page.getByLabel('Mot de passe').fill('famille fictive')
  await page.keyboard.press('Enter')
  await isDrawn(page)
  assert.match(page.url(), /\?vue=documents&document=O\d+&type=photo$/)
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Menu', exact: true }).click()
  await page.getByRole('button', { name: 'Se déconnecter' }).click()
  await page.getByLabel('Mot de passe').waitFor()
  // Neither the server nor the cache of the browser gives an image any more.
  const status = await page.evaluate(async () => {
    const image = '/api/document/image?id=O0001&size=small&page=1'
    const kept = await fetch(image, { cache: 'only-if-cached', mode: 'same-origin' }).catch(() => null)
    return [(await fetch(image)).status, kept?.ok ?? false]
  })
  assert.deepEqual(status, [401, false])
  await page.close()
}

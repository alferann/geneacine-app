/**
 * What a model reads on a document. The register (O0003) of the invented family was read
 * already; its contract (O0009) is read here by the false Codex of the tests: never the true one.
 */
import assert from 'node:assert/strict'
import { falseModels } from './fakes.mjs'

const REGISTER = '/?vue=documents&document=O0003'
/** What the server says beside the readings. */
const NONE = { title: null, summary: null }
const NOTHING = {
  resting: null,
  running: true,
  kept: null,
  removed: [],
  caption: { title: '', summary: '', reading: null, page: null, own: NONE, outdated: false },
}
const CONTRACT = '/?vue=documents&document=O0009'

export async function checkReading(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  const page = await open({ ...COMPUTER, ...still })
  await story(page, address)
  await onlyActs(page, address)
  await everyLine(page, address)
  await doubts(page, address)
  await byKeyboard(page, address)
  await onTheImage(page, address)
  await besideAnother(page, address)
  await fileThatChanged(page, address)
  await severalPages(page, address)
  await anyAnswer(page, address)
  await turnedPart(page, address)
  await backAndForth(page, address)
  await refused(page, address)
  const phone = await open({ ...PHONE, ...still })
  await storyOnPhone(phone, address)
  await onPhone(phone, address)
  await asked(page, phone, address)
  await doubtsInSight(phone, address)
  await otherPage(page, phone, address)
  await staysInSight(page, phone, address)
  await page.close()
  await phone.close()
}

const viewer = (page) => page.getByRole('dialog', { name: 'Visionneuse' })
const button = (page) => viewer(page).getByRole('button', { name: 'Lecture', exact: true })
const sheet = (page) => viewer(page).getByRole('complementary', { name: 'Lecture' })
const act = (page, name) => sheet(page).getByRole('button', { name })
const current = (page) => sheet(page).locator('[aria-current]')
const where = (page) => sheet(page).locator('.where')
const lit = (page) => viewer(page).locator('.document .line.chosen')
const zoom = (page) => viewer(page).getByRole('button', { name: 'Voir tout' })
const waitAt = (page, number) => where(page).getByText(new RegExp(`\\b${number} / `)).waitFor()

async function isDrawn(page) {
  await page.waitForFunction(() => {
    const images = [...document.querySelectorAll('dialog .document img')]
    return images.length > 1 && images.every((one) => one.complete && one.naturalWidth)
  })
}

async function show(page, address, path) {
  await page.goto(address + path)
  await isDrawn(page)
  if ((await button(page).getAttribute('aria-pressed')) === 'false') await button(page).click()
  await sheet(page).locator('.middle').waitFor()
  await sheet(page).getByText('Chargement…').waitFor({ state: 'detached' })
  await asWritten(page)
}

/** What is there to choose, when there is: the text is in French first. */
async function asWritten(page) {
  const choice = act(page, 'Comme c’est écrit')
  if (await choice.count()) await choice.click()
}

const ask = (page, document = 'O0003') =>
  page.evaluate(async (id) => (await fetch(`/api/reading?document=${id}`)).json(), document)

const landmark = (page, name) => sheet(page).getByRole('group', { name: 'Repères' }).or(sheet(page).getByRole('region', { name: 'Repères' })).getByRole('button', { name })
const TOLD = 'Une sépulture et un baptême chez les Valombre, Valbrume, 1753 et 1754'
const BEFORE = 'Page de registre paroissial'

/** Opened, it says at once what it is; what the user writes over it stays, and is taken back. */
async function story(page, address) {
  await page.goto(`${address}/?vue=documents`)
  const card = page.locator('[data-document=O0003]')
  await card.locator('.title').getByText(TOLD, { exact: true }).waitFor()
  await card.locator('.original').getByText(BEFORE, { exact: true }).waitFor()
  await page.getByText('Des titres sont écrits par une IA').waitFor()
  await card.click()
  await isDrawn(page)
  const heading = sheet(page).getByRole('heading', { level: 2 })
  assert.equal(await heading.innerText(), TOLD)
  for (const text of [`Titre d’origine : ${BEFORE}`, 'Source : Registres de Valbrume', 'Hilaire Valombre, meunier d’environ 83 ans', 'à vérifier sur l’image'])
    await sheet(page).getByText(text).waitFor()
  // Each landmark goes to its line, and stays where it is under the hand.
  const { readings } = await ask(page)
  const lines = readings[0].acts.flatMap((one) => one.lines)
  for (const [name, nth, start] of [['la signature', 0, 'Brisevent'], ['les parents', 0, 'legitime'], ['la date', 1, 'Le huitiesme'], ['la date', 0, 'L’an mil']]) {
    const mark = landmark(page, new RegExp(`^${name}`)).nth(nth)
    await mark.scrollIntoViewIfNeeded()
    const before = await mark.boundingBox()
    await mark.click()
    await mark.and(page.locator('[aria-pressed=true]')).waitFor()
    await isLit(page, lines.find((one) => one.text.startsWith(start)).place, 0)
    assert.deepEqual(await mark.boundingBox(), before)
    // The same line in the text.
    assert.ok((await current(page).innerText()).startsWith(start))
  }
  // In French, or as it is written.
  assert.equal(await act(page, 'En français').getAttribute('aria-pressed'), 'true')
  await act(page, /^avril a été inhumé/).waitFor()
  await act(page, 'Comme c’est écrit').click()
  await act(page, /^avril a esté inhumé/).waitFor()

  // The user corrects it.
  const fix = act(page, 'Corriger le titre ou le résumé')
  await fix.click()
  await sheet(page).getByRole('textbox', { name: 'Titre' }).fill('Le meunier et le filleul')
  await page.keyboard.press('Escape')
  // Something was typed: it is asked first.
  await page.getByRole('button', { name: /^Continuer/ }).click()
  await act(page, 'Enregistrer').click()
  await heading.getByText('Le meunier et le filleul').waitFor()
  await fix.and(page.locator(':focus')).waitFor()
  await sheet(page).getByText('Titre écrit par vous.').waitFor()
  await sheet(page).getByText('Hilaire Valombre, meunier d’environ').waitFor()
  await viewer(page).locator('.caption').getByText('Le meunier et le filleul').waitFor({ state: 'attached' })
  await act(page, 'Annuler').click()
  await heading.getByText(TOLD).waitFor()
  // The other way to it, where all the rest is corrected; and back to what the model wrote.
  await page.keyboard.press('i')
  const about = viewer(page).getByRole('complementary', { name: 'Informations' })
  await about.getByText(`Titre d’origine : ${BEFORE}`).waitFor()
  await about.getByRole('button', { name: 'Modifier' }).click()
  await about.getByRole('button', { name: new RegExp(`^${TOLD}`) }).click()
  await about.getByRole('textbox', { name: 'Titre' }).fill('')
  await about.getByRole('textbox', { name: 'Résumé' }).fill('Deux actes.')
  await about.getByRole('button', { name: 'Enregistrer' }).click()
  await about.getByRole('button', { name: /corrigés par vous$/ }).waitFor()
  await page.goto(`${address}/?vue=documents`)
  await card.locator('.title').getByText(BEFORE, { exact: true }).waitFor()
  await page.goto(address + REGISTER)
  await isDrawn(page)
  await button(page).click()
  await sheet(page).getByText('Deux actes.', { exact: true }).waitFor()
  await sheet(page).getByText('Résumé écrit par vous.').waitFor()
  await fix.click()
  await act(page, 'Revenir à ce que l’IA a écrit').click()
  await heading.getByText(TOLD).waitFor()

  // Found by what it says, and by the title that it had.
  for (const words of ['bapteme valombre', 'page registre']) {
    await page.goto(`${address}/?vue=documents`)
    await card.waitFor()
    await page.keyboard.press('Control+k')
    await page.getByRole('combobox', { name: 'Une personne, un lieu ou un document' }).fill(words)
    const found = page.getByRole('option', { name: TOLD })
    await found.getByText(`d’origine : ${BEFORE}`).waitFor()
    await page.keyboard.press('Escape')
  }
  await severalStories(page, address)
  assert.deepEqual(page.errors, [])
}

/** One title and one summary for all the pages, and what each page says. */
async function severalStories(page, address) {
  const [one] = (await ask(page)).readings
  const lines = (name) => [{ title: 'Acte', lines: [{ ...lineOf('Le quinze mai', [10, 20, 90, 24]), landmark: name }] }]
  const [first, second] = [
    { ...one, id: 80, page: 1, title: 'Un livret', summary: 'Un couple.', acts: lines('les époux') },
    { ...one, id: 81, page: 2, title: 'Les enfants', summary: 'Deux enfants.', acts: lines('l’aîné') },
  ]
  const caption = { ...NOTHING.caption, title: 'Un livret', summary: 'Un couple.', reading: 80, page: 1 }
  const give = (more, readings) => page.route('**/api/reading?*', (route) => route.fulfill({ json: { ...NOTHING, caption: { ...caption, ...more }, readings } }))
  await give({}, [second, first])
  await show(page, address, CIVIL)
  await sheet(page).getByText('D’après la page 1, sur 2.').waitFor()
  await sheet(page).getByRole('heading', { name: 'Repères de la page 1' }).waitFor()
  assert.equal(await sheet(page).getByText('Deux enfants.').count(), 0)
  await viewer(page).getByRole('button', { name: 'Page suivante' }).click()
  await sheet(page).getByText('Page 2 Deux enfants.').waitFor()
  await sheet(page).getByText('Un couple.', { exact: true }).waitFor()
  assert.equal(await sheet(page).getByRole('heading', { level: 2 }).innerText(), 'Un livret')
  await landmark(page, /^l’aîné/).click()
  await lit(page).waitFor()
  await page.unrouteAll()
  // For a file that changed since; then one read before the titles, and one where nothing is written.
  await give({ outdated: true, own: { title: 'Le mien', summary: null } }, [first])
  await show(page, address, CIVIL)
  await sheet(page).getByText('pour une version précédente du fichier').waitFor()
  await page.unrouteAll()
  const { title, summary, ...old } = first
  await give({ title: '', summary: '', reading: null, page: null }, [{ ...old, acts: [{ title: 'Acte', lines: [lineOf('a', null)] }] }])
  await show(page, address, CIVIL)
  await sheet(page).getByText('« Faire relire » les écrit').waitFor()
  assert.equal(await sheet(page).getByRole('heading', { level: 2 }).innerText(), 'Livret de famille')
  assert.equal(await sheet(page).getByRole('region', { name: 'Repères' }).count(), 0)
  await page.unrouteAll()
  await give({ title: '', summary: '', reading: null, page: null }, [{ ...first, title: '', summary: '', found: 'vide', acts: [] }])
  await show(page, address, CIVIL)
  await sheet(page).getByText('Rien n’est écrit sur cette image.').waitFor()
  await page.unrouteAll()
}

/** Under the image: what it says, and where to look without going down. */
async function storyOnPhone(page, address) {
  const { readings } = await ask(page)
  const lines = readings[0].acts.flatMap((one) => one.lines)
  for (const [width, height] of [[390, 844], [320, 640], [844, 390]]) {
    await page.setViewportSize({ width, height })
    await page.goto(address + REGISTER)
    await isDrawn(page)
    const inside = async (what) => {
      const [box, room] = [await what.boundingBox(), await sheet(page).boundingBox()]
      return box.y >= room.y && box.y + box.height <= room.y + room.height
    }
    assert.ok(await inside(sheet(page).getByRole('heading', { level: 2 })), `the title is out of sight at ${width} x ${height}`)
    assert.ok(await inside(landmark(page, 'la date').first()), `the landmarks are out of sight at ${width} x ${height}`)
    await landmark(page, 'les parents').tap()
    await isLit(page, lines.find((one) => one.text.startsWith('legitime')).place, 0, false)
    await sheet(page).locator('p.line').getByText('légitime de Barnabé').waitFor()
    await act(page, 'Revoir le résumé').tap()
    await sheet(page).getByText('Hilaire Valombre, meunier d’environ').waitFor()
    assert.ok(await page.evaluate(() => document.activeElement.closest('dialog')))
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
    assert.ok(wide <= 0, `${wide} px too wide at ${width} x ${height}`)
    await act(page, 'Corriger le titre ou le résumé').tap()
    await sheet(page).getByRole('textbox', { name: 'Résumé' }).fill('Deux actes, relus.')
    await act(page, 'Enregistrer').tap()
    await sheet(page).getByText('Deux actes, relus.').waitFor()
    await act(page, 'Annuler').tap()
    await sheet(page).getByText('Hilaire Valombre, meunier d’environ').waitFor()
  }
  await page.setViewportSize({ width: 390, height: 844 })
  assert.deepEqual(page.errors, [])
}

/** A photo is not read. */
async function onlyActs(page, address) {
  await page.goto(`${address}/?vue=documents&document=O0001`)
  await isDrawn(page)
  const about = viewer(page).getByRole('complementary', { name: 'Informations' })
  await about.getByRole('heading', { level: 2 }).waitFor()
  await page.waitForLoadState('networkidle')
  assert.equal(await button(page).count(), 0)
  await page.keyboard.press('l')
  assert.ok(await about.isVisible())
  // Unless it was, before the tree said that it is one.
  await page.route('**/api/reading?document=O0001', async (route) => route.fulfill({ json: await ask(page) }))
  await page.reload()
  await button(page).click()
  await act(page, /^L’an 1753/).waitFor()
  await page.unrouteAll()
  // From one document to the next, the choice stays, and a photo has its information meanwhile.
  await page.goto(`${address}/?vue=documents&document=O0010`)
  await isDrawn(page)
  await page.keyboard.press('ArrowRight')
  await button(page).waitFor()
  await button(page).click()
  await sheet(page).waitFor()
  await page.keyboard.press('ArrowLeft')
  await about.waitFor()
  await page.keyboard.press('ArrowRight')
  await sheet(page).waitFor()
  assert.deepEqual(page.errors, [])
}

/** Where the image is on the screen for each turn, and a place of it, in percent. */
const TURNED = {
  0: ([l, t, r, b]) => [l, t, r, b],
  90: ([l, t, r, b]) => [100 - b, l, 100 - t, r],
  180: ([l, t, r, b]) => [100 - r, 100 - b, 100 - l, 100 - t],
  270: ([l, t, r, b]) => [t, 100 - r, b, 100 - l],
}

/** The band of the chosen line is where the line is, and the whole of it is on the screen. */
async function isLit(page, place, turn, readable = true) {
  const [image, band, stage] = await Promise.all([
    viewer(page).locator('.document').boundingBox(),
    lit(page).boundingBox(),
    viewer(page).locator('.stage').boundingBox(),
  ])
  const [left, top, right, bottom] = TURNED[turn](place)
  const wanted = [
    image.x + (left * image.width) / 100,
    image.y + (top * image.height) / 100,
    ((right - left) * image.width) / 100,
    ((bottom - top) * image.height) / 100,
  ]
  const found = [band.x, band.y, band.width, band.height]
  assert.ok(wanted.every((at, i) => Math.abs(at - found[i]) < 1), `${found} instead of ${wanted}, turned by ${turn}`)
  if (!readable) return
  assert.ok(Math.min(band.width, band.height) > 20, `${band.width} x ${band.height} is too small to be read`)
  const inside = band.x >= stage.x && band.y >= stage.y + 60 && band.x + band.width <= stage.x + stage.width && band.y + band.height <= stage.y + stage.height
  assert.ok(inside, `${found} is out of the screen, turned by ${turn}`)
}

async function everyLine(page, address) {
  await show(page, address, REGISTER)
  await sheet(page).getByText('Écrit par Codex, une IA, à vérifier sur l’image').waitFor()
  const { readings } = await ask(page)
  const lines = readings[0].acts.flatMap((one) => one.lines)
  // Over the landmarks, then over the text.
  const titles = readings[0].acts.map((one) => one.title)
  assert.deepEqual(await sheet(page).getByRole('heading', { level: 4 }).allInnerTexts(), [...titles, ...titles])
  // One language, then both for the line where the user is, and not twice the same words.
  assert.equal(await act(page, /^Sepulture/).innerText(), 'Sepulture')
  await act(page, /^Sepulture/).click()
  assert.equal(await current(page).innerText(), 'Sepulture\nSépulture')
  await act(page, /^H\. Valombre/).click()
  assert.equal(await current(page).innerText(), 'H. Valombre')
  // Turned as it was, at the end.
  for (const turn of [0, 90, 180, 270]) {
    for (const [i, line] of lines.entries()) {
      await act(page, line.text).nth(lines.slice(0, i).filter((one) => one.text === line.text).length).click()
      await waitAt(page, i + 1)
      await isLit(page, line.place, turn)
    }
    // Zoomed on it, or the whole page seen.
    for (const key of ['+', '+', '0']) {
      await page.keyboard.press(key)
      await isLit(page, lines.at(-1).place, turn, false)
    }
    const kept = page.waitForResponse((answer) => answer.request().method() === 'PUT')
    await page.keyboard.press('r')
    await kept
    await isLit(page, lines.at(-1).place, (turn + 90) % 360, false)
  }
  assert.deepEqual(page.errors, [])
}

async function doubts(page, address) {
  await show(page, address, REGISTER)
  const next = act(page, /^Doute suivant/)
  assert.match(await next.innerText(), /6$/)
  const seen = []
  for (let i = 0; i < 7; i++) {
    await next.click()
    seen.push([await where(page).innerText(), await current(page).locator('u.now').innerText(), await current(page).locator('.doubt.now').innerText()])
  }
  assert.deepEqual(
    seen.map(([, word]) => word),
    ['Zélie', 'hier', 'Brisevent', 'Aubépinel', 'Lormerai', 'ayeule', 'Zélie'],
  )
  assert.equal(seen[5][2], '« ayeule », ou peut-être « tante »')
  assert.deepEqual([seen[4][0], seen[0]], [seen[5][0], seen[6]])
  assert.match(await next.innerText(), /1 \/ 6$/)
  // Whoever does not see the image hears it, and the others are not told twice.
  const heard = sheet(page).locator('.unseen[role=status]')
  await heard.getByText('« Zélie », ou peut-être « Julie ». Ligne 6 sur 21.').waitFor({ state: 'attached' })
  await act(page, /^Presens/).click()
  assert.equal(await heard.innerText(), '')
  assert.deepEqual(page.errors, [])
}

async function byKeyboard(page, address) {
  await page.goto(address + REGISTER)
  await isDrawn(page)
  // It is open already: the document was read.
  await where(page).getByText('– / 21').waitFor()
  await page.keyboard.press('l')
  await sheet(page).waitFor({ state: 'detached' })
  await page.keyboard.press('l')
  await where(page).getByText('– / 21').waitFor()
  await page.keyboard.press('s')
  await page.keyboard.press('s')
  await waitAt(page, 2)
  await page.keyboard.press('p')
  await page.keyboard.press('p')
  await waitAt(page, 1)
  await page.keyboard.press('d')
  await waitAt(page, 6)
  await page.keyboard.press('d')
  await waitAt(page, 7)
  // The line is seen in the list too.
  for (let i = 0; i < 12; i++) await page.keyboard.press('s')
  const [box, list] = [await current(page).boundingBox(), await sheet(page).locator('.middle').boundingBox()]
  assert.ok(box.y >= list.y - 1 && box.y + box.height <= list.y + list.height + 1, 'the line is out of the list')
  // One stop in the list, then the arrows.
  assert.equal(await sheet(page).locator('button.line[tabindex="0"]').count(), 1)
  await current(page).focus()
  await page.keyboard.press('ArrowUp')
  await waitAt(page, 18)
  await current(page).and(page.locator(':focus')).waitFor()
  // The keys are never lost with the sheet.
  await page.keyboard.press('l')
  await sheet(page).waitFor({ state: 'detached' })
  await page.keyboard.press('i')
  await viewer(page).getByRole('complementary', { name: 'Informations' }).waitFor()
  await page.keyboard.press('Escape')
  await viewer(page).waitFor({ state: 'detached' })
  assert.deepEqual(page.errors, [])
}

/** A click chooses, and what moves the image does not. */
async function onTheImage(page, address) {
  await show(page, address, REGISTER)
  const image = await viewer(page).locator('.document').boundingBox()
  const at = (x, y) => [image.x + image.width * x, image.y + image.height * y]
  // "Hilaire Valombre", then beside it, then far from any line.
  await page.mouse.click(...at(0.6, 0.225))
  await waitAt(page, 5)
  assert.match(await current(page).innerText(), /^Hilaire/)
  assert.deepEqual(await viewer(page).locator('.document').boundingBox(), image)
  await page.mouse.click(...at(0.5, 0.95))
  await waitAt(page, 5)
  await page.mouse.move(...at(0.6, 0.3))
  await page.mouse.down()
  await page.mouse.move(...at(0.65, 0.34), { steps: 4 })
  await page.mouse.up()
  await waitAt(page, 5)
  await page.mouse.dblclick(...at(0.6, 0.3))
  await zoom(page).getByText('300 %').waitFor()
  await waitAt(page, 7)
  await page.mouse.dblclick(...at(0.6, 0.3))
  await zoom(page).getByText('100 %').waitFor()
  assert.deepEqual(page.errors, [])
}

/** Two documents: what is read is of the one that was touched last. */
async function besideAnother(page, address) {
  await page.goto(`${address}${REGISTER}&avec=O0009`)
  await page.waitForFunction(() => [...document.querySelectorAll('dialog .document')].filter((one) => one.clientWidth).length === 2)
  await button(page).click()
  await act(page, 'Comme c’est écrit').click()
  await act(page, /^L’an mil/).click()
  assert.equal(await lit(page).count(), 1)
  await viewer(page).locator('.stage').nth(1).click({ position: { x: 100, y: 400 } })
  await act(page, 'Faire lire ce que je vois').waitFor()
  assert.equal(await lit(page).count(), 0)
  await viewer(page).locator('.stage').first().click({ position: { x: 100, y: 850 } })
  await act(page, /^L’an mil/).waitFor()
  // On a tablet the two stay side by side, and it goes under them.
  await page.setViewportSize({ width: 1000, height: 760 })
  await sheet(page).getByRole('button', { name: 'Tout le texte' }).waitFor()
  const [one, under] = [await viewer(page).locator('.stage').nth(1).boundingBox(), await sheet(page).boundingBox()]
  assert.ok(one.width > 480 && one.y + one.height <= under.y + 1)
  await page.setViewportSize({ width: 1600, height: 1000 })
  assert.deepEqual(page.errors, [])
}

async function fileThatChanged(page, address) {
  const { readings } = await ask(page)
  const [one] = readings
  // Another one of the same document, whose text looks like a page.
  const trap = '<img src=x onerror=alert(1)> <b>gras</b>'
  const other = { ...one, id: 90, part: [0, 0, 50, 50], read: '2026-01-02T10:00:00+00:00' }
  other.acts = [{ title: '<i>Acte</i>', lines: [{ text: trap, translation: '', place: null, doubts: [{ read: '<b>gras</b>', other: '<u>x</u>' }] }] }]
  await page.route('**/api/reading?*', (route) => route.fulfill({ json: { ...NOTHING, readings: [{ ...one, same_file: false }, other] } }))
  await show(page, address, REGISTER)
  await sheet(page).getByText('Le fichier a changé depuis cette lecture').waitFor()
  await act(page, /^Hilaire/).click()
  assert.equal(await viewer(page).locator('.document .line').count(), 0)
  await zoom(page).getByText('100 %').waitFor()
  const choice = sheet(page).getByRole('combobox', { name: 'Choisir une lecture' })
  await choice.selectOption({ label: '<i>Acte</i> · une partie · lue le 2 janvier' })
  await sheet(page).getByText(trap).waitFor()
  // The only images there are those of the documents to compare.
  assert.equal(await sheet(page).locator('img:not(.way img), b, i').count(), 0)
  assert.equal(await sheet(page).getByText('Le fichier a changé').count(), 0)
  // Its letters choose in it, and are not for the viewer.
  await choice.focus()
  await page.keyboard.press('i')
  await sheet(page).waitFor()
  await page.unrouteAll()
  assert.deepEqual(page.errors, [])
}

const CIVIL = '/?vue=documents&document=O0004'
const answered = (page, one, ...acts) =>
  page.route('**/api/reading?*', (route) =>
    route.fulfill({ json: { ...NOTHING, readings: [{ ...one, acts: acts.map((lines, i) => ({ title: `Acte ${i + 1}`, lines })) }] } }),
  )
const lineOf = (text, place, ...doubts) => ({ text, translation: `En français, ${text}`, place, doubts: doubts.map(([read, other]) => ({ read, other })) })

/** What was read on the second page is never shown on the first one, and a line brings its page. */
async function severalPages(page, address) {
  const [one] = (await ask(page)).readings
  const place = [10, 20, 90, 24]
  await answered(page, { ...one, page: 2 }, [lineOf('la seconde page', place)])
  await show(page, address, CIVIL)
  const pages = viewer(page).getByRole('group', { name: 'Pages' }).getByRole('status')
  assert.match(await pages.innerText(), /1 \/ 2/)
  assert.equal(await viewer(page).locator('.document .line').count(), 0)
  await act(page, /^la seconde page/).click()
  await pages.getByText('2 / 2').waitFor()
  await lit(page).waitFor()
  await isDrawn(page)
  await isLit(page, place, 0)
  // What leaves is of the page that is shown.
  const sent = page.waitForRequest((request) => request.method() === 'POST')
  await page.route('**/api/reading', (route) => route.fulfill({ status: 201, json: { id: 1 } }))
  await act(page, 'Faire lire ce que je vois').click()
  assert.equal((await sent).postDataJSON().page, 2)
  await page.unrouteAll()
  assert.deepEqual(page.errors, [])
}

/** As many lines as an answer can have, in Italian, very long, without a place or with a doubt that is not in them. */
async function anyAnswer(page, address) {
  const [one] = (await ask(page)).readings
  const many = Array.from({ length: 497 }, (_, i) => lineOf(`riga ${i + 1}`, [0, i / 5, 100, i / 5 + 0.2]))
  const long = `${'x'.repeat(990)} più`
  await answered(
    page,
    { ...one, language: 'italiano' },
    [lineOf('È comparso Giuseppe', null, ['assente', 'presente'])],
    [lineOf(long, [10, 50, 90, 52], ['più', 'poi']), lineOf('perché così', [10, 53, 90, 55], ['così', ''])],
    many,
  )
  await show(page, address, REGISTER)
  await where(page).getByText('– / 500').waitFor()
  await page.keyboard.press('d')
  await waitAt(page, 1)
  assert.equal(await current(page).locator('u').count(), 0)
  await current(page).getByText('« assente », ou peut-être « presente »').waitFor()
  assert.equal(await lit(page).count(), 0)
  await page.keyboard.press('d')
  await waitAt(page, 2)
  assert.equal(await current(page).locator('u').innerText(), 'più')
  await isLit(page, [10, 50, 90, 52], 0, false)
  const list = sheet(page).locator('.middle')
  assert.ok(await list.evaluate((element) => element.scrollWidth <= element.clientWidth), 'a long line is wider than the list')
  await page.keyboard.press('d')
  await current(page).getByText('« così » : lecture incertaine').waitFor()
  await act(page, 'riga 497').click()
  await waitAt(page, 500)
  await isLit(page, [0, 99.2, 100, 99.4], 0, false)
  await page.unrouteAll()
  assert.deepEqual(page.errors, [])
}

/** Turned, then closer, on a corner: what leaves is what is seen, said of the upright image. */
async function turnedPart(page, address) {
  await show(page, address, CONTRACT)
  const turn = async () => {
    const kept = page.waitForResponse((answer) => answer.request().method() === 'PUT')
    await page.keyboard.press('r')
    await kept
  }
  let sent
  await page.route('**/api/reading', (route) => {
    sent = route.request().postDataJSON()
    return route.fulfill({ status: 201, json: { id: 1 } })
  })
  for (const degrees of [90, 180, 270]) {
    await turn()
    await viewer(page).locator('.stage').focus()
    for (let i = 0; i < 4; i++) await page.keyboard.press('+')
    for (let i = 0; i < 25; i++) await page.keyboard.press('Shift+ArrowLeft')
    for (let i = 0; i < 25; i++) await page.keyboard.press('ArrowUp')
    const [image, stage] = [await viewer(page).locator('.document').boundingBox(), await viewer(page).locator('.stage').boundingBox()]
    const seen = [
      Math.max(0, stage.x - image.x) / image.width,
      Math.max(0, stage.y - image.y) / image.height,
      Math.min(image.width, stage.x + stage.width - image.x) / image.width,
      Math.min(image.height, stage.y + stage.height - image.y) / image.height,
    ].map((at) => 100 * at)
    assert.ok(seen[2] < 90 && seen[3] < 90, `${seen}`)
    sent = null
    await act(page, 'Faire lire ce que je vois').click()
    await sheet(page).getByRole('status').getByText('Demande envoyée.').waitFor({ state: 'attached' })
    const upright = TURNED[360 - degrees](seen)
    assert.ok(sent.part.every((at, i) => Math.abs(at - upright[i]) < 0.5), `${sent.part} instead of ${upright}, turned by ${degrees}`)
  }
  await page.unrouteAll()
  await turn()
  assert.deepEqual(page.errors, [])
}

/** The way back of the browser closes the viewer, whatever is open in it. */
async function backAndForth(page, address) {
  await page.goto(`${address}/?vue=documents`)
  await page.locator('main').getByText('Une sépulture et un baptême').first().click()
  await isDrawn(page)
  await act(page, /^Hilaire/).click()
  await page.goBack()
  await viewer(page).waitFor({ state: 'detached' })
  assert.ok(page.url().endsWith('/?vue=documents'), page.url())
  await page.goForward()
  await isDrawn(page)
  assert.deepEqual(page.errors, [])
}

/** Beside a page that is not the one that was read, it is said which one was, and it is one touch away. */
async function otherPage(page, phone, address) {
  const [one] = (await ask(page)).readings
  const place = [10, 20, 90, 24]
  const lines = [lineOf('la seconde page', place), lineOf('sans place', null)]
  for (const where of [page, phone]) {
    await answered(where, { ...one, page: 2, part: [0, 0, 100, 100] }, lines)
    await show(where, address, CIVIL)
    await sheet(where).getByText('Lu sur la page 2').waitFor()
    assert.equal(await sheet(where).getByText('Touchez une ligne').count(), 0)
    await act(where, 'La montrer').click()
    await sheet(where).getByText('Lu sur la page').waitFor({ state: 'detached' })
    await viewer(where).locator('.document .line').waitFor()
    assert.ok(await where.evaluate(() => document.activeElement.closest('dialog')))
    // A line that is nowhere on it says so, on both.
    await act(where, 'Ligne suivante').click()
    await act(where, 'Ligne suivante').click()
    await sheet(where).getByText('Sa place sur l’image n’est pas connue').waitFor()
    await where.unrouteAll()
  }
  // The file has less pages than when it was asked for.
  const aside = { ...one, id: 91, page: 7, state: 'de_cote', why: 'Le fichier a changé.', acts: [] }
  for (const readings of [[aside], [aside, { ...one, page: 7, same_file: false }]]) {
    await phone.route('**/api/reading?*', (route) => route.fulfill({ json: { ...NOTHING, readings } }))
    await show(phone, address, CIVIL)
    // Said before the text is unfolded.
    if (readings.length > 1) await act(phone, '1 demande mise de côté : voir pourquoi').tap()
    await act(phone, 'Redemander').tap()
    await sheet(phone).getByRole('alert').getByText('n’a plus de page 7').waitFor()
    assert.ok(await phone.evaluate(() => document.activeElement.closest('dialog')))
    await phone.unrouteAll()
  }
  assert.deepEqual([...page.errors, ...phone.errors], [])
}

/** On a telephone, "Doute suivant" shows the other reading, without looking for it. */
async function doubtsInSight(page, address) {
  for (const [width, height] of [[390, 844], [390, 664], [360, 640], [844, 390]]) {
    await page.setViewportSize({ width, height })
    await show(page, address, REGISTER)
    for (let i = 1; i <= 6; i++) {
      await act(page, /^Doute suivant/).tap()
      await act(page, /^Doute suivant/).getByText(`${i} / 6`).waitFor()
      const [said, room] = [await sheet(page).locator('.doubt.now').boundingBox(), await sheet(page).locator('.middle').boundingBox()]
      const hidden = Math.round(said.y + said.height - room.y - room.height)
      assert.ok(hidden <= 1 && said.y >= room.y - 1, `the doubt ${i} is hidden by ${hidden} px at ${width} x ${height}`)
    }
  }
}

/** What is said or shown after a touch is where the user looks, with a long text too. All that is wrong is said at once. */
async function staysInSight(page, phone, address) {
  const wrong = []
  const hidden = async (where, what) => {
    await what.waitFor()
    await where.waitForTimeout(200)
    const [said, room] = [await what.boundingBox(), await sheet(where).locator('.middle').boundingBox()]
    return Math.round(Math.max(said.y + said.height - room.y - room.height, room.y - said.y))
  }
  await phone.setViewportSize({ width: 390, height: 664 })
  // "Faire relire" is under all of the lines.
  const [one] = (await ask(page)).readings
  const lines = Array.from({ length: 25 }, (_, i) => lineOf(`ligne ${i + 1}`, null))
  for (const [where, name] of [[page, 'a computer'], [phone, 'a telephone']]) {
    await answered(where, { ...one, page: 7, same_file: false }, lines)
    await show(where, address, CIVIL)
    if (where === phone) await act(phone, 'Tout le texte').tap()
    await act(where, 'Faire relire').click()
    const by = await hidden(where, sheet(where).getByRole('alert').getByText('n’a plus de page 7'))
    if (by > 1) wrong.push(`on ${name}, that the page is gone is said ${by} px out of sight`)
    await where.unrouteAll()
  }
  // The page is shown, and not behind the text.
  await answered(phone, { ...one, page: 2 }, lines)
  await show(phone, address, CIVIL)
  await act(phone, 'Tout le texte').tap()
  await act(phone, 'La montrer').tap()
  await phone.waitForTimeout(200)
  if (await act(phone, 'Replier').isVisible()) wrong.push('"La montrer" leaves the text over the page')
  await phone.unrouteAll()
  // The last doubt of a long line, once the text is folded again or the telephone upright again.
  const long = 'par devant nous notaire royal soubsigné furent presens en leurs personnes Donatien Tisserel, tisserand de cette parroisse'
  await answered(phone, one, [lineOf(long, [10, 10, 90, 13], ['royal', 'loyal'], ['Tisserel', 'Tisseret'], ['tisserand', 'tisseur'])])
  await show(phone, address, REGISTER)
  const last = async () => {
    for (let i = 0; i < 3; i++) await act(phone, /^Doute suivant/).tap()
    await act(phone, /^Doute suivant/).getByText('3 / 3').waitFor()
    return hidden(phone, sheet(phone).locator('.doubt.now'))
  }
  assert.ok((await last()) <= 1)
  await act(phone, 'Tout le texte').tap()
  await act(phone, 'Replier').tap()
  if ((await hidden(phone, sheet(phone).locator('.doubt.now'))) > 1) wrong.push('the doubt is hidden once the text is folded again')
  await phone.setViewportSize({ width: 844, height: 390 })
  assert.ok((await last()) <= 1)
  await phone.setViewportSize({ width: 390, height: 664 })
  if ((await hidden(phone, sheet(phone).locator('.doubt.now'))) > 1) wrong.push('the doubt is hidden once the telephone is upright again')
  await phone.unrouteAll()
  assert.deepEqual(wrong, [])
}

/** What the server refuses is said as it says it. */
async function refused(page, address) {
  const mark = (kept) =>
    page.evaluate(async (kept) => {
      const [{ id }] = (await (await fetch('/api/edit/document?id=O0003')).json()).people
      const body = JSON.stringify({ private: kept, lifted: [id] })
      const headers = { 'Content-Type': 'application/json' }
      return (await fetch(`/api/edit/private?id=${id}`, { method: 'PUT', body, headers })).status
    }, kept)
  await show(page, address, REGISTER)
  assert.equal(await mark(true), 200)
  await act(page, 'Faire relire').click()
  await sheet(page).getByRole('alert').getByText('confidentielle').waitFor()
  assert.ok(await page.evaluate(() => document.activeElement.closest('dialog')))
  // Opened again, what was read stays, and it is not offered to have it read once more.
  await show(page, address, REGISTER)
  await sheet(page).getByText('confidentielle').waitFor()
  await act(page, 'Supprimer cette lecture').waitFor()
  for (const name of ['Faire relire', 'Faire lire ce que je vois']) assert.equal(await act(page, name).count(), 0)
  // A page that is not read says why it never will be.
  await page.route('**/api/reading?*', async (route) => {
    const response = await route.fetch()
    await route.fulfill({ json: { ...(await response.json()), readings: [] } })
  })
  await show(page, address, REGISTER)
  await sheet(page).getByText('confidentielle').waitFor()
  assert.equal(await act(page, 'Faire lire ce que je vois').count(), 0)
  await page.unrouteAll()
  assert.equal(await mark(false), 200)
  await show(page, address, REGISTER)
  // The browser itself notes these answers.
  page.errors.length = 0
  // Nothing goes without being asked: what was read stays until it is confirmed that it goes.
  await act(page, 'Supprimer cette lecture').click()
  await act(page, 'Garder').click()
  assert.equal((await ask(page)).readings.length, 1)
}

async function onPhone(page, address) {
  /** Nothing too small for a finger, out of the screen or under another. */
  const fits = async (where) => {
    const { width, height } = page.viewportSize()
    const boxes = []
    for (const one of await viewer(page).locator('button:visible:not(.line), label:visible').all()) {
      const box = await one.boundingBox()
      // Further down in the text, or further on among the landmarks.
      const cut = await one.evaluate((element) => {
        const [of, by] = [element.getBoundingClientRect(), element.closest('.middle, .row')?.getBoundingClientRect()]
        return by && (of.top < by.top || of.bottom > by.bottom + 1 || of.left < by.left || of.right > by.right + 1)
      })
      if (cut) continue
      const name = `${(await one.getAttribute('aria-label')) ?? (await one.innerText())}, ${where} at ${width} x ${height}`
      assert.ok(box.width >= 40 && box.height >= 40, `${name} is small, ${box.width} x ${box.height}`)
      assert.ok(box.x >= 0 && box.x + box.width <= width + 0.5, `${name} is cut`)
      for (const [other, b] of boxes) {
        const apart = box.x + box.width <= b.x + 1 || b.x + b.width <= box.x + 1 || box.y + box.height <= b.y + 1 || b.y + b.height <= box.y + 1
        assert.ok(apart, `${name} is over ${other}`)
      }
      boxes.push([name, box])
    }
  }
  const { readings } = await ask(page)
  const lines = readings[0].acts.flatMap((one) => one.lines)
  for (const [width, height] of [[390, 844], [390, 664], [320, 640], [844, 390], [640, 360], [768, 1024]]) {
    await page.setViewportSize({ width, height })
    await show(page, address, REGISTER)
    await sheet(page).getByText('Touchez une ligne sur l’image').waitFor()
    // Under the summary, without opening all of the text.
    await sheet(page).getByRole('heading', { name: 'À comparer' }).waitFor()
    await act(page, 'Découper un détail').waitFor()
    await fits('before a line')
    // A finger, on the image: it does not move, and the text is under it.
    const image = await viewer(page).locator('.document').boundingBox()
    await page.touchscreen.tap(image.x + image.width * 0.6, image.y + image.height * 0.225)
    await waitAt(page, 5)
    assert.deepEqual(await viewer(page).locator('.document').boundingBox(), image)
    await act(page, /^Doute suivant/).tap()
    await waitAt(page, 6)
    for (const text of ['quatre vingt trois ans', '83 ans', '« Zélie », ou peut-être « Julie »']) {
      const said = sheet(page).locator('p.line').getByText(text)
      await said.scrollIntoViewIfNeeded()
      assert.ok(await said.isVisible(), text)
    }
    assert.ok(Math.min((await lit(page).boundingBox()).height) > 14)
    const [stage, band] = [await viewer(page).locator('.stage').boundingBox(), await lit(page).boundingBox()]
    assert.ok(band.x >= 0 && band.x + band.width <= stage.x + stage.width + 1, 'the line is cut')
    assert.ok(band.y >= 58 && band.y + band.height <= stage.y + stage.height, 'the line is out of sight')
    await act(page, 'Ligne suivante').tap()
    await waitAt(page, 7)
    await fits('with a line')
    // All of it, one touch away, where the user was.
    await act(page, 'Tout le texte').tap()
    await current(page).getByText('decedé le jour').waitFor()
    await fits('with all the lines')
    const [box, list] = [await current(page).boundingBox(), await sheet(page).locator('.middle').boundingBox()]
    assert.ok(box.y + box.height > list.y && box.y < list.y + list.height, 'the line is not seen in the list')
    await act(page, /^su signer/).tap()
    await waitAt(page, 10)
    if (await act(page, 'Replier').isVisible()) await act(page, 'Replier').tap()
    await isLit(page, lines[9].place, 0, false)
    // Back, on a telephone: one thing at a time.
    await act(page, 'Tout le texte').tap()
    await page.keyboard.press('Escape')
    await act(page, 'Tout le texte').waitFor()
    await page.keyboard.press('Escape')
    await sheet(page).waitFor({ state: 'detached' })
    await viewer(page).waitFor()
    // A document of two pages: its controls stay apart.
    await page.goto(`${address}/?vue=documents&document=O0004`)
    await isDrawn(page)
    await button(page).tap()
    await sheet(page).getByText('Cette page sera lue toute seule').waitFor()
    await fits('before it is read')
  }
  await page.setViewportSize({ width: 390, height: 844 })
  await show(page, address, REGISTER)
  const touch = await page.context().newCDPSession(page)
  const send = (type, ...points) =>
    touch.send('Input.dispatchTouchEvent', { type, touchPoints: points.map(([x, y], id) => ({ x, y, id })) })
  await act(page, 'Ligne suivante').tap()
  await zoom(page).tap()
  // Two fingers that part from two lines choose none of them.
  await send('touchStart', [170, 250], [220, 250])
  for (let i = 1; i <= 5; i++) await send('touchMove', [170 - 10 * i, 250], [220 + 10 * i, 250])
  await send('touchEnd')
  assert.match(await zoom(page).innerText(), /^(29|30|31)\d %$/)
  await waitAt(page, 1)
  await zoom(page).tap()
  await send('touchStart', [300, 250])
  for (let i = 1; i <= 5; i++) await send('touchMove', [300 - 30 * i, 251])
  await send('touchEnd')
  await page.waitForURL((url) => !url.search.includes('O0003'))
  assert.deepEqual(page.errors, [])
}

/** From the telephone to the computer, with the false Codex: it fails, rests, then reads. */
async function asked(page, phone, address) {
  const { run, work, close } = await falseModels()
  const wakes = `import os, sqlite3; b = sqlite3.connect(os.environ['GENEACINE_DATA'] + '/application.sqlite'); b.execute('DELETE FROM resting'); b.commit()`
  /** Somebody comes back to the page. */
  const again = (one) => one.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  const line = (haut, more) => ({ texte: 'L’an mil', traduction: 'L’an mille', repere: '', haut, bas: haut + 100, gauche: 0, droite: 500, doutes: [], ...more })
  const answer = (...lignes) => ({ answer: { langue: 'français', etat: 'lue', manque: '', deux_pages: false, actes: [{ titre: 'Contrat', lignes }], titre: 'Un contrat de mariage', resume: 'Deux familles s’accordent.', faits: [], ecartes: [] } })
  try {
    await show(phone, address, CONTRACT)
    let requests = 0
    phone.on('request', (request) => request.url().includes('/api/reading?') && requests++)
    await again(phone)
    await phone.waitForTimeout(300)
    assert.equal(requests, 0, 'it asks although nothing waits')
    // Closer, on a corner: only what is on the screen leaves.
    for (let i = 0; i < 3; i++) await viewer(phone).getByRole('button', { name: 'Agrandir' }).tap()
    await viewer(phone).locator('.stage').focus()
    for (let i = 0; i < 20; i++) await phone.keyboard.press('Shift+ArrowLeft')
    for (let i = 0; i < 20; i++) await phone.keyboard.press('ArrowUp')
    const [image, stage] = [await viewer(phone).locator('.document').boundingBox(), await viewer(phone).locator('.stage').boundingBox()]
    const seen = [
      Math.max(0, stage.x - image.x) / image.width,
      Math.max(0, stage.y - image.y) / image.height,
      Math.min(image.width, stage.x + stage.width - image.x) / image.width,
      Math.min(image.height, stage.y + stage.height - image.y) / image.height,
    ].map((one) => 100 * one)
    assert.ok(seen[2] < 90 && seen[3] < 60, `${seen}`)
    const sent = phone.waitForRequest((request) => request.method() === 'POST')
    await act(phone, 'Faire lire ce que je vois').tap()
    const { document, page: on, part } = (await sent).postDataJSON()
    assert.deepEqual([document, on], ['O0009', 1])
    assert.ok(part.every((at, i) => Math.abs(at - seen[i]) < 0.5), `${part} instead of ${seen}`)
    await sheet(phone).getByText('Elle attend son tour').waitFor()
    // On the computer too, and it is one and the same.
    await show(page, address, CONTRACT)
    await sheet(page).getByText('Elle attend son tour').waitFor()

    assert.match(await work({ read: { complains: 'stream disconnected', code: 1 } }), /reprendra plus tard/)
    await again(page)
    await sheet(page).getByText('Codex s’est arrêté sur une erreur. Elle sera réessayée d’ici quelques minutes, essai 2 sur 3.').waitFor()
    await work({ read: { complains: "You've hit your usage limit.", code: 1 } })
    // The other one takes it over, and has none left either.
    await again(page)
    await sheet(page).getByText('essai 2 sur 3').waitFor()
    await work({})
    await again(page)
    await sheet(page).getByText('Codex et Claude sont au repos, quota épuisé. Rien ne part jusqu’').waitFor()
    await run('python', '-c', wakes)
    assert.match(await work({ read: answer(line(0), line(200, { texte: 'mil <b>six</b>', doutes: [{ lu: 'six', autre: 'dix' }] })) }), /terminée/)
    await again(phone)
    await sheet(phone).getByText('Touchez une ligne').waitFor()
    await act(phone, 'Ligne suivante').tap()
    // Where it is in the whole page, and not in the part that was sent.
    const [left, top, right, bottom] = part
    await isLit(phone, [left, top, left + (right - left) / 2, top + (bottom - top) / 10], 0, false)
    await act(phone, /^Doute suivant/).tap()
    await sheet(phone).getByText('mil <b>six</b>', { exact: true }).waitFor()

    // Another part of it, then the first one again: set aside after three failures.
    await show(page, address, CONTRACT)
    await act(page, 'Faire lire ce que je vois').click()
    await sheet(page).getByText('Elle attend son tour').waitFor()
    await act(page, /^L’an mil/).waitFor()
    for (let i = 0; i < 3; i++) await work({ read: { answer: {} } })
    await again(page)
    await sheet(page).getByText('Mise de côté. 3 échecs de suite').waitFor()
    await act(page, 'Redemander').click()
    await sheet(page).getByText('Elle attend son tour').waitFor()
    assert.equal((await ask(page, 'O0009')).readings.length, 2)
    await work({ read: answer(line(0, { texte: 'Tout le contrat' })) })
    await again(page)
    const choice = sheet(page).getByRole('combobox', { name: 'Choisir une lecture' })
    await choice.waitFor()
    assert.equal(await choice.getByRole('option').count(), 2)
    await act(page, /^Tout le contrat/).waitFor()
    // It comes with what it says, everywhere at once.
    await sheet(page).getByRole('heading', { level: 2, name: 'Un contrat de mariage' }).waitFor()
    await sheet(page).getByText('Deux familles s’accordent.').waitFor()
    await viewer(page).locator('.caption').getByText('Un contrat de mariage').waitFor({ state: 'attached' })

    // One that waits is taken back, one that was read is removed once it is confirmed.
    await act(page, 'Faire relire').click()
    await act(page, 'Retirer').click()
    await sheet(page).getByText('En attente').waitFor({ state: 'detached' })
    await act(page, /^Tout le contrat/).waitFor()
    for (const left of [1, 0]) {
      await act(page, 'Supprimer cette lecture').click()
      await act(page, 'Supprimer').click()
      if (left) await act(page, /^L’an mil/).waitFor()
      else await sheet(page).getByText('Vous avez supprimé la lecture de cette page').waitFor()
      assert.equal((await ask(page, 'O0009')).readings.length, left)
      assert.ok(await page.evaluate(() => document.activeElement.closest('dialog')), 'the keys are lost')
    }
    await follows(page, address)
    assert.deepEqual([page.errors, phone.errors], [[], []])
  } finally {
    await close()
  }
}

/** It is asked again from time to time while one waits, and never once nothing does. */
async function follows(page, address) {
  let requests = 0
  const [one] = (await ask(page)).readings
  let state = 'en_cours'
  await page.clock.install()
  await page.route('**/api/reading?*', (route) => {
    requests++
    return route.fulfill({ json: { ...NOTHING, readings: [{ ...one, state }] } })
  })
  await page.goto(address + REGISTER)
  await isDrawn(page)
  await sheet(page).getByText('Codex est en train de la lire').waitFor()
  assert.equal(requests, 1)
  // Its answer, and not only the request: `state` is read in between.
  const second = page.waitForResponse('**/api/reading?*')
  await page.clock.runFor(16_000)
  await second
  await page.waitForTimeout(300)
  state = 'lue'
  await page.clock.runFor(16_000)
  await act(page, /^Hilaire/).waitFor()
  assert.equal(requests, 3)
  await sheet(page).getByRole('status').getByText('La lecture est arrivée.').waitFor({ state: 'attached' })
  await page.clock.runFor(120_000)
  assert.equal(requests, 3, 'it asks although nothing waits')
  await page.unrouteAll()
}

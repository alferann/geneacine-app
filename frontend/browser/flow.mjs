/**
 * The same ancestors as a river, on the invented family: the centre at the bottom, a parent
 * half as wide as their child, and in grey what nobody knows.
 */
import assert from 'node:assert/strict'

const COLOURS = ['Par grand-parent', 'Par lieu de naissance', 'Par origine', 'Par solidité']
const plain = (said) => said.replace(/\s+/g, ' ').trim()
const flow = (page) => page.getByRole('application', { name: 'Flux des ancêtres' })
const panel = (page) => page.getByRole('dialog')
const name = (page) => panel(page).getByRole('heading', { level: 2 })
const said = async (page) => plain(await page.locator('p[aria-live]').textContent())
const colours = (page) => page.getByRole('button', { name: /^Couleurs/ })
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const still = { reducedMotion: 'reduce' }

async function choose(page, colour) {
  await colours(page).click()
  await page.getByText(colour, { exact: true }).click()
  await page.getByRole('button', { name: `Couleurs : ${colour.toLowerCase()}` }).waitFor()
  await page.locator('.legend').getByRole('list').waitFor()
}

/** Where each ribbon is and how wide, from its outline. */
const ribbons = (page, kind) =>
  page.locator(`path.${kind}`).evaluateAll((all) =>
    all.map((one) => {
      const line = one.getAttribute('d')
      const [, top, right] = line.match(/V([\d.]+)H([\d.]+)/)
      const left = Number(line.slice(0, line.indexOf('V')).match(/([\d.]+)(?: [\d.]+)$/)[1])
      return { line, left, width: right - left, top: Number(top) }
    }),
  )

export async function checkFlow(open, address, { COMPUTER, PHONE }) {
  const page = await open({ ...COMPUTER, ...still }, null, '/?vue=flux')
  await drawn(page)
  await sameWay(page, address)
  await byKeys(page, address)
  await doubtful(page, address)
  await twice(page, address)
  await alone(page, address)
  await adopted(page, address)
  await refused(page, address)
  await corrected(page, address)
  assert.deepEqual(page.errors, [])
  await page.close()

  for (const [width, height] of [[1366, 768], [844, 390], [390, 844], [320, 640]]) {
    const small = await open({ ...(width < 800 ? PHONE : COMPUTER), ...still, viewport: { width, height } }, null, '/?vue=flux&centre=I0002')
    await fits(small, width)
    await unmoved(small)
    if (width < 800) await touched(small)
    assert.deepEqual(small.errors, [])
    await small.close()
  }

  const full = await open({ ...COMPUTER, ...still }, everybody(10), '/?vue=flux')
  await full.locator('path.known').first().waitFor()
  assert.equal(await full.locator('path.known').count(), 511)
  assert.equal(await full.locator('path.unknown').count(), 0)
  assert.deepEqual(full.errors, [])
  await full.close()

  const empty = await open({ ...COMPUTER, ...still }, { you: null, people: [], choices: [] }, '/?vue=flux')
  await empty.getByRole('heading', { name: 'L’arbre est vide' }).waitFor()
  assert.deepEqual(empty.errors, [])
  await empty.close()

  const low = await open({ ...COMPUTER, ...still, viewport: { width: 844, height: 390 } }, null, '/?vue=flux')
  await alone(low, address)
  await linkAbove(low, address)
  await low.setViewportSize({ width: 390, height: 844 })
  await keptFocus(low, address)
  await low.close()
}

/** The halves, the grey up to the top, the years, and nothing that moves with the colours. */
async function drawn(page) {
  await page.locator('path.known').first().waitFor()
  await choose(page, COLOURS[0])
  const known = await ribbons(page, 'known')
  const [{ width }] = known
  assert.ok(known.slice(1, 3).every((one) => Math.abs(one.width - width / 2) < 0.1), 'a parent is not a half')
  assert.ok(known.slice(3, 7).every((one) => Math.abs(one.width - width / 4) < 0.1), 'a grandparent is not a quarter')
  const unknown = await ribbons(page, 'unknown')
  assert.ok(unknown.length > 20 && unknown.every(({ top }) => top === 0), 'the grey stops before the top')

  const floors = (await flow(page).getByRole('listitem').allInnerTexts()).map(plain)
  assert.equal(floors.length, 9)
  assert.deepEqual(floors.slice(0, 3), ['Vous en 1992', 'Parents de 1961 à 1964', 'Grands-parents de 1930 à 1938'])

  const looks = new Set()
  for (const colour of COLOURS) {
    await choose(page, colour)
    assert.deepEqual((await ribbons(page, 'known')).map(({ line }) => line), known.map(({ line }) => line), `${colour} moves the ribbons`)
    looks.add(await page.locator('path.known').evaluateAll((all) => all.map((one) => getComputedStyle(one).fill).join()))
    await page.locator('.legend').getByText('parent inconnu').waitFor()
  }
  assert.equal(looks.size, COLOURS.length)
}

/** From one view to the other: the same centre, the same panel, the same colours. */
async function sameWay(page, address) {
  await page.goto(`${address}/?centre=I0002&personne=I0007`)
  const other = await name(page).textContent()
  await page.goto(`${address}/?personne=I0007`)
  await choose(page, 'Par lieu de naissance')
  await page.getByRole('button', { name: 'Flux', exact: true }).click()
  await flow(page).waitFor()
  assert.match(page.url(), /\?vue=flux&personne=I0007$/)
  assert.equal(await name(page).textContent(), other)
  await page.getByRole('list', { name: 'Couleurs des lieux de naissance' }).waitFor()
  await panel(page).getByText(/^1\/8 de l’ascendance \(12,5\s%\) par ce chemin$/).waitFor()
  await panel(page).getByRole('button', { name: 'Centrer ici' }).click()
  await page.getByRole('button', { name: 'Revenir à Camille' }).waitFor()
  assert.match(page.url(), /\?vue=flux&centre=I0007$/)
  await page.reload()
  await flow(page).waitFor()
  await page.getByRole('button', { name: 'Éventail' }).click()
  await page.locator('canvas').waitFor()
  assert.match(page.url(), /\?centre=I0007$/)
  await page.goBack()
  await flow(page).waitFor()
}

async function byKeys(page, address) {
  await page.goto(`${address}/?vue=flux`)
  await choose(page, 'Par origine')
  await flow(page).focus()
  await page.keyboard.press('ArrowUp')
  assert.match(await said(page), /^Camille .+ toute l’ascendance par ce chemin\./)
  await page.keyboard.press('ArrowUp')
  assert.match(await said(page), /, père, né en 1961\. .+ 1\/2 de l’ascendance \(50 %\) par ce chemin\. Origines mêlées/)
  await page.keyboard.press('ArrowRight')
  assert.match(await said(page), /, mère, née en 1964\. /)
  await page.locator('.tip').getByText('mère', { exact: true }).waitFor()
  await page.keyboard.press('Enter')
  await focused(page, panel(page))
  await page.keyboard.press('Escape')
  await focused(page, flow(page))
  // Up to what nobody knows, which leads to the child, here to the lead that exists.
  for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowUp')
  for (let i = 0; i < 32 && !/^Une piste/.test(await said(page)); i++) await page.keyboard.press('ArrowRight')
  const unknown = await said(page)
  const child = unknown.match(/^Une piste existe pour le père de (.+?)\. 1\/16 /)[1]
  await page.keyboard.press('Enter')
  await panel(page).getByRole('heading', { level: 2, name: child, exact: true }).waitFor()
  await focused(page, page.locator('.leads'))
  await page.keyboard.press('Escape')
  // Fewer generations: no more floors than that.
  await page.getByRole('button', { name: '9 générations' }).click()
  await page.getByText('4', { exact: true }).click()
  await page.getByRole('button', { name: '4 générations' }).waitFor()
  assert.equal(await flow(page).getByRole('listitem').count(), 4)
}

/** One gesture from a fragile ribbon to the first link that breaks, below it. */
async function doubtful(page, address) {
  await page.goto(`${address}/?vue=flux`)
  await choose(page, 'Par solidité')
  assert.ok((await page.locator('path.break').count()) > 5)
  const box = await flow(page).locator('svg').boundingBox()
  // The first ancestor of the seventh floor.
  await page.mouse.click(box.x + 8, box.y + box.height * 0.27)
  const doubt = panel(page).getByText(/^Le lien entre .+ est sans source\./)
  const link = await doubt.innerText()
  await panel(page).getByText(/^1\/64 /).waitFor()
  await panel(page).getByRole('button', { name: 'Voir ce lien' }).press('Enter')
  await panel(page).getByText(/^1\/8 /).waitFor()
  assert.ok(link.includes(`entre ${await name(page).textContent()} et`), link)
  assert.ok(link.startsWith(plain(await doubt.innerText())), 'the panel of the child does not say the link')
  await focused(page, panel(page))
  assert.equal(await panel(page).getByRole('button', { name: 'Voir ce lien' }).count(), 0)
  await page.keyboard.press('Escape')
  await focused(page, flow(page))
  await page.locator('.tip').getByText(/^Le lien entre/).waitFor()
}

/** An ancestor reached by two ways has two ribbons, and each says its own share. */
async function twice(page, address) {
  await page.goto(`${address}/?vue=flux`)
  await flow(page).focus()
  for (let i = 0; i < 6; i++) await page.keyboard.press('ArrowUp')
  for (let i = 0; i < 64 && !(await said(page)).includes('autre chemin'); i++) await page.keyboard.press('ArrowRight')
  assert.match(await said(page), / 1\/32 de l’ascendance \(3,1 %\) par ce chemin, et 1 autre chemin\./)
  assert.equal(await page.locator('path.end').count(), 2)
}

async function alone(page, address) {
  await page.goto(`${address}/?vue=flux&centre=I0282`)
  await page.getByText(/^Aucun parent/).waitFor()
  const [ribbon, line] = [await page.locator('path.known').boundingBox(), await page.getByText(/^Aucun parent/).boundingBox()]
  assert.ok(ribbon.y + ribbon.height < line.y, 'the only ribbon is under the text')
}

/** The way through an adoption says so, and which link it is. */
async function adopted(page, address) {
  await page.goto(`${address}/?vue=flux&centre=I0281`)
  await flow(page).focus()
  for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowUp')
  assert.match(await said(page), /, grand-père paternel \(par adoption\), .+ et son père adoptif .+ est sans source\.$/)
  await page.keyboard.press('Enter')
  await panel(page).getByText('Ce chemin passe par une adoption.').waitFor()
  await panel(page).getByText(/^Le lien entre .+ et son père adoptif .+ est sans source\./).waitFor()
}

/** A link, then a birthplace: the ribbons and the panel follow at once. All is taken back. */
async function corrected(page, address) {
  const press = (called) => panel(page).getByRole('button', { name: called, exact: true }).click()
  const line = (called) => panel(page).locator('[data-line]').filter({ hasText: called }).first()
  const back = async () => {
    await press('Annuler')
    await panel(page).getByText('l’arbre est comme avant').waitFor()
  }
  const fills = () => page.locator('path.known').evaluateAll((all) => all.map((one) => getComputedStyle(one).fill).join())
  const change = (before) =>
    page.waitForFunction((before) => [...document.querySelectorAll('path.known')].map((one) => getComputedStyle(one).fill).join() !== before, before)

  await page.setViewportSize({ width: 1600, height: 1000 })
  await page.goto(`${address}/?vue=flux&personne=I0015`)
  // It takes the keys when it comes, and would close the menu.
  await panel(page).and(page.locator(':focus')).waitFor()
  await choose(page, 'Par solidité')
  const fragile = await fills()
  await panel(page).getByRole('button', { name: 'Voir ce lien' }).click()
  await panel(page).getByText(/^Le lien entre .+ est sans source\./).waitFor()
  await press('Modifier')
  await line('Père ·').click()
  await panel(page).getByRole('radio', { name: 'Je le sais' }).check()
  await press('Enregistrer')
  await change(fragile)
  await press('Terminé')
  assert.equal(await panel(page).getByText(/^Le lien entre/).count(), 0, 'the link is still said to be doubtful')
  await back()
  await page.waitForFunction((before) => [...document.querySelectorAll('path.known')].map((one) => getComputedStyle(one).fill).join() === before, fragile)

  await page.goto(`${address}/?vue=flux&personne=I0001`)
  // It takes the keys when it comes, and would close the menu.
  await panel(page).and(page.locator(':focus')).waitFor()
  await choose(page, 'Par lieu de naissance')
  const born = await fills()
  await press('Modifier')
  await line('Naissance').click()
  await page.getByRole('combobox', { name: 'Lieu' }).fill('ballymorrin')
  await panel(page).locator('[role=option]').first().click()
  await press('Enregistrer')
  await change(born)
  await back()
}

/** The grandparents give the colours until the others come. */
async function refused(page, address) {
  await page.goto(address)
  await choose(page, 'Par origine')
  await page.route('**/api/origins?*', (route) => route.abort())
  await page.setViewportSize({ width: 320, height: 640 })
  await page.goto(`${address}/?vue=flux`)
  const alert = page.locator('.legend').getByRole('alert')
  await alert.getByText('Le serveur ne répond pas.').waitFor()
  const again = alert.getByRole('button', { name: 'Réessayer' })
  const box = await again.boundingBox()
  assert.ok(box.x + box.width <= 308, 'the button is cut')
  assert.ok((await page.locator('path.known').count()) > 100)
  await page.unroute('**/api/origins?*')
  await again.click()
  await page.getByRole('list', { name: 'Couleurs des origines' }).waitFor()
  page.errors.length = 0
}

/** Nothing is cut, and the legend hides no ribbon. */
async function fits(page, width) {
  for (const colour of COLOURS) {
    await choose(page, colour)
    const [legend, centre] = [await page.locator('.legend').boundingBox(), await page.locator('path.known').first().boundingBox()]
    assert.ok(centre.y + centre.height < legend.y, `the legend hides the centre at ${width}`)
    assert.ok(legend.x >= 0 && legend.x + legend.width <= width, `the legend is cut at ${width}`)
  }
  for (const view of ['Éventail', 'Flux']) {
    let end = 0
    for (const one of await page.locator('header > :visible').all()) {
      const box = await one.boundingBox()
      assert.ok(box.x >= end && box.x + box.width <= width, `${await one.textContent()} is cut at ${width}`)
      end = box.x + box.width
    }
    await page.getByRole('button', { name: view, exact: true }).click()
  }
  await flow(page).waitFor()
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width)
}

/** Nor on a small screen, where the legend has less room, and the grey no more than the others. */
async function unmoved(page) {
  const where = async () => [await flow(page).locator('svg').boundingBox(), ...(await ribbons(page, 'known')), ...(await ribbons(page, 'unknown'))]
  const seen = []
  for (const colour of COLOURS) {
    await choose(page, colour)
    seen.push(await where())
  }
  for (const one of seen.slice(1)) assert.deepEqual(one, seen[0])
}

/** Fewer generations than the link: it is shown all the same, as « Où chercher d’abord ? » does in the fan. */
async function linkAbove(page, address) {
  await page.goto(`${address}/?vue=flux`)
  await page.getByRole('button', { name: /^9 gén/ }).click()
  await page.getByText('3', { exact: true }).click()
  // Without the page being loaded again: the choice would be lost.
  await page.keyboard.press('Control+k')
  await page.keyboard.type('hortense aubépinel')
  await page.getByRole('dialog').getByRole('option').first().click()
  await panel(page).getByRole('button', { name: 'Voir ce lien' }).click()
  // A flat line has no height: not « visible » for Playwright.
  await page.locator('path.break.first').waitFor({ state: 'attached', timeout: 5000 })
}

/** Beside « Revenir à », only the other view has its button: the one that was pressed goes. */
async function keptFocus(page, address) {
  await page.goto(`${address}/?centre=I0002`)
  for (const view of ['Flux', 'Éventail']) {
    await page.getByRole('button', { name: view, exact: true }).press('Enter')
    await (view === 'Flux' ? flow(page) : page.locator('canvas')).waitFor()
    await page.waitForTimeout(300)
    assert.notEqual(await page.evaluate(() => document.activeElement.tagName), 'BODY', `the focus is lost after « ${view} »`)
  }
}

/** A finger opens the panel, which says the share; closed, the ribbon says the rest. */
async function touched(page) {
  await page.locator('path.known').nth(2).waitFor()
  const box = await page.locator('path.known').nth(2).boundingBox()
  await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2)
  await panel(page).getByText(/^1\/2 de l’ascendance/).waitFor()
  await panel(page).getByRole('button', { name: 'Fermer' }).tap()
  await page.locator('.tip').getByText(/^1\/2 de l’ascendance/).waitFor()
}

/** Every cell filled, one more generation than what is shown. */
function everybody(generations) {
  const people = Array.from({ length: 2 ** generations - 1 }, (_, i) => ({
    id: `I${i}`,
    sex: i % 2 ? 'M' : 'F',
    given: 'Anselme',
    surname: 'Aubépinel',
    years: '',
    ...(2 * i + 2 < 2 ** generations - 1 && {
      father: { person: 2 * i + 1, proof: 'probable' },
      mother: { person: 2 * i + 2, proof: 'sans_source' },
    }),
  }))
  return { you: 'I0', people, choices: [] }
}

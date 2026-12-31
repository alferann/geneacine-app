/**
 * Where the lines of somebody come from, on the invented family: the ring of the panel,
 * and the colours of the fan. Its shares are known by hand: Camille (I0000) has a
 * grandmother of the Munster and one of the Alentejo, a quarter each.
 */
import assert from 'node:assert/strict'

const plain = (said) => said.replace(/\s+/g, ' ').trim()
const panel = (page) => page.locator('.panel')
const ring = (page) => panel(page).getByRole('region', { name: 'Origines' })
const share = (page, name) => ring(page).getByRole('button', { name: new RegExp(`^${name} `) })
const shares = async (page) => (await ring(page).locator('.share').allInnerTexts()).map(plain)
const reason = (page) => ring(page).locator('.why')
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const wide = (page) => panel(page).evaluate((one) => one.scrollWidth - one.clientWidth)
const ROUTE = '**/api/origins/person*'

export async function checkOrigins(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  const page = await open({ ...COMPUTER, ...still })
  await parts(page, address)
  await why(page, address)
  await proved(page, address)
  await rareCases(page, address)
  await serverStops(page, address)
  assert.deepEqual(page.errors, [])
  await page.close()

  const phone = await open({ ...PHONE, ...still })
  for (const width of [390, 320]) {
    await phone.setViewportSize({ width, height: 640 })
    await phone.goto(`${address}/?personne=I0000`)
    await share(phone, 'Alentejo').tap()
    await reason(phone).getByRole('button', { name: 'Benedita Pedralmar' }).waitFor()
    assert.equal(await wide(phone), 0, `the panel is cut at ${width}`)
    const { height } = await ring(phone).locator('.shares').boundingBox()
    assert.ok(height < 240, `the shares are ${height} high at ${width}`)
  }
  assert.deepEqual(phone.errors, [])
  await phone.close()

  const full = await open({ ...COMPUTER, ...still })
  await manyShares(full, address)
  assert.deepEqual(full.errors, [])
  await full.close()
}

/** Each parent weighs a half, whatever is known behind, and nothing is only a colour. */
async function parts(page, address) {
  await page.goto(`${address}/?personne=I0000`)
  const said = await shares(page).then((all) => (all.length ? all : share(page, 'Munster').waitFor().then(() => shares(page))))
  assert.deepEqual(said.slice(0, 2), ['Alentejo 25 %', 'Munster 25 %'])
  assert.match(said.at(-1), /^inconnu /)
  const sum = said.reduce((sum, one) => sum + Number(one.match(/([\d,]+) %/)[1].replace(',', '.')), 0)
  assert.ok(Math.abs(sum - 100) < 0.4, `the shares make ${sum}`)
  await ring(page).getByText(/Origines estimées.*pas de la génétique/).waitFor()
  assert.equal(await reason(page).count(), 0)
}

/** Which ancestors, born where and when, by which way, and what is missing. */
async function why(page, address) {
  await share(page, 'Munster').focus()
  await page.keyboard.press('Enter')
  await reason(page).getByRole('heading', { name: /^Munster \(Irlande\), 25/ }).waitFor()
  const line = plain(await reason(page).getByRole('listitem').first().innerText())
  assert.match(line, /^.+ 6,3 % .+, Munster, Irlande · .+ Fragile : .+ › .+ › Camille$/)
  await page.keyboard.press('Enter')
  await reason(page).waitFor({ state: 'detached' })
  await focused(page, share(page, 'Munster'))

  // The ring itself is under the hand too.
  await ring(page).locator('svg').click({ position: { x: 33, y: 12 } })
  await reason(page).getByRole('heading', { name: /^Inconnu, / }).waitFor()
  await reason(page).getByText(/^S(on père est inconnu|a mère est inconnue|a naissance|on décès|e lieu)/).first().waitFor()
  const first = reason(page).getByRole('listitem').getByRole('button').first()
  const name = await first.innerText()
  await first.click()
  await panel(page).getByRole('heading', { level: 2, name, exact: true }).waitFor()

  // Born away from her lines: it is said apart.
  await page.goto(`${address}/?personne=I0002`)
  await share(page, 'Alentejo').waitFor()
  assert.equal((await shares(page))[0], 'Alentejo 50 %')
  await ring(page).getByText('Naissance ailleurs que dans ces régions : Limousin.').waitFor()
}

/** What the invented family does not have: proofs all the way, two cultures, no names. */
async function proved(page, address) {
  await page.route(ROUTE, async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    const [one, two] = json.shares
    one.solid = one.share
    for (const end of one.ends) end.solid = end.share
    two.solid = two.share / 2
    two.possible = ['bleue', 'verte']
    two.ends[0].cultures = two.possible
    two.ends[0].sources = ['Traité inventé, 1er mai 1800']
    await route.fulfill({ response, json: { ...json, named: false } })
  })
  await page.goto(`${address}/?personne=I0000`)
  await share(page, 'Munster').click()
  const said = await shares(page)
  assert.deepEqual(said.slice(0, 2), ['Alentejo 25 %', 'Munster 25 % bleue ou verte · en partie fragile'])
  assert.match(said[2], / fragile$/)
  await reason(page).getByText('Culture bleue ou verte : le lieu et la date ne tranchent pas.').waitFor()
  await reason(page).getByText('Sources : Traité inventé, 1er mai 1800.').waitFor()
  await ring(page).getByText(/Les noms des régions manquent/).waitFor()
  await share(page, 'Alentejo').click()
  await reason(page).getByText('Solide : la naissance et chaque lien sont prouvés.').first().waitFor()
  await page.unroute(ROUTE)
}

/** Beyond five shares the others are asked for, and the keys go on from there. */
async function manyShares(page, address) {
  await page.route(ROUTE, async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    const [one] = json.shares
    json.shares = Array.from({ length: 8 }, (_, i) => ({ ...one, name: `Région ${i + 1}`, share: 1 / 16, solid: 0 }))
    json.unknown.share = 0.5
    await route.fulfill({ response, json })
  })
  await page.goto(`${address}/?personne=I0000`)
  await share(page, 'Région 1').waitFor()
  // What is unknown is always there.
  assert.equal(await ring(page).locator('.share').count(), 7)
  await share(page, 'inconnu').waitFor()
  await ring(page).getByRole('button', { name: '3 autres' }).focus()
  await page.keyboard.press('Enter')
  await share(page, 'Région 8').waitFor()
  await page.unroute(ROUTE)
  await focused(page, share(page, 'Région 6'))
}

/** An adoption, somebody of whom nothing is known, and an ancestor reached twice. */
async function rareCases(page, address) {
  await page.goto(`${address}/?personne=I0281`)
  await ring(page).getByText('Une adoption y est suivie.').waitFor()
  assert.deepEqual((await shares(page)).slice(0, 2), ['Alentejo 25 %', 'Munster 25 %'])

  await page.goto(`${address}/?personne=I0282`)
  await share(page, 'inconnu').waitFor()
  assert.deepEqual(await shares(page), ['inconnu 100 %'])
  await share(page, 'inconnu').click()
  await reason(page).getByText('Sa naissance manque.').waitFor()

  await page.goto(`${address}/?personne=I0000`)
  await share(page, 'Limousin').click()
  await reason(page).getByText(/› Camille, et 1\sautre chemin$/).first().waitFor()
}

async function serverStops(page, address) {
  const { promise: asked, resolve } = Promise.withResolvers()
  await page.route(ROUTE, resolve, { times: 1 })
  await page.goto(`${address}/?personne=I0000`)
  const late = await asked
  await ring(page).getByRole('status').getByText('Chargement des origines…').waitFor()
  await late.abort()
  // The rest of the panel does not wait for it.
  await panel(page).getByRole('heading', { name: 'Sa vie' }).waitFor()
  await ring(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  await ring(page).getByRole('button', { name: 'Réessayer' }).click()
  await share(page, 'Alentejo').waitFor()
  // The browser itself notes the request that failed.
  page.errors.length = 0
}

const colours = (page) => page.getByRole('button', { name: /^Couleurs/ })
const legend = (page) => page.getByRole('list', { name: 'Couleurs des origines' })
const said = (page) => page.locator('p[aria-live]')
const names = async (page) => (await legend(page).getByRole('listitem').allInnerTexts()).map(plain).sort()

export async function checkColours(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  const page = await open({ ...COMPUTER, ...still })
  await chosen(page, address)
  await withProofs(page)
  await refused(page, address)
  await corrected(page, address)
  assert.deepEqual(page.errors, [])
  await page.close()

  for (const width of [390, 320]) {
    const phone = await open({ ...PHONE, ...still, viewport: { width, height: 640 } })
    await colours(phone).tap()
    const menu = await phone.getByRole('group', { name: 'Couleurs' }).boundingBox()
    assert.ok(menu.x >= 0 && menu.x + menu.width <= width, `the choice is cut at ${width}`)
    await phone.getByText('Par origine').tap()
    await legend(phone).waitFor()
    await phone.getByRole('button', { name: 'Preuves' }).tap()
    await phone.getByText('premier lien qui casse').waitFor()
    const box = await phone.locator('.legend').boundingBox()
    assert.ok(box.x >= 0 && box.x + box.width <= width && box.height < 200, `the legend is too large at ${width}`)
    assert.equal(await phone.evaluate(() => document.documentElement.scrollWidth), width)
    assert.deepEqual(phone.errors, [])
    await phone.close()
  }

  const wide = await open({ viewport: { width: 1920, height: 1080 }, ...still })
  await besidePanel(wide, address)
  assert.deepEqual(wide.errors, [])
  await wide.close()
}

/** What was turned on beside a panel gets its room once the panel is closed. */
async function besidePanel(page, address) {
  const zoom = () => page.getByRole('button', { name: 'Voir tout l’éventail' }).innerText().then(plain)
  const proofs = page.getByRole('button', { name: 'Preuves' })
  const turnOn = async () => {
    await colours(page).click()
    await page.getByText('Par origine').click()
    await legend(page).waitFor()
    await proofs.click()
    await page.getByText('premier lien qui casse').waitFor()
    await page.waitForTimeout(300)
  }
  await turnOn()
  const whole = await zoom()
  await proofs.click()
  await colours(page).click()
  await page.getByText('Par grand-parent').click()
  await page.locator('.legend').waitFor({ state: 'detached' })

  await page.goto(`${address}/?personne=I0000`)
  await share(page, 'Munster').waitFor()
  await turnOn()
  await panel(page).getByRole('button', { name: 'Fermer' }).click()
  await panel(page).waitFor({ state: 'detached' })
  await page.waitForTimeout(500)
  assert.equal(await zoom(), whole)
}

/** The colour in the middle of the first cell above the centre. */
const colour = (page) =>
  page.evaluate(async () => {
    await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))
    const canvas = document.querySelector('canvas')
    return [...canvas.getContext('2d').getImageData(850 * devicePixelRatio, 560 * devicePixelRatio, 1, 1).data].slice(0, 3)
  })

/** With the keys, and again at the next visit; the address says nothing of it. */
async function chosen(page, address) {
  const before = await colour(page)
  assert.equal(await legend(page).count(), 0)
  await colours(page).focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('ArrowDown')
  await page.getByRole('list', { name: 'Couleurs des lieux de naissance' }).getByText('Munster').waitFor()
  await page.keyboard.press('ArrowDown')
  await legend(page).waitFor()
  await page.keyboard.press('Enter')
  await focused(page, colours(page))
  // Escape closes the menu, and nothing behind it.
  await page.keyboard.press('Enter')
  await page.getByRole('group', { name: 'Couleurs' }).waitFor()
  await page.keyboard.press('Escape')
  await page.getByRole('group', { name: 'Couleurs' }).waitFor({ state: 'detached' })
  await focused(page, colours(page))
  assert.deepEqual(await names(page), ['Alentejo', 'Limousin', 'Munster', 'Nordland', 'Vestland', 'origine inconnue', 'origines mêlées'])
  await page.getByText('Estimation d’après les lieux, pas la génétique.').waitFor()
  const after = await colour(page)
  assert.notDeepEqual(after, before)

  assert.ok(!/couleur|origine/.test(page.url()))
  await page.reload()
  await legend(page).waitFor()
  await page.waitForTimeout(300)
  assert.deepEqual(await colour(page), after)
  // Read without the colour: the bubble, and what the keys reach.
  await page.locator('canvas').focus()
  await page.keyboard.press('ArrowUp')
  assert.match(plain(await said(page).textContent()), /Origines mêlées, inconnues à [\d,]+ %\.$/)
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('ArrowUp')
  assert.match(plain(await said(page).textContent()), /Origine estimée : Limousin, 100 %\.$|Origine estimée : Limousin, \d/)
  await page.locator('.tip').getByText(/^Origine estimée : Limousin/).waitFor()

  // Fewer generations change nothing to it.
  const whole = await said(page).textContent()
  await page.getByRole('button', { name: '14 génération' }).click()
  await page.getByText('3', { exact: true }).click()
  await page.locator('canvas').focus()
  for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowUp')
  assert.equal(await said(page).textContent(), whole)
  await page.goto(address)
  await legend(page).waitFor()
}

/** What is not linked fades, with these colours too. */
async function withProofs(page) {
  const before = await page.evaluate(() => document.querySelector('canvas').toDataURL())
  await page.getByRole('button', { name: 'Preuves' }).click()
  await page.getByText('premier lien qui casse').waitFor()
  await legend(page).waitFor()
  await page.waitForTimeout(300)
  assert.notEqual(await page.evaluate(() => document.querySelector('canvas').toDataURL()), before)
  // Both legends take several lines: the fan leaves them the room, up to its centre.
  const viewport = page.viewportSize()
  await page.setViewportSize({ width: 1366, height: 768 })
  await page.waitForTimeout(300)
  await page.locator('canvas').focus()
  await page.keyboard.press('ArrowUp')
  const centre = await page.locator('.tip').evaluate((tip) => parseFloat(tip.style.top))
  const top = (await page.locator('.legend').boundingBox()).y
  assert.ok(centre + 10 < top, `the legend hides the centre: ${centre}, ${top}`)
  await page.setViewportSize(viewport)
  await page.getByRole('button', { name: 'Preuves' }).click()
}

/** The grandparents keep their colours as long as the origins do not come. */
async function refused(page, address) {
  await page.route('**/api/origins?*', (route) => route.abort())
  await page.goto(address)
  const alert = page.locator('.legend').getByRole('alert')
  await alert.getByText('Le serveur ne répond pas.').waitFor()
  await page.unroute('**/api/origins?*')
  await alert.getByRole('button', { name: 'Réessayer' }).click()
  await legend(page).waitFor()
  page.errors.length = 0
}

/** The last of a line was born elsewhere: her share, then those of her son, follow. */
async function corrected(page, address) {
  await page.goto(`${address}/?centre=I0009&personne=I0020`)
  await legend(page).waitFor()
  assert.deepEqual(await names(page), ['Munster'])
  await share(page, 'Munster').waitFor()
  await panel(page).getByRole('button', { name: 'Modifier', exact: true }).click()
  await panel(page).locator('[data-line]').filter({ hasText: 'Naissance' }).first().click()
  await page.getByRole('combobox', { name: 'Lieu' }).fill('isfjel')
  await panel(page).locator('[role=option]').filter({ hasText: 'Isfjelden' }).click()
  await panel(page).getByRole('button', { name: 'Enregistrer', exact: true }).click()
  await panel(page).getByText('C’est enregistré.').waitFor()
  await legend(page).getByText('Nordland').waitFor()
  await panel(page).getByRole('button', { name: 'Terminé' }).click()
  await share(page, 'Nordland').waitFor()
  assert.deepEqual(await shares(page), ['Nordland 100 %'])
  await panel(page).getByRole('button', { name: 'Annuler', exact: true }).click()
  await share(page, 'Munster').waitFor()
  await legend(page).getByText('Nordland').waitFor({ state: 'detached' })
}

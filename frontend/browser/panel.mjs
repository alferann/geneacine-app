/**
 * The panel of somebody and the search, on the invented family: its miller (I0007) has
 * a birth in two versions, a lead, a long note and an address that is a trap.
 */
import assert from 'node:assert/strict'

export async function checkPanel(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  const page = await open({ ...COMPUTER, ...still }, null, '/?centre=I0001&next=//evil.invalid&personne=I0007')
  await story(page, address)
  await evidence(page)
  await relatives(page)
  await presumed(page, address)
  await sourceNotes(page, address)
  await lateAnswers(page, address)
  await search(page)
  await slowSearch(page)
  await serverStops(page)
  await sessionEnds(page)
  // One page for all: the application keeps few browsers signed in.
  const small = await open({ ...COMPUTER, ...still })
  for (const [width, height] of [[1280, 720], [1000, 700], [820, 1180], [844, 390], [780, 700]]) {
    await small.setViewportSize({ width, height })
    await small.goto(`${address}/?centre=I0001&personne=I0004`)
    await beside(small)
  }
  await small.close()
  await narrow(open, { ...PHONE, ...still, viewport: { width: 320, height: 640 } })
  await phone(await open({ ...PHONE, ...still }))
}

const parts = (page) => {
  const panel = page.getByRole('dialog', { name: /./ }).and(page.locator('.panel'))
  return { panel, name: panel.getByRole('heading', { level: 2 }), tab: (name) => panel.getByRole('tab', { name }) }
}

async function isOpenOn(page, name) {
  await parts(page).name.and(page.getByText(name, { exact: true })).waitFor()
}

async function story(page, address) {
  const { panel } = parts(page)
  // The login kept the address, and nothing else that was in it.
  assert.equal(page.url(), `${address}/?centre=I0001&personne=I0007`)
  await isOpenOn(page, 'Barnabé Valombre')
  await panel.getByText('arrière-grand-père, côté paternel · 1901 – 1958').waitFor()

  const life = await panel.locator('.life > li').allInnerTexts()
  assert.match(life[0], /14 février 1901 · Valbrume[^]*Naissance[^]*prouvé/)
  assert.match(life[1], /1898 · Pontvermeil[^]*Naissance[^]*sans source[^]*autre version/)
  assert.ok(life.some((one) => /Recensement[^]*probable[^]*Livret de famille[^]*Page de registre/.test(one)))
  // The namesake is apart, and said to be out of the tree.
  assert.ok(!life.some((one) => one.includes('Service militaire')))
  assert.match(await panel.locator('.leads').innerText(), /Hors de l’arbre[^]*Service militaire[^]*piste/)
}

async function evidence(page) {
  const { panel, tab } = parts(page)
  await tab('Histoire').focus()
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowRight')
  await panel.getByText('javascript:alert').waitFor()
  const links = () => panel.locator('a').evaluateAll((all) => all.map((one) => one.href))
  assert.deepEqual(await links(), ['https://demo.invalid/recensements?page=12'])
  await panel.getByText('Notée peu fiable').waitFor()
  await page.keyboard.press('ArrowRight')
  await panel.getByText("<b>l'ancien site</b>").waitFor()
  assert.deepEqual(await links(), ['https://demo.invalid/moulins'])
  const last = panel.getByText('Registre 12 : rien')
  const height = () => panel.evaluate((element) => element.scrollHeight)
  const folded = await height()
  await panel.getByRole('button', { name: 'Lire la suite' }).click()
  assert.ok((await height()) > folded + 300)
  await last.scrollIntoViewIfNeeded()
}

/** From one to the next, whoever they are, then back. */
async function relatives(page) {
  const { panel, name, tab } = parts(page)
  await tab('Famille').click()
  await panel.getByRole('button', { name: /Anselme Valombre/ }).click()
  await isOpenOn(page, 'Anselme Valombre')
  assert.match(page.url(), /personne=I0290$/)
  await panel.and(page.locator(':focus')).waitFor()
  await panel.getByRole('button', { name: 'Nom inconnu' }).click()
  await isOpenOn(page, 'Nom inconnu')
  await page.goBack()
  await page.goBack()
  await isOpenOn(page, 'Barnabé Valombre')
  await page.reload()
  await isOpenOn(page, 'Barnabé Valombre')

  // The weaver has a possible father, who has her as a possible child.
  await page.goto(page.url().replace('I0007', 'I0014'))
  await panel.locator('.leads').getByRole('button', { name: /Duarte Pedralmar.*père possible/ }).click()
  await isOpenOn(page, 'Duarte Pedralmar (ou Pedralmare, Pedra-Mar)')
  await panel.getByText('aucun lien connu avec vous').waitFor()
  await panel.locator('.leads').getByRole('button', { name: /enfant possible/ }).waitFor()

  // Two ways to the ancestor of two cousins.
  await page.goto(page.url().replace('I0288', 'I0031'))
  await panel.getByText('2 chemins vers vous').click()
  assert.equal(await panel.locator('.paths li').count(), 2)
  assert.match(await panel.locator('.paths li').first().innerText(), /^Hortense › .+ › vous$/)

  // Why the mother may be alive.
  await page.goto(page.url().replace('I0031', 'I0002'))
  await panel.getByText('Présumée vivante').click()
  await panel.getByText('la naissance date au plus tard du 7 mai 1964').waitFor()

  assert.deepEqual(page.errors, [])
  await page.goto(page.url().replace('I0002', 'I9999'))
  await name.and(page.getByText('Cette personne n’est pas dans l’arbre.')).waitFor()
  // The browser itself notes the answer 404.
  page.errors.length = 0
  await page.keyboard.press('Escape')
  await panel.waitFor({ state: 'detached' })
  assert.match(page.url(), /\?centre=I0001$/)
}

/** Nobody noted his death, and his trade has no date. */
async function presumed(page, address) {
  const { panel } = parts(page)
  await page.goto(`${address}/?centre=I0001&personne=I0046`)
  await isOpenOn(page, 'Anselme Valombre')
  await panel.getByText('Présumé décédé').click()
  await panel.getByText(/Aucun décès n’est noté.* 26 juillet 1810, il y a plus de 110 ans\.$/).waitFor()
  await panel.getByRole('heading', { name: 'Sans date' }).waitFor()
  assert.match(await panel.locator('.undated').innerText(), /^Métier/)
  assert.equal(await panel.getByText('Date inconnue').count(), 0)
  assert.equal(await panel.locator('.life').getByText('Métier').count(), 0)
}

/** What is noted on a whole register is under it, and not among the notes about him. */
async function sourceNotes(page, address) {
  const { panel, tab } = parts(page)
  await page.goto(`${address}/?centre=I0001&personne=I0017`)
  await tab('Sources').click()
  const register = panel.locator('section', { has: page.getByRole('heading', { level: 3, name: 'Registres de Valbrume' }) })
  await register.getByRole('heading', { level: 4, name: 'Transcription' }).waitFor()
  assert.match(await register.innerText(), /3 E 12[^]*Transcription[^]*<la grande roue>[^]*\n {2}- le puits, jamais[^]*Pour : /)
  assert.equal(await panel.evaluate((element) => element.scrollWidth - element.clientWidth), 0)
  await tab('Notes').click()
  await panel.getByText('Aucune note.').waitFor()
}

/** The server is slow, and something else was asked for since. */
async function lateAnswers(page, address) {
  const { panel, tab } = parts(page)
  const back = page.getByRole('button', { name: /^Revenir à/ })
  const hold = async (url) => {
    let release
    const held = new Promise((done) => (release = done))
    await page.route(url, async (route) => {
      await held
      await route.continue()
    })
    return async () => {
      const answer = page.waitForResponse(url)
      release()
      await (await answer).finished()
      await page.waitForTimeout(200)
      await page.unroute(url)
    }
  }

  // Put at the centre, then back before the fan is there.
  await page.goto(`${address}/?personne=I0282`)
  const fan = '**/api/ancestry?centre=I0282'
  const showFan = await hold(fan)
  const asked = page.waitForRequest(fan)
  await panel.getByRole('button', { name: 'Centrer ici' }).click()
  await asked
  await page.goBack()
  await panel.waitFor()
  await showFan()
  assert.equal(await back.count(), 0)
  assert.match(page.url(), /\/\?personne=I0282$/)
  await panel.getByRole('button', { name: 'Centrer ici' }).click()
  await back.waitFor()

  // Somebody is opened before the fan is there: the focus stays on their panel.
  await page.goto(`${address}/?personne=I0282`)
  const showIt = await hold(fan)
  await panel.getByRole('button', { name: 'Centrer ici' }).click()
  await panel.waitFor({ state: 'detached' })
  await page.keyboard.press('Control+k')
  await page.keyboard.type('barnabe 1901')
  await page.getByRole('option').first().waitFor()
  await page.keyboard.press('Enter')
  await isOpenOn(page, 'Barnabé Valombre')
  await showIt()
  await back.waitFor()
  await panel.and(page.locator(':focus')).waitFor()

  // The tree has no centre: nobody is said to be unrelated to "vous".
  await page.route('**/api/person*', async (route) => {
    const answer = await (await route.fetch()).json()
    return route.fulfill({ json: { ...answer, kin: null, rooted: false } })
  })
  await page.goto(`${address}/?personne=I0022`)
  await isOpenOn(page, "Una O'Farrowen")
  assert.doesNotMatch(await panel.locator('.who').innerText(), /vous|^ · /m)
  await page.unroute('**/api/person*')

  // The button is about the person who is shown, not about the one who is awaited.
  await page.goto(`${address}/?personne=I0007`)
  await tab('Famille').click()
  const showPerson = await hold('**/api/person?id=I0290')
  await panel.getByRole('button', { name: /Anselme Valombre/ }).click()
  await page.waitForURL(/personne=I0290$/)
  await isOpenOn(page, 'Barnabé Valombre')
  await panel.getByRole('button', { name: 'Centrer ici' }).click()
  await page.waitForURL(/centre=I0007$/)
  await showPerson()
  await back.waitFor()
  assert.deepEqual(page.errors, [])

  await page.goto(`${address}/?centre=I0001`)
  await page.locator('canvas').waitFor()
}

async function search(page) {
  const { panel } = parts(page)
  const field = page.getByRole('combobox')
  const options = page.getByRole('option')
  // No need of the mouse, nor of the accents, and one letter is wrong.
  await page.keyboard.press('Control+k')
  await page.keyboard.type('CLEMENCE vaudorr')
  await options.first().waitFor()
  assert.match(await options.first().innerText(), /^Clémence Vaudoré/m)
  await page.keyboard.press('Enter')
  await isOpenOn(page, 'Clémence Vaudoré')
  await panel.and(page.locator(':focus')).waitFor()

  // A place leads to its people. It comes before a postcard, and before a register that
  // only says it in the title written with its reading.
  await page.keyboard.press('Meta+k')
  await page.keyboard.type('valbrume')
  await options.first().waitFor()
  assert.equal(await options.count(), 3)
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: /^Valbrume/ }).waitFor()
  assert.ok((await options.count()) > 50)
  await page.keyboard.type('barnabe 1901')
  await page.waitForFunction(() => document.querySelectorAll('[role=option]').length === 1)
  await page.keyboard.press('Enter')
  await isOpenOn(page, 'Barnabé Valombre')

  // Escape leaves the place, then the search, and the panel stays.
  await page.keyboard.press('Control+k')
  await page.keyboard.type('pontvermeil')
  await options.first().waitFor()
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: /^Pontvermeil/ }).waitFor()
  await page.keyboard.press('Escape')
  await page.keyboard.type('zzzz')
  await page.getByText('Rien de ce nom dans l’arbre.').waitFor()
  await page.keyboard.press('Escape')
  await field.waitFor({ state: 'detached' })
  await isOpenOn(page, 'Barnabé Valombre')
  assert.deepEqual(page.errors, [])
}

/** What is typed before the list is there counts, and a list that is cut says it. */
async function slowSearch(page) {
  const field = page.getByRole('combobox')
  const index = '**/api/search'
  const { promise: asked, resolve } = Promise.withResolvers()
  await page.route(index, resolve, { times: 1 })
  await page.keyboard.press('Control+k')
  const late = await asked
  await page.keyboard.type('lili')
  await page.getByText('Chargement de la liste…').waitFor()
  await page.keyboard.press('Enter')
  await late.continue()
  await isOpenOn(page, 'Clémence Vaudoré')
  await field.waitFor({ state: 'detached' })
  await page.goBack()
  await isOpenOn(page, 'Barnabé Valombre')

  await page.route(index, (route) => route.abort(), { times: 1 })
  await page.keyboard.press('Control+k')
  await page.getByRole('button', { name: 'Réessayer' }).click()
  await field.and(page.locator(':focus')).waitFor()
  await page.keyboard.type('a')
  await page.getByText(/^Les 30 premiers sur \d+ :/).waitFor()
  await page.getByRole('status').getByText(/^\d+ résultats, les \d+ premiers sont dans la liste$/).waitFor()
  await page.keyboard.press('Escape')
  await isOpenOn(page, 'Barnabé Valombre')
  // The browser itself notes the request that failed.
  page.errors.length = 0
}

/** On a small screen, nothing that can be used is under the panel. */
async function beside(page) {
  const { panel, name } = parts(page)
  await isOpenOn(page, 'Aoife Dunmorrin')
  const { width, height } = page.viewportSize()
  const { x: edge } = await panel.boundingBox()
  for (const bar of ['header', 'footer']) {
    let end = 0
    for (const one of await page.locator(`${bar} > :visible`).all()) {
      const box = await one.boundingBox()
      const what = `${bar} at ${width}, ${await one.textContent()}`
      assert.ok(box.x >= end && box.x + box.width <= edge, `${what} is cut`)
      end = box.x + box.width
    }
  }
  // The views have their own place, beside the other controls or under them.
  const views = await page.getByRole('navigation', { name: 'Vues' }).boundingBox()
  const controls = await page.locator('footer').boundingBox()
  assert.ok(views.x >= 0 && views.x + views.width <= edge, `the views are cut at ${width}`)
  assert.ok(
    views.x + views.width <= controls.x || views.y >= controls.y + controls.height,
    `the views are under the controls at ${width}`,
  )
  // Her place in the fan, on the right, is on what is left of the page.
  const tip = page.locator('.tip', { hasText: 'Aoife Dunmorrin' })
  let seen = false
  for (let y = 100; y < height - 60 && !seen; y += 24) {
    for (let x = 10; x < edge - 5 && !seen; x += 24) {
      await page.mouse.move(x, y)
      seen = (await tip.count()) > 0
    }
  }
  assert.ok(seen, `she is under the panel at ${width}`)

  // Escape closes the panel, wherever the focus is.
  await page.getByRole('button', { name: 'Menu', exact: true }).focus()
  await page.keyboard.press('Escape')
  await panel.waitFor({ state: 'detached' })
  await page.goBack()
  await name.click()
  await page.keyboard.press('Escape')
  await panel.waitFor({ state: 'detached' })
  assert.deepEqual(page.errors, [])
}

/** The panel says it and tries again; an answer that comes too late changes nothing. */
async function serverStops(page) {
  const { panel, name, tab } = parts(page)
  const mother = panel.getByRole('button', { name: /Mélanie Tisserel/ })
  await tab('Famille').click()
  await page.route('**/api/person*', (route) => route.abort())
  await mother.click()
  await name.and(page.getByText('Le serveur ne répond pas.')).waitFor()
  await page.unroute('**/api/person*')
  await panel.getByRole('button', { name: 'Réessayer' }).click()
  await isOpenOn(page, 'Mélanie Tisserel')
  await page.goBack()
  await isOpenOn(page, 'Barnabé Valombre')

  const { promise: asked, resolve } = Promise.withResolvers()
  await page.route('**/api/person*', resolve, { times: 1 })
  await mother.click()
  const late = await asked
  const back = page.waitForResponse('**/api/person?id=I0007')
  await page.goBack()
  await (await back).finished()
  await late.continue()
  await (await late.request().response()).finished()
  await page.waitForTimeout(100)
  await isOpenOn(page, 'Barnabé Valombre')
  // The browser itself notes the request that failed.
  page.errors.length = 0
}

/** A long name, or one without a space, stays whole on the narrowest phone. */
async function narrow(open, options) {
  const people = [
    { id: 'long', given: 'Maximilienne-Alexandrine', surname: 'de Quatrevignes-Chantebise de Lormerai' },
    { id: 'wide', given: 'W'.repeat(40), surname: 'M'.repeat(40) },
  ].map((one) => ({ ...one, sex: 'F', years: '1760/1765 – 1820/1830' }))
  const page = await open(options, { you: 'long', people, choices: [] })
  const { panel, tab } = parts(page)
  for (const { id, given, surname } of people) {
    await page.evaluate((id) => {
      history.pushState(null, '', `?personne=${id}`)
      dispatchEvent(new PopStateEvent('popstate'))
    }, id)
    await isOpenOn(page, `${given} ${surname}`)
    for (const one of ['Histoire', 'Famille', 'Sources', 'Notes']) {
      await tab(one).tap()
      assert.equal(await panel.evaluate((element) => element.scrollWidth - element.clientWidth), 0, `${id}, ${one}`)
    }
    const { x, width } = await panel.getByRole('heading', { level: 2 }).boundingBox()
    assert.ok(x >= 0 && x + width <= options.viewport.width, `${id} is cut`)
  }
  assert.deepEqual(page.errors, [])
  await page.close()
}

/** Signed in again, they are back where they were going. */
async function sessionEnds(page) {
  const { panel, tab } = parts(page)
  await tab('Famille').click()
  await page.context().clearCookies()
  await panel.getByRole('button', { name: /Apolline Tisserel/ }).click()
  await page.getByLabel('Mot de passe').fill('famille fictive')
  await page.keyboard.press('Enter')
  await isOpenOn(page, 'Apolline Tisserel')
  await page.close()
}

async function phone(page) {
  const { panel } = parts(page)
  const screen = { x: 0, y: 0, ...page.viewportSize() }
  await page.getByRole('button', { name: 'Rechercher' }).tap()
  assert.deepEqual(await page.locator('dialog').boundingBox(), screen)
  await page.getByRole('combobox').fill('pedra-mar')
  await page.getByRole('option').first().tap()
  await isOpenOn(page, 'Duarte Pedralmar (ou Pedralmare, Pedra-Mar)')
  assert.deepEqual(await panel.boundingBox(), screen)
  // What is behind it cannot be reached.
  for (let i = 0; i < 12; i++) {
    await page.keyboard.press('Tab')
    assert.ok(await page.evaluate(() => !document.activeElement.closest('header, main, footer')))
  }
  assert.equal(await panel.evaluate((element) => element.scrollWidth - element.clientWidth), 0)
  await page.goBack()
  await panel.waitFor({ state: 'detached' })
  await sourceNotes(page, new URL(page.url()).origin)
  assert.deepEqual(page.errors, [])
  await page.close()
}

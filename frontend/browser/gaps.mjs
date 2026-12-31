/**
 * What nobody knows yet, on the invented family, after what research.mjs did there: Tomé
 * (I0041) has a possible father, no mother, and was looked for once.
 */
import assert from 'node:assert/strict'
import { invent } from './invent.mjs'
import { fits } from './research.mjs'

const TOME = 'Tomé Serrabranca'
const FATHER = 'I0001'
const MARRIAGE = 'Le mariage de Firmin et Eulalie'
const PATH = '/?recherches=inconnu'
/** Not those of one person. */
const ALL = '**/api/gaps*'

const plain = (said) => said.replace(/\s+/g, ' ').trim()
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const list = (page) => page.getByRole('dialog', { name: 'Ce que nous ne savons pas encore' })
const searches = (page) => page.getByRole('dialog', { name: 'Recherches', exact: true })
const opener = (page) => searches(page).getByRole('button', { name: 'Ce que nous ne savons pas encore' })
const branch = (page, kin) => list(page).locator('details.branch', { hasText: kin })
const rows = (page, kin) => branch(page, kin).getByRole('listitem')
const status = async (page) => plain(await list(page).getByRole('status').first().innerText())
const filter = (page, name) => list(page).getByRole('button', { name, exact: true })
const missing = (page) => page.getByRole('region', { name: 'Ce qui manque' })
const read = (page, path = '') => page.evaluate(async (path) => (await fetch(`/api/gaps${path}`)).json(), path)

export async function checkGaps(open, address, { COMPUTER, PHONE }) {
  const page = await open({ ...COMPUTER, reducedMotion: 'reduce' })
  await withTheKeys(page, address)
  await filtered(page)
  await everybody(page)
  await nobody(page, address)
  await followsTheCentre(page, address)
  await searched(page, address)
  await lost(page, address)
  await grown(page, address)
  await empty(page, address)
  assert.deepEqual(page.errors, [])
  await page.close()
  await onPhone(await open({ ...PHONE, reducedMotion: 'reduce' }), address)
  await large(open, PHONE)
}

/** There, to somebody, and back where it was; then to the searches as they were left. */
async function withTheKeys(page, address) {
  await page.goto(`${address}/?recherches=oui`)
  const field = searches(page).getByRole('textbox', { name: 'Que faut-il chercher ?' })
  await field.fill('Un début de question')
  await opener(page).focus()
  await page.keyboard.press('Enter')
  await focused(page, list(page))
  assert.match(page.url(), /\?recherches=inconnu$/)
  await list(page).getByText(/^Il manque quelque chose à vos 282\sancêtres connus\.$/).waitFor()
  assert.equal(await searches(page).count(), 0)

  await branch(page, 'grand-mère maternelle').locator('summary').focus()
  await page.keyboard.press('Enter')
  const row = rows(page, 'grand-mère maternelle').getByRole('button', { name: TOME })
  assert.match(plain(await row.innerText()), /Mère inconnue, une piste à vérifier pour son père, 2 faits sans preuve 1 recherche a écrit dans sa fiche, cherché 1 fois sans résultat$/)
  await row.focus()
  const top = await list(page).evaluate((one) => one.scrollTop)
  assert.ok(top > 0)
  for (const leave of [() => page.keyboard.press('Escape'), () => page.goBack()]) {
    await page.keyboard.press('Enter')
    await page.getByRole('dialog', { name: TOME }).waitFor()
    const said = missing(page)
    await said.getByText('Mère inconnue').waitFor()
    await said.getByText('Une piste à vérifier pour son père').waitFor()
    await said.getByText('Registres de Vila Pedralmar : Baptême vers 1852').waitFor()
    await said.getByText(/· sans résultat$/).waitFor()
    await leave()
    await focused(page, row)
    assert.equal(await list(page).evaluate((one) => one.scrollTop), top)
  }
  // Asked for again meanwhile: nothing moves.
  await page.waitForLoadState('networkidle')
  await focused(page, row)

  await page.keyboard.press('Escape')
  await focused(page, opener(page))
  assert.match(page.url(), /\?recherches=oui$/)
  assert.equal(await field.inputValue(), 'Un début de question')
  await page.keyboard.press('Enter')
  await focused(page, list(page))
}

/** The figures are those of the server, and somebody in two branches counts once. */
async function filtered(page) {
  const { people } = await read(page)
  const about = {
    Parents: ({ gaps }) => [...(gaps.absent ?? []), ...(gaps.lead ?? [])].some((one) => ['father', 'mother'].includes(one)),
    Preuves: ({ gaps, counts }) => gaps.unproved?.length || counts.facts,
  }
  const box = list(page).getByRole('checkbox', { name: 'Rien de noté' })
  for (const [name, has] of Object.entries(about)) {
    await filter(page, name).click()
    assert.equal(await filter(page, name).getAttribute('aria-pressed'), 'true')
    const those = people.filter((one) => one.generation > 1 && has(one))
    assert.ok((await status(page)).startsWith(`${those.length} ancêtres avec ce filtre.`), await status(page))
    await box.check()
    assert.ok((await status(page)).startsWith(`${those.filter((one) => !one.noted).length} ancêtres avec ce filtre.`))
    await box.uncheck()
  }
  await filter(page, 'Tout').click()
  assert.equal(await status(page), '')
  await box.check()
  await branch(page, 'grand-mère maternelle').locator('summary').click()
  await rows(page, 'grand-mère maternelle').first().waitFor()
  assert.equal(await rows(page, 'grand-mère maternelle').getByRole('button', { name: TOME }).count(), 0)
  await box.uncheck()
}

/** Thirty, then the others: the keys go to the first that comes. */
async function everybody(page) {
  const kin = 'grand-père paternel'
  const { people } = await read(page)
  const those = people.filter((one) => one.branches.includes(0))
  await branch(page, kin).locator('summary').click()
  await rows(page, kin).first().waitFor()
  assert.equal(await rows(page, kin).count(), 30)
  await branch(page, kin).getByRole('button', { name: `Voir ${those.length - 30}\u00a0autres` }).focus()
  await page.keyboard.press('Enter')
  await focused(page, rows(page, kin).nth(30).getByRole('button'))
  assert.equal(await rows(page, kin).count(), those.length)
}

/** What says nobody: a site that did not answer is not without a result, and a question
 * leads to its line in the searches. */
async function nobody(page, address) {
  await page.goto(address + PATH)
  const apart = list(page).locator('details.branch', { hasText: 'Sans personne associée' })
  await apart.locator('summary').click()
  const line = (said) => apart.getByRole('listitem').filter({ hasText: said })
  assert.match(plain(await line('Archives de Vestland').innerText()), /le site n’a pas répondu : à refaire$/)
  assert.match(plain(await line('Tables de Sainte-Orline').innerText()), /· sans résultat$/)
  await apart.getByRole('button', { name: MARRIAGE }).focus()
  await page.keyboard.press('Enter')
  const there = searches(page).getByRole('listitem').filter({ hasText: MARRIAGE })
  await focused(page, there)
  await page.keyboard.press('Tab')
  await focused(page, there.getByRole('button', { name: /^Reprendre/ }))
}

/** The one at the centre has a line, in no branch; whoever may be alive has no death to
 * look for, and can be searched for the rest. */
async function followsTheCentre(page, address) {
  await page.goto(`${address}/?centre=${FATHER}&recherches=inconnu`)
  const { ancestors, people } = await read(page, `?centre=${FATHER}`)
  await list(page).getByText(new RegExp(`${ancestors}\\sancêtres connus de Donatien\\.$`)).waitFor()
  assert.equal(people[0].id, FATHER)
  const own = list(page).locator('.own').getByRole('button')
  assert.match(plain(await own.innerText()), /^Donatien Valombre .*présumé vivant$/)
  await own.click()
  await missing(page).getByText('Rien de noté.').waitFor()
  assert.doesNotMatch(await missing(page).innerText(), /[Dd]écès/)
  await page.getByRole('button', { name: 'Chercher', exact: true }).waitFor()
  await page.getByRole('dialog').getByRole('button', { name: 'Fermer' }).click()
  await focused(page, own)
}

/** From the card: the list knows it on the way back, and the searches are one step away. */
async function searched(page, address) {
  await page.goto(address + PATH)
  await branch(page, 'grand-mère maternelle').locator('summary').click()
  const row = rows(page, 'grand-mère maternelle').getByRole('button', { name: 'Baltasar Vinhedal' })
  assert.match(plain(await row.innerText()), /rien de noté$/)
  await row.click()
  await page.getByRole('button', { name: 'Chercher', exact: true }).click()
  await missing(page).getByText('dans la liste').waitFor()
  await missing(page).getByText('Rien de noté.').waitFor()
  await page.keyboard.press('Escape')
  await row.getByText(/rien de noté, 1\srecherche prévue$/).waitFor()
  await row.click()
  await page.getByRole('button', { name: 'Chercher', exact: true }).click()
  await page.getByRole('button', { name: 'Voir les recherches' }).click()
  await searches(page).waitFor()
  assert.match(page.url(), /\?recherches=oui$/)
  // Already there: refused by the server, and noted by the browser.
  page.errors.length = 0
}

/** The server does not answer: said, and asked for again. */
async function lost(page, address) {
  await page.route(ALL, (route) => route.abort())
  await page.goto(address + PATH)
  await list(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  await page.unroute(ALL)
  await list(page).getByRole('button', { name: 'Réessayer' }).click()
  await branch(page, 'grand-père paternel').waitFor()
  assert.equal(await list(page).getByRole('alert').count(), 0)

  // Lost while somebody is open: it is seen from the middle of the list, and the keys stay.
  await branch(page, 'grand-père paternel').locator('summary').click()
  const far = rows(page, 'grand-père paternel').nth(20).getByRole('button')
  await far.click()
  await missing(page).waitFor()
  await page.route(ALL, (route) => route.abort())
  await page.goBack()
  const again = list(page).getByRole('button', { name: 'Réessayer' })
  await again.waitFor()
  const box = await again.boundingBox()
  assert.ok(box.y > 0 && box.y < page.viewportSize().height, `out of sight: ${box.y}`)
  await page.unroute(ALL)
  await again.focus()
  await page.keyboard.press('Enter')
  await again.waitFor({ state: 'detached' })
  assert.notEqual(await page.evaluate(() => document.activeElement.tagName), 'BODY')

  const one = '**/api/gaps/person*'
  await page.route(one, (route) => route.abort())
  await page.goto(`${address}/?personne=I0041`)
  await missing(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  await page.getByRole('heading', { name: 'Sa vie' }).waitFor()
  await page.unroute(one)
  await missing(page).getByRole('button', { name: 'Réessayer' }).click()
  await missing(page).getByText('Mère inconnue').waitFor()
  page.errors.length = 0
}

/** Somebody came in the tree since the fan did: it is asked for again, once. */
async function grown(page, address) {
  let asked = 0
  await page.route('**/api/ancestry*', async (route) => {
    const response = await route.fetch()
    const found = await response.json()
    if (!asked++) found.people = found.people.map((one, i) => (i === 1 ? { ...one, id: 'I9999' } : one))
    await route.fulfill({ response, json: found })
  })
  await page.goto(address + PATH)
  await branch(page, 'grand-père paternel').locator('summary').click()
  await rows(page, 'grand-père paternel').first().getByRole('button', { name: /^Donatien Valombre/ }).waitFor()
  await page.waitForLoadState('networkidle')
  assert.equal(asked, 2)
  await page.unroute('**/api/ancestry*')
}

async function empty(page, address) {
  const nothing = { counts: {}, noted: false, tries: [], waiting: [], searches: [] }
  const answers = (json) => page.route(ALL, (route) => route.fulfill({ json }))
  await answers({ centre: 'I0000', ancestors: 282, people: [], nobody: nothing })
  await page.goto(address + PATH)
  await list(page).getByText(/^Rien ne manque à vos 282\sancêtres connus\.$/).waitFor()
  assert.equal(await list(page).locator('details.branch').count(), 0)
  await page.route('**/api/ancestry*', (route) => route.fulfill({ json: { you: null, people: [], choices: [] } }))
  await answers({ centre: null, ancestors: 0, people: [], nobody: nothing })
  await page.goto(address + PATH)
  await list(page).getByText(/^Personne n’est au centre de l’éventail/).waitFor()
  for (const path of [ALL, '**/api/ancestry*']) await page.unroute(path)
}

/** Long or hostile texts are cut nowhere, and shown as they are. */
async function onPhone(page, address) {
  const long = '<img src=x onerror=alert(1)> '.repeat(8) + 'https://demo.invalid/'.padEnd(200, 'a')
  const at = '2027-01-02T03:04:05Z'
  const register = 'https://demo.invalid/registre?cote=7&vue=3'
  const traces = {
    counts: { searched: 1234, unanswered: 2, waiting: 3, searches: 7 },
    noted: true,
    tries: Array.from({ length: 200 }, (_, i) => ({ at, place: long, sought: long, answered: i % 2 })),
    waiting: [
      { id: 1, at, kind: 'acte', why: '', said: long, address: long },
      { id: 2, at, kind: 'acte', why: 'refus', said: '4 E 7, vue 3', address: register },
      { id: 3, at, kind: 'acte', why: 'morceaux', said: '4 E 8, vue 5', address: register },
    ],
    searches: Array.from({ length: 7 }, (_, id) => ({ id, at, question: long, state: 'finie', started: 1, report: long, ended: at })),
  }
  const change = (path, how) =>
    page.route(path, async (route) => {
      const response = await route.fetch()
      await route.fulfill({ response, json: how(await response.json()) })
    })
  await change(ALL, (found) => ({ ...found, nobody: traces }))
  await change('**/api/gaps/person*', (found) => ({ ...found, ...traces }))
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: width === 320 ? 568 : 844 })
    await page.goto(`${address}/?recherches=oui`)
    await opener(page).tap()
    await branch(page, 'grand-père maternel').locator('summary').tap()
    await rows(page, 'grand-père maternel').first().waitFor()
    await list(page).locator('details.branch').last().locator('> summary').tap()
    await list(page).getByText('<img src=x', { exact: false }).first().waitFor()
    // What a site did not give, with the very page to open.
    for (const said of ['Ce site refuse les robots : page à ouvrir vous-même', 'Registre consultable, image entière indisponible']) {
      const task = list(page).getByRole('listitem').filter({ hasText: said })
      assert.equal(await task.getByRole('link').getAttribute('href'), register)
    }
    await fits(page, width)
    assert.ok(await list(page).evaluate((one) => one.scrollWidth <= one.clientWidth), `it moves sideways at ${width}`)

    await rows(page, 'grand-père maternel').nth(4).getByRole('button').tap()
    await missing(page).getByRole('button', { name: /^Voir 195\sautres$/ }).tap()
    await missing(page).getByText(/^et 1\s036\sautres\.$/).waitFor()
    await fits(page, width)
    await page.getByRole('dialog').getByRole('button', { name: 'Fermer' }).tap()
    await list(page).getByRole('button', { name: 'Revenir' }).tap()
    await focused(page, opener(page))
  }
  // An answer may still be on its way.
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  assert.deepEqual(page.errors, [])
  await page.close()
}

/** Thousands of lines, on a phone: the server apart, it is there at once. */
async function large(open, PHONE) {
  const tree = invent()
  const page = await open({ ...PHONE, reducedMotion: 'reduce' }, tree)
  const people = tree.people.map(({ id }, i) => ({
    id,
    generation: i ? 2 : 1,
    branches: i ? [i % 4, (i + 1) % 4].slice(0, i % 9 ? 1 : 2) : [],
    living: false,
    gaps: { absent: ['father'], unplaced: ['birth'] },
    counts: { facts: 3 },
    noted: false,
  }))
  const nobody = { counts: {}, noted: false, tries: [], waiting: [], searches: [] }
  await page.route(ALL, (route) => route.fulfill({ json: { centre: 'I0', ancestors: people.length - 1, people, nobody } }))
  await page.getByRole('banner').getByRole('button', { name: 'Recherches', exact: true }).tap()
  await opener(page).waitFor()
  const spent = await page.evaluate(async () => {
    const shown = (selector) =>
      new Promise((done) => {
        const look = () => (document.querySelector(selector) ? requestAnimationFrame(() => done()) : requestAnimationFrame(look))
        look()
      })
    const start = performance.now()
    document.querySelector('.unknown').click()
    await shown('details.branch')
    return performance.now() - start
  })
  console.log(`the list of ${people.length} ancestors: ${Math.round(spent)} ms`)
  await list(page).getByText(/sont dans plusieurs branches, et ne comptent qu’une fois\.$/).waitFor()
  await branch(page, 'grand-père paternel').locator('summary').tap()
  await branch(page, 'grand-père paternel').getByRole('button', { name: /^Voir 200\sautres sur/ }).tap()
  assert.equal(await rows(page, 'grand-père paternel').count(), 230)
  assert.deepEqual(page.errors, [])
  await page.close()
}

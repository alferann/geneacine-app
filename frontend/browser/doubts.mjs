/**
 * Where to search first, on the invented family: its heaviest doubtful link is between
 * the miller (I0007) and his father. Nobody of its doubtful links is alive.
 */
import assert from 'node:assert/strict'
import { conceal } from './research.mjs'

const MILLER = 'I0007'
const FIRST = 'Le père de Barnabé Valombre (1901 – 1958) : Léonard de Valombre, sans source'
const QUESTION = 'Prouver que son père est Léonard de Valombre : ce lien est sans source'
const WEIGHT = '105 ancêtres derrière, dont 1 relié dès la preuve'

const plain = (said) => said.replaceAll('\u00a0', ' ').replace(/\s+/g, ' ').trim()
const proofs = (page) => page.getByRole('button', { name: 'Preuves' })
const opener = (page) => page.getByRole('button', { name: 'Où chercher d’abord ?' })
const list = (page) => page.getByRole('dialog', { name: 'Où chercher d’abord ?' })
const rows = (page) => list(page).getByRole('listitem')
const search = (row) => row.getByRole('button', { name: /^Chercher : / })
const see = (row) => row.getByRole('button', { name: /^Voir les recherches : / })
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const read = (page) => page.evaluate(async () => (await fetch('/api/research')).json())
const texts = async (page) => (await rows(page).locator('.link').allTextContents()).map(plain)

export async function checkDoubts(open, address, { COMPUTER, PHONE }) {
  const page = await open({ ...COMPUTER, reducedMotion: 'reduce' })
  await shown(page)
  await searched(page, address)
  await unknown(page, address)
  await refused(page, address)
  await fromElsewhere(page, address)
  await besidePanels(page, address)
  assert.deepEqual(page.errors, [])
  await page.close()
  await onPhone(await open({ ...PHONE, reducedMotion: 'reduce' }), address)
  await atItsWorst(await open({ ...COMPUTER, reducedMotion: 'reduce' }), address)
}

/** The keyboard: the list, then the link in the fan, even where it was not drawn. */
async function shown(page) {
  assert.equal(await opener(page).count(), 0)
  await proofs(page).click()
  await opener(page).focus()
  await page.keyboard.press('Enter')
  await focused(page, list(page))
  const all = await texts(page)
  assert.equal(all.length, 5)
  assert.equal(all[0], `${FIRST} ${WEIGHT}`)
  await list(page).getByText('Les liens douteux qui vous coupent du plus d’ancêtres.').waitFor()
  const weights = all.map((one) => Number(one.match(/(\d+) ancêtres? derrière/)[1]))
  assert.deepEqual(weights, weights.toSorted((a, b) => b - a))
  await page.keyboard.press('Escape')
  await focused(page, opener(page))
  assert.equal(await list(page).count(), 0)

  await page.getByRole('button', { name: '14 génération' }).click()
  await page.getByText('3', { exact: true }).click()
  await page.getByRole('button', { name: '3 générations' }).waitFor()
  await opener(page).click()
  assert.deepEqual(await texts(page), all)
  // To close it, then the first link.
  await page.keyboard.press('Tab')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  const panel = page.getByRole('dialog', { name: 'Barnabé Valombre' })
  await focused(page, panel)
  assert.match(page.url(), new RegExp(`personne=${MILLER}$`))
  await page.getByRole('button', { name: '5 générations' }).waitFor()
  assert.equal(await list(page).count(), 0)
  const tip = page.locator('.tip')
  await page.keyboard.press('Escape')
  await focused(page, page.locator('canvas'))
  await tip.getByText('Le lien entre Barnabé Valombre et son père Léonard de Valombre est sans source.').waitFor()
  assert.match(await page.locator('p[aria-live]').textContent(), /^Léonard de Valombre, /)
  // It was put beside the panel, not under it.
  const { x, width } = await tip.boundingBox()
  assert.ok(x > 0 && x + width < 1600 - 576, `the link is at ${x}`)

  // The fan stays usable beside the panel. Choosing the same child twice must
  // return the keys to that panel even without a second load.
  for (let i = 0; i < 2; i++) {
    await opener(page).click()
    await rows(page).first().locator('.link').focus()
    await page.keyboard.press('Enter')
    await focused(page, panel)
  }
  await page.keyboard.press('Escape')
  await focused(page, page.locator('canvas'))

  await opener(page).click()
  await page.mouse.click(300, 300)
  await list(page).waitFor({ state: 'detached' })
  await page.goto(page.url().replace(/\?.*/, ''))
}

/** Added once, about the child; then the line leads to it, whatever became of it. */
async function searched(page, address) {
  await proofs(page).click()
  await opener(page).click()
  const first = rows(page).first()
  await search(first).focus()
  const posting = page.waitForRequest((request) => request.method() === 'POST' && request.url().endsWith('/api/research'))
  await page.keyboard.press('Enter')
  assert.deepEqual((await posting).postDataJSON(), { question: QUESTION, person: MILLER, other: 'I0015' })
  await first.getByRole('status').getByText('Ajoutée à la fin de vos recherches. Les recherches sont à l’arrêt.').waitFor()
  await focused(page, see(first))
  const { queue } = await read(page)
  const added = queue.at(-1)
  assert.deepEqual([added.question, added.person.id], [QUESTION, MILLER])
  await page.keyboard.press('Enter')
  const searches = page.getByRole('dialog', { name: 'Recherches', exact: true })
  await focused(page, searches)
  await searches.getByText(QUESTION, { exact: true }).waitFor()

  // The searches stay open beside the fan: it leads there all the same.
  await opener(page).click()
  await first.getByText('Déjà dans vos recherches.').waitFor()
  await see(first).click()
  await focused(page, searches)
  await searches.getByRole('button', { name: `Retirer : ${QUESTION}` }).click()
  await searches.getByRole('status').getByText(/^Retirée/).waitFor()
  await opener(page).click()
  await first.getByText('Recherche mise de côté.').waitFor()
  await see(first).waitFor()
  assert.equal(await rows(page).getByRole('button', { name: /^Chercher : / }).count(), 4)
  await page.goto(address)
}

/** The searches could not be loaded: the server knows what was asked already. */
async function unknown(page, address) {
  await page.route('**/api/research', (route) => (route.request().method() === 'GET' ? route.abort() : route.continue()))
  await page.goto(address)
  await proofs(page).click()
  await opener(page).click()
  const first = rows(page).first()
  await search(first).click()
  await first.getByText('Cette recherche est déjà dans la liste.').waitFor()
  await see(first).waitFor()
  await page.unroute('**/api/research')
  page.errors.length = 0
}

/** Somebody confidential stays in the list, and is not looked for. */
async function refused(page, address) {
  const { you } = await page.evaluate(async () => (await fetch('/api/ancestry')).json())
  conceal(you)
  await page.route('**/api/ancestry', async (route) => {
    const response = await route.fetch()
    const tree = await response.json()
    tree.people[0].father.proof = 'recit'
    await route.fulfill({ response, json: tree })
  })
  await page.goto(address)
  await proofs(page).click()
  await opener(page).click()
  const first = rows(page).first()
  assert.match(await first.innerText(), /^Le père de Camille .+, lien connu par un récit/)
  const before = (await read(page)).queue.length
  await search(first).click()
  await first.getByText('Cette recherche parle d’une personne ou d’une famille confidentielle : elle ne peut pas partir.').waitFor()
  await focused(page, search(first))
  assert.equal((await read(page)).queue.length, before)
  conceal(you, false)
  await page.unroute('**/api/ancestry')
  page.errors.length = 0
}

async function fromElsewhere(page, address) {
  await page.goto(`${address}/?centre=${MILLER}`)
  await proofs(page).click()
  await opener(page).click()
  await list(page).getByText('Les liens douteux qui coupent Barnabé du plus d’ancêtres.').waitFor()
  assert.equal((await texts(page))[0], `${FIRST} ${WEIGHT}`)
  // Nothing doubtful is behind him.
  await page.goto(`${address}/?centre=I0041`)
  await proofs(page).click()
  await page.locator('.legend').waitFor()
  assert.equal(await opener(page).count(), 0)
}

/** A low screen, two at once while the server is slow, and the keys that come back. */
async function atItsWorst(page, address) {
  await page.setViewportSize({ width: 844, height: 390 })
  await page.goto(address)
  await proofs(page).click()
  await opener(page).click()
  const { height } = await list(page).boundingBox()
  assert.ok(height > 300, `the list is ${height} high`)

  // Going back up, what has the keys is never under the title.
  for (let i = 0; i < 11; i++) await page.keyboard.press('Tab')
  for (let i = 0; i < 9; i++) {
    await page.keyboard.press('Shift+Tab')
    const under = await page.evaluate(() => {
      const { x, y } = document.activeElement.getBoundingClientRect()
      return document.elementFromPoint(x + 20, y + 4)?.closest('.top') !== null
    })
    assert.ok(!under, `the button ${i} is under the title`)
  }
  await page.keyboard.press('Control+k')
  await page.locator('dialog').waitFor()
  await page.keyboard.press('Escape')
  await page.locator('dialog').waitFor({ state: 'detached' })
  assert.ok(await list(page).evaluate((one) => one.contains(document.activeElement)))

  await page.route('**/api/research', async (route) => {
    if (route.request().method() === 'POST') await new Promise((done) => setTimeout(done, 400))
    await route.continue()
  })
  for (const at of [3, 4]) await search(rows(page).nth(at)).click()
  await rows(page).nth(3).getByText('Ajout…').waitFor()
  for (const at of [3, 4]) await rows(page).nth(at).getByText(/^Ajoutée à la fin/).waitFor()
  assert.deepEqual(page.errors, [])
  await page.close()
}

/** With each panel that can be open: all of the list is in reach, and Back returns to the panel. */
async function besidePanels(page, address) {
  await page.setViewportSize({ width: 1280, height: 720 })
  for (const [path, name] of [
    ['recherches=oui', 'Recherches'],
    ['nouveautes=oui', 'Quoi de neuf'],
    [`personne=${MILLER}`, 'Barnabé Valombre'],
  ]) {
    await page.goto(`${address}/?${path}`)
    const panel = page.getByRole('dialog', { name, exact: true })
    await panel.waitFor()
    await proofs(page).click()
    await opener(page).click()
    const hidden = await list(page).evaluate((one) =>
      [...one.querySelectorAll('button')]
        .filter((button) => {
          button.scrollIntoView({ block: 'nearest' })
          const { x, y, width, height } = button.getBoundingClientRect()
          return !button.contains(document.elementFromPoint(x + width / 2, y + height / 2))
        })
        .map((button) => button.textContent),
    )
    assert.deepEqual(hidden, [], `beside ${name}`)
    // Only the list closes, then only what was opened from it.
    await page.keyboard.press('Escape')
    await focused(page, opener(page))
    await panel.waitFor()
    await opener(page).click()
    await rows(page).nth(2).locator('.link').click()
    await page.getByRole('dialog', { name: 'Sigurd Vaudoré' }).waitFor()
    await page.goBack()
    await focused(page, panel)
  }

  // The searches are on: nothing says that they are stopped.
  await page.evaluate(() => fetch('/api/research/pace?running=true&start=1&end=6&most=2', { method: 'PUT' }))
  await page.goto(address)
  await proofs(page).click()
  await opener(page).click()
  await search(rows(page).nth(2)).click()
  const said = rows(page).nth(2).getByRole('status')
  await said.getByText('Ajoutée à la fin de vos recherches.').waitFor()
  assert.equal(plain(await said.textContent()), 'Ajoutée à la fin de vos recherches.')
}

async function onPhone(page, address) {
  for (const [width, height] of [[390, 844], [320, 568]]) {
    await page.setViewportSize({ width, height })
    await page.goto(address)
    await proofs(page).tap()
    await opener(page).tap()
    await search(rows(page).nth(1)).waitFor()
    const bad = await list(page).evaluate((one) => {
      const { left, top, right, bottom } = one.getBoundingClientRect()
      const small = [...one.querySelectorAll('button')].filter((button) => button.offsetHeight < 44 || button.offsetWidth < 44)
      const out = left < 0 || top < 0 || right > innerWidth || bottom > innerHeight || one.scrollWidth > one.clientWidth
      return [out && 'the list', ...small.map((button) => button.textContent)].filter(Boolean)
    })
    assert.deepEqual(bad, [], `at ${width}`)
    const last = rows(page).last()
    await search(last).scrollIntoViewIfNeeded()
    await last.locator('.link').tap()
    await page.getByRole('dialog').getByRole('heading', { level: 2 }).waitFor()
    await page.getByRole('dialog').getByRole('button', { name: 'Fermer' }).tap()
    await focused(page, page.locator('canvas'))
    const tip = await page.locator('.tip').boundingBox()
    assert.ok(tip.x >= 0 && tip.x + tip.width <= width && tip.y >= 0 && tip.y < height, `the link is out of sight at ${width}`)
  }
  assert.deepEqual(page.errors, [])
  await page.close()
}

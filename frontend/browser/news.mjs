/**
 * The sheet of what is new, on what two invented searches found (demo/add_research.py).
 * All that it cancels is put back.
 */
import assert from 'node:assert/strict'

const FIRMIN = /^Annuler : Firmin Tisserel/
const ANSELME = /^Annuler : Anselme Tisserel/
const BACK = /^Rétablir : /

export async function checkNews(open, address, { COMPUTER, PHONE }) {
  const page = await open({ ...COMPUTER, reducedMotion: 'reduce' })
  await opensByItself(page)
  const before = await tree(page)
  await shines(page)
  await oneQuestion(page)
  await oneStepAtATime(page)
  await networkLost(page)
  await oneAddition(page)
  await wholeSearch(page)
  await beforeAnythingGoes(page)
  await overPlace(page, address)
  assert.deepEqual(await tree(page), before, 'the tree did not come back as it was')
  const phone = await open({ ...PHONE, reducedMotion: 'reduce' })
  await onPhone(phone, address)
  await headers(phone, address)
  await seen(page, phone, address)
}

const sheet = (page) => page.getByRole('dialog', { name: 'Quoi de neuf' })
const asking = (page) => page.getByRole('dialog', { name: /^(Annuler|Rétablir).*\?$/ })
const opener = (page) => page.getByRole('banner').getByRole('button', { name: 'Quoi de neuf' })
const button = (page, name) => page.locator('.panel').getByRole('button', { name })
/** The whole sheet: the question has its own. */
const later = (page) => page.locator('.panel').getByRole('button', { name: 'Plus tard', exact: true })
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const gone = (one) => one.waitFor({ state: 'detached' })
const onTheFan = (page) => page.waitForFunction(() => document.activeElement?.closest('main') && !document.querySelector('.panel'))

const tree = (page) => page.evaluate(async () => (await fetch('/api/ancestry')).json())

const legend = (page) => page.locator('.legend strong')
/** How many ancestors the fan shows, whatever the server knows. */
const shown = async (page) => Number((await legend(page).innerText()).match(/sur (\d+)/)[1])
const shows = (page, number) => legend(page).getByText(new RegExp(`sur ${number}$`)).waitFor()

async function opensByItself(page) {
  await focused(page, sheet(page))
  assert.match(page.url(), /\?nouveautes=oui$/)
  const said = (await sheet(page).innerText()).replaceAll('\u00a0', ' ')
  assert.match(said, /3 ancêtres, 7 actes, 1 correction, .*3 recherches sans résultat/)
  // What waits for the user, then the ancestors, then the rest.
  const titles = await sheet(page).getByRole('heading', { level: 3 }).allInnerTexts()
  assert.deepEqual(
    titles.map((one) => one.replace(/\s*\d+$/, '')),
    ['Une question pour vous', 'Vous attend', 'Ancêtres trouvés', 'Corrections', 'Mieux prouvé', 'Dans la famille', 'Dans leur vie', 'Documents', 'Pistes'],
  )
  assert.match(said, /Firmin Tisserel\s+prouvé\s+père de Donatien Tisserel · né v\. 1812/)
  assert.match(said, /date : 1854 \(estimé\) → 3 mai 1853/)
  await sheet(page).getByText('Recherches sans résultat', { exact: false }).last().click()
  await sheet(page).getByText('Le site n’a pas répondu : à refaire.').waitFor()
}

/** Only the one to ask now, with its answers: the others are not even counted. */
async function oneQuestion(page) {
  const { waiting } = await page.evaluate(async () => (await fetch('/api/news')).json())
  const more = [901, 902].map((id) => ({ ...waiting[0], id, kind: 'question', said: 'Une autre question' }))
  await page.route('**/api/news', async (route) => {
    const response = await route.fetch()
    const news = await response.json()
    await route.fulfill({ response, json: { ...news, waiting: [...news.waiting, ...more] } })
  })
  await page.reload()
  const card = sheet(page).getByRole('region', { name: 'Une question pour vous' })
  await card.getByText('Honorine').waitFor()
  for (const name of ['Répondre', 'Je ne sais pas', 'Plus tard']) await card.getByRole('button', { name }).waitFor()
  assert.equal(await sheet(page).getByText('Une autre question').count(), 0)
  assert.equal(await sheet(page).locator('.waiting li').count(), 1)
  // An old sheet keeps the ones of its time, without a way to answer them.
  const old = await page.evaluate(async () => (await fetch('/api/news')).json())
  await page.route('**/api/news?sheet=5', (route) =>
    route.fulfill({ json: { ...old, seen: old.since, mark: null, waiting: more.map((one) => ({ ...one, done: 1 })) } }))
  await page.goto(page.url().replace('nouveautes=oui', 'nouveautes=5'))
  await sheet(page).getByText('Vous attendait').waitFor()
  assert.equal(await sheet(page).getByText('Une autre question').count(), 2)
  assert.equal(await card.count(), 0)
  await page.unroute('**/api/news?sheet=5')
  // The question cannot be read: it is said, the rest is there.
  await page.route('**/api/research', (route) => route.abort())
  await page.goto(page.url().replace('nouveautes=5', 'nouveautes=oui'))
  await sheet(page).getByText('elle n’a pas pu être lue').waitFor()
  await sheet(page).getByText('Ancêtres trouvés').waitFor()
  await page.unroute('**/api/research')
  await button(page, 'Réessayer').click()
  await card.waitFor()
  // One may still be on its way.
  await page.unrouteAll({ behavior: 'wait' })
  page.errors.length = 0
  await page.reload()
  await focused(page, sheet(page))
}

/** How many times the light of what is new is drawn while `act` runs. */
async function light(page, act) {
  await page.evaluate(() => {
    const { stroke } = CanvasRenderingContext2D.prototype
    window.lights = 0
    window.stopLights = () => (CanvasRenderingContext2D.prototype.stroke = stroke)
    CanvasRenderingContext2D.prototype.stroke = function (...path) {
      if (String(this.strokeStyle).startsWith('rgba(255, 249, 226')) window.lights++
      return stroke.apply(this, path)
    }
  })
  await act()
  return page.evaluate(() => (window.stopLights(), window.lights))
}

/** Until it was drawn that many times, however slow the machine is. */
const drawn = (page, times) => page.waitForFunction((least) => window.lights >= least, times)

const redraw = (page) => async () => {
  await page.getByRole('button', { name: 'Agrandir' }).click()
  await page.waitForTimeout(150)
  await page.getByRole('button', { name: 'Voir tout l’éventail' }).click()
  await page.waitForTimeout(150)
}

/** Still for who asked for less motion; three breaths for the others. */
async function shines(page) {
  await light(page, async () => {
    await redraw(page)()
    await drawn(page, 1)
  })
  // The portraits come one by one, and draw the fan again. Three breaths are longer.
  let moves = 1
  for (let i = 0; moves && i < 10; i++) moves = await light(page, () => page.waitForTimeout(400))
  assert.equal(moves, 0, 'it moves')
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await light(page, () => drawn(page, 24))
  await page.emulateMedia({ reducedMotion: 'reduce' })
}

/** Escape and Back, wherever the focus is, and the keyboard alone. */
async function oneStepAtATime(page) {
  const name = sheet(page).getByRole('button', { name: 'Eulalie Brisevent', exact: true })
  await name.focus()
  await page.keyboard.press('Enter')
  const person = page.getByRole('dialog', { name: /^Eulalie Brisevent/ })
  await focused(page, person)
  assert.equal(await sheet(page).count(), 0, 'the sheet is still read behind somebody')
  await page.evaluate(() => document.activeElement.blur())
  await page.keyboard.press('Escape')
  await focused(page, name)
  await page.keyboard.press('Enter')
  await focused(page, person)
  await page.goBack()
  await focused(page, name)

  const picture = sheet(page).getByRole('button', { name: /^Voir le document/ }).first()
  await picture.focus()
  await page.keyboard.press('Enter')
  await page.waitForURL(/document=O/)
  await page.keyboard.press('Escape')
  await focused(page, picture)

  const undo = button(page, FIRMIN)
  await undo.focus()
  await page.keyboard.press('Enter')
  await focused(page, asking(page))
  await page.goBack()
  await focused(page, undo)
  await page.keyboard.press('Enter')
  await focused(page, asking(page))
  await page.evaluate(() => document.activeElement.blur())
  await page.keyboard.press('Escape')
  await focused(page, undo)
  await page.keyboard.press('Escape')
  await onTheFan(page)
  assert.doesNotMatch(page.url(), /nouveautes/)
  await opener(page).click()
  await focused(page, sheet(page))
  await page.goBack()
  await onTheFan(page)
  await opener(page).click()
  await focused(page, sheet(page))
  assert.deepEqual(page.errors, [])
}

/** The refusal is on the screen, wherever the sheet was moved. */
const said = (page) =>
  page.waitForFunction(() => {
    const one = document.querySelector('.panel [role=alert]')
    if (!one?.textContent.includes('Le serveur ne répond pas.')) return false
    const { top, bottom } = one.getBoundingClientRect()
    return top >= 0 && bottom <= innerHeight
  })

async function networkLost(page) {
  const lost = '**/api/news/**'
  await page.route(lost, (route) => route.abort())
  await button(page, 'Vu').click()
  await said(page)
  // At the bottom of the sheet too, where « Vu » is on the screen and its beginning is not.
  const task = sheet(page).locator('.waiting').getByRole('button', { name: /^C’est réglé/ })
  await task.click()
  await said(page)
  await sheet(page).evaluate((one) => one.scrollTo(0, one.scrollHeight))
  await said(page)
  await button(page, FIRMIN).click()
  await asking(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  await page.unroute(lost)
  await button(page, 'Réessayer').click()
  await asking(page).getByText('Ce qui repose dessus, et part aussi').waitFor()
  await button(page, 'Ne rien changer').click()
  await focused(page, button(page, FIRMIN))
  page.errors.length = 0
}

const portrait = (page, person, method) =>
  page.evaluate(
    async ([id, how]) => {
      const frame = how === 'PUT' ? '&document=O0000&x1=11.3&y1=11&x2=88.7&y2=69' : ''
      return (await fetch(`/api/portrait?person=${id}${frame}`, { method: how })).ok
    },
    [person, method],
  )

/** One find, with what rests on it, while something else is written at the same time. */
async function oneAddition(page) {
  const proofs = page.getByRole('button', { name: 'Preuves' })
  await proofs.click()
  const all = await shown(page)
  const people = (await tree(page)).people
  const { id } = people.find((one) => one.given === 'Firmin' && one.surname === 'Tisserel' && one.years === 'né v. 1812')
  const also = () => asking(page).locator('.also li').allInnerTexts()
  await button(page, FIRMIN).click()
  await button(page, 'Tout annuler').waitFor()
  assert.deepEqual(await also(), ['Anselme Tisserel'])
  assert.ok(await portrait(page, id, 'PUT'))
  await button(page, 'Tout annuler').click()
  await asking(page).getByRole('alert').getByText('L’arbre a changé entre-temps').waitFor()
  await asking(page).getByText('le portrait de Firmin Tisserel, choisi par vous').waitFor()
  assert.equal((await tree(page)).people.length, people.length, 'something went all the same')
  // The browser itself notes the refusal.
  page.errors.length = 0
  await button(page, 'Tout annuler').click()

  // It stays in the sheet, and comes back from there.
  const back = sheet(page).getByRole('button', { name: /^Rétablir : Firmin Tisserel/ })
  await focused(page, back)
  assert.equal((await tree(page)).people.length, people.length - 2)
  await shows(page, all - 2)
  await back.click()
  await button(page, 'Rétablir').click()
  await button(page, FIRMIN).waitFor()
  await shows(page, all)
  assert.ok(await portrait(page, id, 'DELETE'))
  assert.equal(await sheet(page).getByRole('button', { name: BACK }).count(), 0)
  await closedBeforeTheAnswer(page, all)
  await proofs.click()
}

/** What is confirmed is done, and nothing opens again behind the user. */
async function closedBeforeTheAnswer(page, all) {
  let answer
  const free = new Promise((resolve) => (answer = resolve))
  await page.route('**/api/news/undo*', async (route) => {
    if (route.request().method() === 'POST') await free
    await route.continue()
  })
  await button(page, FIRMIN).click()
  await button(page, 'Tout annuler').click()
  await button(page, 'Fermer').click()
  await onTheFan(page)
  answer()
  await shows(page, all - 2)
  assert.equal(await page.locator('.panel').count(), 0, 'it opened again by itself')
  assert.doesNotMatch(page.url(), /nouveautes/)
  await page.unroute('**/api/news/undo*')
  await opener(page).click()
  await sheet(page).getByRole('button', { name: /^Rétablir : Firmin Tisserel/ }).click()
  await button(page, 'Rétablir').click()
  await button(page, FIRMIN).waitFor()
  await shows(page, all)
}

/** A whole search; what rests on it comes back after it, never before. */
async function wholeSearch(page) {
  const all = (await tree(page)).people.length
  await button(page, ANSELME).click()
  await button(page, 'Annuler cet ajout').click()
  const anselme = sheet(page).getByRole('button', { name: /^Rétablir : Anselme Tisserel/ })
  await anselme.waitFor()
  const searches = sheet(page).locator('details', { hasText: 'Annuler toute une recherche' })
  await searches.locator('summary').click()
  await searches.getByRole('button', { name: 'Tout annuler' }).last().click()
  await button(page, 'Tout annuler').click()
  await sheet(page).getByRole('button', { name: /^Rétablir : Firmin Tisserel/ }).waitFor()
  assert.equal((await tree(page)).people.length, all - 3)
  // It is still unfolded, and the keys are where they were.
  await focused(page, searches.getByRole('button', { name: /^Rétablir : recherche du/ }))

  await anselme.click()
  await asking(page).getByText('Rétablissez-le d’abord').first().waitFor()
  assert.equal(await button(page, 'Rétablir').count(), 0)
  await button(page, 'Revenir').last().click()
  for (const name of ['Firmin', 'Anselme']) {
    await sheet(page).getByRole('button', { name: new RegExp(`^Rétablir : ${name} Tisserel`) }).click()
    await button(page, 'Rétablir').click()
    await sheet(page).getByRole('button', { name: new RegExp(`^Annuler : ${name} Tisserel`) }).waitFor()
  }
  assert.deepEqual(page.errors, [])
}

/** What the invented searches never do: to replace a parent, to tie two parents to a child,
 * and to leave more than the sheet shows. The server's own words are tried in backend/tests. */
async function beforeAnythingGoes(page) {
  const [mother, father] = ['Eulalie Brisevent', 'Paul Tisserel'].map((name) => {
    const [given, surname] = name.split(' ')
    return { id: 'I9999', sex: 'U', given, call: '', surname, years: '' }
  })
  const url = '**/api/news/undo?*'
  const says = (more) =>
    page.route(url, async (route) => {
      const response = await route.fetch()
      await route.fulfill({ response, json: { ...(await response.json()), ...more } })
    })
  await says({ returns: [{ what: 'father', person: father, people: [mother] }] })
  await button(page, FIRMIN).click()
  await asking(page).getByRole('heading', { name: 'Ce qui reprend sa place' }).waitFor()
  await asking(page).getByText('Paul Tisserel, père d’Eulalie Brisevent').waitFor()
  await button(page, 'Ne rien changer').click()
  await page.unroute(url)

  const { sessions } = await page.evaluate(async () => (await fetch('/api/news')).json())
  await says({ stops: [{ why: 'together', at: null, by: '', type: '', person: mother }], session: sessions[0].id })
  await button(page, FIRMIN).click()
  await asking(page).getByText('Annulez plutôt toute la recherche').waitFor()
  assert.equal(await asking(page).getByRole('button', { name: /^(Tout annuler|Annuler)/ }).count(), 0, 'it can be confirmed all the same')
  await button(page, 'Voir toute la recherche').click()
  await page.getByRole('dialog', { name: 'Annuler cette recherche ?' }).getByText('Impossible pour l’instant').waitFor()
  // In the place of the line that could not go: Back does not come to it again.
  await button(page, 'Revenir').last().click()
  await focused(page, button(page, FIRMIN))
  await page.unroute(url)

  // Another search wrote on it since: it is opened from here, and Back comes here again.
  await page.route('**/api/news/undo?what=a*', async (route) => {
    const response = await route.fetch()
    const stops = [{ why: 'changed', at: null, by: 'search', type: '', person: mother }]
    await route.fulfill({ response, json: { ...(await response.json()), stops, session: null, later: sessions[0].id } })
  })
  await button(page, FIRMIN).click()
  await button(page, /^Voir l’autre recherche/).click()
  await page.getByRole('dialog', { name: 'Annuler cette recherche ?' }).getByRole('button', { name: 'Tout annuler' }).waitFor()
  await button(page, 'Ne rien changer').last().click()
  await button(page, /^Voir l’autre recherche/).waitFor()
  await button(page, 'Revenir').last().click()
  await focused(page, button(page, FIRMIN))
  await page.unroute('**/api/news/undo?what=a*')

  const news = await page.evaluate(async () => (await fetch('/api/news')).json())
  const waiting = Array.from({ length: 40 }, (_, i) => ({ ...news.waiting[0], id: 100 + i }))
  await page.route('**/api/news', (route) => route.fulfill({ json: { ...news, waiting, unsaid: 19 } }))
  await page.reload()
  // They do not push what was found out of the screen.
  await button(page, /^Voir 35\sautres$/).click()
  await focused(page, sheet(page).locator('.waiting li:nth-child(6)').getByRole('button').first())
  await sheet(page).locator('.waiting').getByText(/^et 19\sautres\.$/).waitFor()
  await page.unroute('**/api/news')
  assert.deepEqual(page.errors, [])
}

/** Over a place: each way out gives the place back, and then the list. */
async function overPlace(page, address) {
  await page.goto(`${address}/?vue=liste`)
  await later(page).click()
  const town = page.getByRole('button', { name: /^Valbrume/ })
  await town.click()
  const place = page.getByRole('dialog', { name: 'Valbrume' })
  await focused(page, place)
  for (const leave of [() => button(page, 'Fermer').last().click(), () => page.goBack(), () => page.keyboard.press('Escape')]) {
    await opener(page).click()
    await focused(page, sheet(page))
    await leave()
    await focused(page, place)
    assert.match(page.url(), /\?vue=liste&lieu=P\d+$/)
  }
  await page.keyboard.press('Escape')
  await focused(page, town)
  assert.deepEqual(page.errors, [])
  await page.goto(address)
  await sheet(page).waitFor()
}

/** The buttons of the header, on each view: whole, and none over another. The map has the
 * header of the list, and is too slow to be drawn beside the other parts. */
async function headers(page, address) {
  for (const view of ['', '?vue=documents', '?vue=index', '?vue=liste'])
    for (const width of [390, 360, 320]) {
      await page.setViewportSize({ width, height: 640 })
      await page.goto(`${address}/${view}`)
      await later(page).tap()
      await gone(page.locator('.panel'))
      await fits(page, `the header of ${view}`)
      const over = await page.evaluate(() => {
        const all = [...document.querySelectorAll('header button')].filter((one) => one.checkVisibility({ visibilityProperty: true }))
        const hidden = all.filter((one) => {
          const { x, y, width, height } = one.getBoundingClientRect()
          return [0.1, 0.5, 0.9].some((part) => !one.contains(document.elementFromPoint(x + width * part, y + height / 2)))
        })
        return hidden.map((one) => one.outerHTML.slice(0, 120))
      })
      assert.deepEqual(over, [], `covered at ${width}, ${view}`)
      await opener(page).waitFor()
    }
}

/** Nothing is cut, and nothing needs to be moved sideways. */
async function fits(page, where) {
  const { width } = page.viewportSize()
  const cut = await page.evaluate((most) => {
    const all = [...document.querySelectorAll('.panel, .panel *, header > *')]
    const out = all.filter((one) => {
      if (!one.checkVisibility({ visibilityProperty: true })) return false
      const { left, right } = one.getBoundingClientRect()
      return left < -0.5 || right > most + 0.5
    })
    return out.map((one) => one.outerHTML.slice(0, 120))
  }, width)
  assert.deepEqual(cut, [], `cut at ${width}, ${where}`)
}

async function onPhone(page, address) {
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: width === 320 ? 568 : 844 })
    await page.goto(address)
    await sheet(page).waitFor()
    for (const summary of await sheet(page).locator('summary').all()) await summary.tap()
    await fits(page, 'the sheet')
    await button(page, FIRMIN).tap()
    await button(page, 'Tout annuler').waitFor()
    await fits(page, 'what goes')
    await page.goBack()
    await later(page).tap()
    await onTheFan(page)
    await fits(page, 'the page')
  }
  // Later is not seen: it still shines, and opens again.
  await light(page, async () => {
    await page.setViewportSize({ width: 390, height: 844 })
    await drawn(page, 1)
  })
  // Not over somebody whom the user came to see.
  await page.goto(`${address}/?personne=I0007`)
  await page.waitForLoadState('networkidle')
  assert.equal(await sheet(page).count(), 0)
  await page.goto(address)
  await sheet(page).waitFor()

  const done = sheet(page).locator('.waiting').getByRole('button', { name: /^C’est réglé/ })
  await done.tap()
  await done.and(page.getByText('Réglé', { exact: true })).waitFor()
  await done.tap()
  await done.and(page.getByText('C’est réglé')).waitFor()
  assert.deepEqual(page.errors, [])
}

/** « Vu » on the computer, and the phone knows it. The sheet can be read again. */
async function seen(page, phone, address) {
  await button(page, 'Vu').click()
  await onTheFan(page)
  await page.waitForLoadState('networkidle')
  let still = 1
  for (let i = 0; still && i < 10; i++) still = await light(page, redraw(page))
  assert.equal(still, 0, 'it still shines')
  await phone.goto(address)
  await phone.locator('canvas').waitFor()
  await phone.waitForLoadState('networkidle')
  assert.equal(await sheet(phone).count(), 0, 'it opens again')
  await opener(phone).tap()
  await sheet(phone).getByText(/^Rien de neuf depuis/).waitFor()
  // What waits for him still does.
  await sheet(phone).getByText('Vous attend').waitFor()

  await button(phone, 'Historique').tap()
  const history = phone.getByRole('dialog', { name: 'Fiches déjà vues' })
  await history.getByRole('button', { name: /3\sancêtres/ }).tap()
  await sheet(phone).getByText('Ancêtres trouvés').waitFor()
  await fits(phone, 'a sheet that was seen')
  await button(phone, FIRMIN).tap()
  await asking(phone).getByText('Ce qui part').waitFor()
  await phone.keyboard.press('Escape')
  await sheet(phone).getByText('Ancêtres trouvés').waitFor()
  await phone.keyboard.press('Escape')
  await history.getByRole('button', { name: /3\sancêtres/ }).waitFor()
  await fits(phone, 'the history')
  await phone.keyboard.press('Escape')
  await sheet(phone).getByText(/^Rien de neuf depuis/).waitFor()
  await phone.keyboard.press('Escape')
  await onTheFan(phone)
  await gone(phone.locator('.panel'))
  await visitedAgain(phone)
  assert.deepEqual([...page.errors, ...phone.errors], [])
}

/** The page stayed open since yesterday, and a search wrote something at night. */
async function visitedAgain(page) {
  const come = () => page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  const night = await page.evaluate(async () => (await fetch('/api/news?sheet=1')).json())
  await page.route('**/api/news', (route) => route.fulfill({ json: { ...night, seen: null, mark: '99-0-0' } }))
  await come()
  await page.waitForTimeout(200)
  assert.equal(await sheet(page).count(), 0, 'it opens again a moment later')
  const proofs = page.getByRole('button', { name: 'Preuves' })
  await proofs.tap()
  const all = await shown(page)
  // At night, half of the family went away.
  const less = await tree(page)
  delete less.people.find((one) => one.id === less.you).father
  await page.route('**/api/ancestry', (route) => route.fulfill({ json: less }))
  await page.evaluate(() => {
    const now = Date.now
    Date.now = () => now() + 8 * 3600_000
  })
  await come()
  await focused(page, sheet(page))
  await page.unroute('**/api/news')
  await later(page).tap()
  await onTheFan(page)
  await legend(page).getByText(new RegExp(`sur ${all}$`)).waitFor({ state: 'detached' })
  assert.ok((await shown(page)) < all)
  await page.unroute('**/api/ancestry')
}

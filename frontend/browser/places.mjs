/**
 * The places of the invented family: ten, of which three without coordinates, one that is
 * only approximate (Ballymorrin) and one that is itself a lead (Rocheguerne).
 */
import assert from 'node:assert/strict'

export async function checkPlaces(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  const page = await open({ ...COMPUTER, ...still })
  await onlyFromHere(page, address)
  await groups(page, address)
  await panel(page, address)
  await wayBack(page, address)
  await years(page, address)
  await handles(page, address)
  await villages(page, address)
  await onlyOnce(page, address)
  await fromSearch(page, address)
  await list(page, address)
  await trips(page, address)
  await tripsByKeys(page, address)
  await oddTrips(page, address)
  await thousands(page, address)
  await withoutBackground(page, address)
  await withoutItsCode(page, address)
  // For good on this page: the last one.
  await withoutWebGL(page, address)
  await onPhones(await open({ ...PHONE, ...still }), address)
  const last = await open({ ...COMPUTER, ...still })
  await tripsKept(last, address)
  // It writes in the tree: after all that counts what is there.
  await tripsCorrected(last, address)
  await tripsStop(last, address)
}

const badge = (page, name) => page.getByRole('group', { name: 'Lieux sur la carte' }).getByRole('button', { name })
const place = (page, name) => page.getByRole('dialog', { name })
const waitAddress = (page, asked) => page.waitForURL((url) => url.search === asked)
/** Everything is there: the background was asked for and drawn. */
const settled = async (page) => {
  await badge(page, /./).first().waitFor()
  await page.locator('.world[aria-busy=false]').waitFor()
}

/** Nobody else learns where the family lived, and the map is only fetched when asked for. */
async function onlyFromHere(page, address) {
  const asked = []
  page.on('request', (request) => asked.push(request.url()))
  await page.reload()
  await page.locator('canvas').waitFor()
  const heavy = /\/assets\/(world|maplibre|land|water|borders|countries|names)-/
  assert.deepEqual(asked.filter((url) => heavy.test(url)), [], 'the map is loaded before it is opened')
  await page.getByRole('button', { name: 'Lieux' }).click()
  await waitAddress(page, '?vue=lieux')
  await settled(page)
  // The worker asks for the background from its own thread.
  const files = await page.evaluate(() => performance.getEntriesByType('resource').map((one) => one.name))
  const all = [...asked, ...files]
  for (const name of ['world', 'maplibre-gl-worker']) assert.ok(all.some((url) => url.includes(`/assets/${name}-`)), name)
  assert.deepEqual(all.filter((url) => new URL(url).origin !== address), [], 'somebody else was asked')
  for (const { x, y } of [{ x: 300, y: 500 }, { x: 1000, y: 700 }]) {
    await page.mouse.move(x, y)
    for (let i = 0; i < 4; i++) await page.mouse.wheel(0, -300)
    await page.waitForLoadState('networkidle')
    await page.getByRole('button', { name: 'Voir tous les lieux' }).click()
  }
  assert.deepEqual(asked.filter((url) => new URL(url).origin !== address), [])
  // The security policy refused nothing: it would be said in the console.
  assert.deepEqual(page.errors, [])
}

async function groups(page, address) {
  await page.goto(`${address}/?vue=lieux`)
  await badge(page, 'France, 146 personnes, 3 lieux').click()
  await badge(page, 'Valbrume, 76 personnes').waitFor()
  await badge(page, 'Sainte-Orline, 82 personnes').waitFor()
  await badge(page, /^France/).waitFor({ state: 'detached' })
  await page.getByRole('button', { name: 'Voir tous les lieux' }).click()
  await badge(page, /^France/).waitFor()
  assert.ok(await page.getByText('≈ Ballymorrin').isVisible())
  await badge(page, 'Ballymorrin, 14 personnes, emplacement approximatif').waitFor()

  // The keyboard alone: into the group, then to a place, and back where it was.
  await badge(page, /^France/).focus()
  await page.keyboard.press('Enter')
  await badge(page, 'Sainte-Orline, 82 personnes').and(page.locator(':focus')).waitFor()
  await page.keyboard.press('Enter')
  await place(page, 'Sainte-Orline').and(page.locator(':focus')).waitFor()
  await page.keyboard.press('Escape')
  await badge(page, /^Sainte-Orline/).and(page.locator(':focus')).waitFor()
  assert.deepEqual(page.errors, [])
}

async function panel(page, address) {
  await page.goto(`${address}/?vue=lieux`)
  await badge(page, /^Ballymorrin/).click()
  const irish = place(page, 'Ballymorrin')
  await irish.getByText('Emplacement approximatif').waitFor()
  await irish.getByText('Baile Uí Mhorrín (irlandais, avant 1850)').waitFor()
  assert.match(page.url(), /\?vue=lieux&lieu=P\d+$/)
  // Its badge is not under the panel.
  const shown = await badge(page, /^Ballymorrin/).boundingBox()
  assert.ok(shown.x + shown.width < (await irish.boundingBox()).x)
  await irish.getByRole('button', { name: 'Fermer' }).click()

  // People, events and documents each lead to their own screen, and Escape comes back.
  await page.goto(`${address}/?vue=liste`)
  await page.getByRole('button', { name: /^Valbrume/ }).click()
  const town = place(page, 'Valbrume')
  await town.getByRole('button', { name: 'Zélie Vaudoré apr. 1588' }).click()
  const card = page.getByRole('dialog', { name: 'Zélie Vaudoré' })
  await card.and(page.locator(':focus')).waitFor()
  await page.keyboard.press('Escape')
  await town.and(page.locator(':focus')).waitFor()
  await town.getByRole('tab', { name: 'Événements 152' }).click()
  await town.locator('ol button').first().click()
  await page.getByRole('dialog').getByRole('tab', { name: 'Histoire' }).waitFor()
  await page.keyboard.press('Escape')
  await town.getByRole('tab', { name: 'Documents 5' }).click()
  await town.getByRole('button', { name: 'Carte postale' }).click()
  const viewer = page.getByRole('dialog', { name: 'Visionneuse' })
  await viewer.waitFor()
  // Only the documents of this place, not all twelve of the tree.
  assert.match(await viewer.locator('.count').innerText(), /\b5\s*$/)
  await page.keyboard.press('Escape')
  await town.getByRole('button', { name: 'Carte postale' }).and(page.locator(':focus')).waitFor()
  await town.getByRole('button', { name: 'Les voir dans la galerie' }).click()
  await page.getByText('5 documents sur 12').waitFor()
  await page.waitForFunction(() => document.activeElement.closest('main'))
  await page.goBack()
  await town.getByRole('button', { name: 'Voir sur la carte' }).click()
  await badge(page, /^Valbrume/).waitFor()
  await town.and(page.locator(':focus')).waitFor()

  // A lead is never counted with what is known.
  await page.goto(`${address}/?vue=lieux&lieu=P9000`)
  await badge(page, 'Rocheguerne, seulement des pistes').waitFor()
  const lead = place(page, 'Rocheguerne')
  await lead.getByRole('tab', { name: 'Personnes 0' }).waitFor()
  await lead.getByRole('heading', { name: 'Pistes' }).waitFor()
  await lead.getByRole('button', { name: /Barnabé Valombre/ }).waitFor()
  await page.goto(`${address}/?vue=lieux&lieu=ailleurs`)
  await place(page, 'Ce lieu n’est pas dans l’arbre.').waitFor()
  assert.deepEqual(page.errors, [])
}

/** From a place to a person and back: the map did not move meanwhile. */
async function wayBack(page, address) {
  const where = () => badge(page, /^Valbrume/).evaluate((one) => one.style.transform)
  await page.goto(`${address}/?vue=lieux`)
  await badge(page, /^France/).click()
  await badge(page, 'Valbrume, 76 personnes').waitFor()
  const before = await where()
  await badge(page, /^Valbrume/).click()
  await place(page, 'Valbrume').getByRole('button', { name: 'Zélie Vaudoré apr. 1588' }).click()
  await page.getByRole('dialog', { name: 'Zélie Vaudoré' }).waitFor()
  await page.goBack()
  await place(page, 'Valbrume').and(page.locator(':focus')).waitFor()
  await page.goBack()
  await badge(page, /^Valbrume/).and(page.locator(':focus')).waitFor()
  assert.equal(await where(), before)
  // The map itself listens to the keyboard.
  await page.locator('.world canvas').focus()
  await page.keyboard.press('ArrowRight')
  await page.waitForFunction((x) => document.querySelector('[data-place=P0005]')?.style.transform !== x, before)
  assert.deepEqual(page.errors, [])
}

async function years(page, address) {
  await page.goto(`${address}/?vue=lieux`)
  await settled(page)
  const button = page.getByRole('button', { name: /^Période/ })
  await button.click()
  const [from, to] = [page.getByLabel('De l’année'), page.getByLabel('À l’année')]
  await from.and(page.locator(':focus')).waitFor()
  await from.fill('1850')
  await badge(page, /^France, 3\d personnes/).waitFor()
  await page.getByText(/événements sans date précise ne sont pas comptés/).waitFor()
  // While it moves, the address waits.
  await waitAddress(page, '?vue=lieux&depuis=1850')
  await to.focus()
  for (const key of ['Home', 'ArrowRight', 'ArrowRight']) await page.keyboard.press(key)
  // One end never goes past the other.
  await waitAddress(page, '?vue=lieux&depuis=1850&jusqua=1852')
  await page.keyboard.press('Escape')
  await button.and(page.locator(':focus')).waitFor()
  await page.getByRole('button', { name: 'Période : 1850 – 1852' }).waitFor()
  // The panel says the same thing as the badge.
  await badge(page, /^(France|Valbrume)/).first().waitFor()
  const counted = await page.getByRole('group', { name: 'Lieux sur la carte' }).getByRole('button').count()
  assert.ok(counted < 5, `${counted} badges`)
  await page.goto(`${address}/?vue=lieux&lieu=P0001&depuis=1850&jusqua=1900`)
  const [, people] = /, (\d+) personnes?/.exec(await badge(page, /^Sainte-Orline|^Limousin|^Valbrume/).first().getAttribute('aria-label'))
  const panel = page.getByRole('dialog')
  await panel.getByText('Seulement 1850 – 1900').waitFor()
  await panel.getByRole('tab', { name: `Personnes ${people}` }).waitFor()
  assert.equal(await panel.locator('.rows li').count(), Number(people))
  await panel.getByRole('button', { name: 'Toutes les années' }).click()
  await waitAddress(page, '?vue=lieux&lieu=P0001')
  await panel.and(page.locator(':focus')).waitFor()
  await page.reload()
  await panel.waitFor()
  assert.deepEqual(page.errors, [])
}

/** Both handles on one year: the mouse pulls them apart both ways, and nothing jumps. */
async function handles(page, address) {
  await page.goto(`${address}/?vue=lieux`)
  await page.getByRole('button', { name: /^Période/ }).click()
  const slider = page.locator('.slider')
  const before = await slider.boundingBox()
  await page.getByLabel('De l’année').fill('1800')
  await waitAddress(page, '?vue=lieux&depuis=1800')
  assert.deepEqual(await slider.boundingBox(), before, 'the slider moved under the pointer')

  for (const [by, wanted] of [[-60, /depuis=17\d\d&jusqua=1800$/], [60, /depuis=1800&jusqua=18\d\d$/]]) {
    await page.goto(`${address}/?vue=lieux&depuis=1800&jusqua=1800`)
    await page.getByRole('button', { name: /^Période/ }).click()
    const { x, y, width } = await slider.boundingBox()
    const part = Number(await slider.evaluate((one) => getComputedStyle(one).getPropertyValue('--from')))
    const at = x + 13 + (width - 26) * part
    await page.mouse.move(at, y + 22)
    await page.mouse.down()
    await page.mouse.move(at + by / 2, y + 22, { steps: 4 })
    await page.mouse.move(at + by, y + 22, { steps: 4 })
    await page.mouse.up()
    await page.waitForURL(wanted)
  }
  assert.deepEqual(page.errors, [])
}

const legend = (page) => page.locator('.trips')
const counted = (page, said) => legend(page).getByRole('status').getByText(said).waitFor()
const middleOf = async (one) => {
  const { x, y, width, height } = await one.boundingBox()
  return [x + width / 2, y + height / 2]
}

/** On its curve, half way, as `bend` draws it. */
async function pressTrip(page, one, other, by = 0.14) {
  const [[x0, y0], [x1, y1]] = [await middleOf(badge(page, one)), await middleOf(badge(page, other))]
  await page.mouse.click((x0 + x1) / 2 + (y1 - y0) * by, (y0 + y1) / 2 - (x1 - x0) * by)
}

/** Each line says its two births, their dates and what they are worth; there and back are two. */
async function trips(page, address) {
  const asked = []
  page.on('request', (request) => asked.push(request.url()))
  await page.goto(`${address}/?vue=lieux`)
  await settled(page)
  await page.getByRole('button', { name: 'Trajets' }).click()
  await waitAddress(page, '?vue=trajets')
  await counted(page, '68 trajets')
  await legend(page).getByText('42 sont cachés sous une pastille').waitFor()
  await page.waitForTimeout(500)

  // Said by the interface of the server, and again on the panel.
  const found = await page.evaluate(async () => (await fetch('/api/migrations')).json())
  for (const [one, other, life] of [['Isfjelden', 'Eldrevåg', false], ['Eldrevåg', 'Isfjelden', false], ['Ballymorrin', 'France', true]]) {
    await pressTrip(page, new RegExp(`^${one}`), new RegExp(`^${other}`), life ? 0.3 : undefined)
    const end = life ? 'Sainte-Orline' : other
    const panel = page.getByRole('dialog', { name: `${one} → ${end}` })
    await panel.and(page.locator(':focus')).waitFor()
    const name = (event) => found.places[found.events[event].place].label.split(',')[0]
    const wanted = found.trips.filter((trip) => ('parent' in trip) !== life && name(trip.start) === one && name(trip.end) === end)
    assert.equal(await panel.locator('ol > li').count(), wanted.length)
    const said = await panel.locator('ol > li').allInnerTexts()
    for (const trip of wanted) {
      const { given, surname } = found.people[trip.person]
      const row = said.find((text) => text.includes(`${given} ${surname}, ${found.events[trip.end].date || 'date inconnue'}, ${end}`))
      assert.ok(row, `${given} ${surname} is not on the line`)
      assert.ok(row.includes(found.events[trip.start].date || 'date inconnue'))
      assert.equal(row.includes('Lien enfant-parent'), !life)
    }
    await panel.getByText(life ? 'Dans une vie' : 'D’une génération à l’autre').waitFor()
    if (life) await panel.getByText('Ballymorrin : emplacement approximatif.').waitFor()
    await page.keyboard.press('Escape')
    await legend(page).getByRole('button', { name: 'Détails' }).and(page.locator(':focus')).waitFor()
    // The map goes back to where all of them can be pressed.
    await page.getByRole('button', { name: 'Voir tous les lieux' }).click()
    await page.waitForTimeout(500)
  }

  // A branch: the others stay, in grey, and it says where it is lost.
  await legend(page).getByRole('button', { name: 'Firmin Valombre' }).click()
  await counted(page, '42 trajets')
  await legend(page).getByText('14 générations connues, dont 3 sans aucun lieu de naissance utilisable.').waitFor()
  await badge(page, /^Valbrume, 76 personnes, \d+ traces perdues ici$/).waitFor()
  await legend(page).getByRole('button', { name: 'Détails' }).click()
  const all = place(page, 'Trajets')
  await all.getByRole('button', { name: /^Léonard de Valombre.*Pontvermeil, pas sur la carte/ }).click()
  await page.getByRole('dialog', { name: 'Léonard de Valombre' }).waitFor()
  await page.keyboard.press('Escape')
  await all.and(page.locator(':focus')).waitFor()
  await all.getByRole('button', { name: 'Voir toutes les branches' }).click()
  await all.getByRole('heading', { name: '68 trajets' }).waitFor()
  await all.getByRole('button', { name: 'Fermer' }).click()

  // A place still opens there, and the map alone has no trips.
  await badge(page, /^Ballymorrin/).click()
  await place(page, 'Ballymorrin').waitFor()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Carte', exact: true }).click()
  await waitAddress(page, '?vue=lieux')
  await legend(page).waitFor({ state: 'detached' })
  await badge(page, 'Ballymorrin, 14 personnes, emplacement approximatif').waitFor()
  assert.deepEqual(asked.filter((url) => new URL(url).origin !== address), [], 'somebody else was asked')
  assert.deepEqual(page.errors, [])
}

/** One century after the other, without the mouse. */
async function tripsByKeys(page, address) {
  await page.goto(`${address}/?vue=trajets`)
  await counted(page, '68 trajets')
  const next = page.getByRole('button', { name: 'Siècle suivant' })
  await next.focus()
  await page.keyboard.press('Enter')
  await waitAddress(page, '?vue=trajets&depuis=1501&jusqua=1600')
  await page.keyboard.press('Enter')
  await counted(page, 'au XVIIe siècle')
  await page.getByRole('button', { name: 'Période : XVIIe siècle' }).waitFor()
  // A trip on both sides of 1700 is in both, with all of its interval.
  await page.goto(`${address}/?vue=trajets&trajet=lignee~P0003~P0007&depuis=1601&jusqua=1700`)
  const [before, after] = [[], []]
  const line = place(page, 'Eldrevåg → Isfjelden')
  await line.locator('ol > li').first().waitFor()
  before.push(...(await line.locator('ol > li').allInnerTexts()))
  await next.click()
  await line.getByText('Seulement 1701 – 1800').waitFor()
  after.push(...(await line.locator('ol > li').allInnerTexts()))
  const both = before.filter((said) => after.includes(said))
  assert.ok(both.some((said) => /Entre 1[56]\d\d et 17\d\d/.test(said)), 'no trip is in both centuries')
  await line.getByRole('button', { name: 'Toutes les années' }).click()
  await line.and(page.locator(':focus')).waitFor()

  // From the list to a line and back, then to the end of the centuries.
  await line.getByRole('button', { name: 'Tous les trajets' }).press('Enter')
  const all = place(page, 'Trajets')
  await all.and(page.locator(':focus')).waitFor()
  await all.getByRole('button', { name: /^Ballymorrin → Sainte-Orline/ }).press('Enter')
  await place(page, 'Ballymorrin → Sainte-Orline').and(page.locator(':focus')).waitFor()
  await page.keyboard.press('Escape')
  await page.goto(`${address}/?vue=trajets&depuis=1801&jusqua=1900`)
  await counted(page, 'au XIXe siècle')
  await page.getByRole('button', { name: 'Lecture' }).press('Enter')
  await waitAddress(page, '?vue=trajets&depuis=1901&jusqua=2000')
  await page.getByRole('button', { name: 'Lecture' }).and(page.locator(':focus')).waitFor()
  assert.equal(await next.getAttribute('aria-disabled'), 'true')
  // From the first one again, and it stops when the user chooses.
  await page.keyboard.press('Enter')
  await waitAddress(page, '?vue=trajets&depuis=1501&jusqua=1600')
  await waitAddress(page, '?vue=trajets&depuis=1601&jusqua=1700')
  await page.getByRole('button', { name: 'Siècle précédent' }).click()
  await page.getByRole('button', { name: 'Lecture' }).waitFor()
  await page.waitForTimeout(3000)
  assert.match(page.url(), /depuis=1501/)
  assert.deepEqual(page.errors, [])
}

/** A reload and Back bring the line, the branch and the century again. */
async function tripsKept(page, address) {
  const asked = '?vue=trajets&trajet=lignee~P0003~P0007&branche=I0005&depuis=1701&jusqua=1800'
  const there = async () => {
    await place(page, 'Eldrevåg → Isfjelden').and(page.locator(':focus')).waitFor()
    await counted(page, '17 trajets')
    await legend(page).getByRole('button', { name: 'Sigurd Vaudoré', pressed: true }).waitFor()
    await page.getByRole('button', { name: 'Période : XVIIIe siècle' }).waitFor()
    assert.equal(new URL(page.url()).search, asked)
  }
  await page.goto(address + '/' + asked)
  await there()
  await page.reload()
  await there()
  // Somebody opened from the line, with the keys, then the way back.
  const link = place(page, 'Eldrevåg → Isfjelden').locator('ol button').first()
  const name = await link.textContent()
  for (const leave of [() => page.goBack(), () => page.keyboard.press('Escape')]) {
    await link.press('Enter')
    await page.getByRole('dialog', { name }).and(page.locator(':focus')).waitFor()
    await leave()
    await page.getByRole('dialog', { name }).waitFor({ state: 'detached' })
    await there()
  }
  // Nobody knows where the youngest was born: the hole is told on the side of the parent.
  await page.goto(`${address}/?vue=trajets&trajet=tous&branche=I0005`)
  await place(page, 'Trajets').getByRole('listitem').getByText(/ · 1re génération · avant /).first().waitFor()
  await badge(page, /traces? perdues? ici/).first().waitFor()
  assert.deepEqual(page.errors, [])
}

/** « Lecture » gives way to any other choice, and to any panel. */
async function tripsStop(page, address) {
  const going = []
  for (const [what, choose] of [
    ['the panel of the trips', () => legend(page).getByRole('button', { name: 'Détails' }).click()],
    ['a branch', () => legend(page).getByRole('button', { name: 'Firmin Valombre' }).click()],
    ['the searches', () => page.getByRole('button', { name: /^Recherches/ }).click()],
  ]) {
    await page.goto(`${address}/?vue=trajets`)
    await settled(page)
    await page.getByRole('button', { name: 'Lecture' }).click()
    await waitAddress(page, '?vue=trajets&depuis=1501&jusqua=1600')
    await choose()
    // Longer than what a century stays.
    await page.waitForTimeout(3500)
    if (!page.url().includes('depuis=1501')) going.push(what)
  }
  assert.deepEqual(going, [], '« Lecture » goes on after these')
}

/** A birthplace that the user corrects moves its lines, without a reload. */
async function tripsCorrected(page, address) {
  await page.goto(`${address}/?vue=trajets&trajet=lignee~P0003~P0001`)
  const line = place(page, 'Eldrevåg → Sainte-Orline')
  await line.getByRole('button', { name: 'Clémence Vaudoré' }).click()
  const person = page.getByRole('dialog', { name: 'Clémence Vaudoré' })
  await person.getByRole('button', { name: 'Modifier', exact: true }).click()
  await person.locator('[data-line]').filter({ hasText: 'Naissance' }).click()
  await person.getByRole('combobox', { name: 'Lieu' }).fill('Isfjelden')
  await person.getByRole('listbox').getByRole('option', { name: /^Isfjelden/ }).click()
  await person.getByRole('button', { name: 'Enregistrer' }).click()
  await person.locator('[data-line]:focus').filter({ hasText: 'Isfjelden' }).waitFor()
  await person.getByRole('button', { name: 'Terminé' }).click()
  await page.keyboard.press('Escape')
  await place(page, 'Ce trajet n’est pas dans l’arbre.').and(page.locator(':focus')).waitFor()
  await page.getByRole('button', { name: 'Tous les trajets' }).click()
  await place(page, 'Trajets').getByRole('button', { name: /^Eldrevåg → Isfjelden 13 trajets/ }).waitFor()
  assert.deepEqual(page.errors, [])
}

/** A refusal, a tree without any trip, and a line that is not there. */
async function oddTrips(page, address) {
  await page.route('**/api/migrations*', (route) => route.fulfill({ status: 503, json: { detail: 'L’arbre ne peut pas être lu.' } }))
  await page.goto(`${address}/?vue=trajets&trajet=tous`)
  await legend(page).getByText('L’arbre ne peut pas être lu.').waitFor()
  await badge(page, /^France/).waitFor()
  await page.unroute('**/api/migrations*')
  await legend(page).getByRole('button', { name: 'Réessayer' }).click()
  await place(page, 'Trajets').waitFor()
  const nothing = { people: [], places: [], events: [], trips: [], cuts: [], branches: [] }
  await page.route('**/api/migrations*', (route) => route.fulfill({ json: nothing }))
  await page.goto(`${address}/?vue=trajets&trajet=tous`)
  await place(page, 'Trajets').getByText('Il faut deux naissances dont le lieu est sur la carte').waitFor()
  await counted(page, 'Aucun trajet connu')
  assert.equal(await page.getByRole('button', { name: 'Lecture' }).count(), 0)
  await page.unroute('**/api/migrations*')
  await page.goto(`${address}/?vue=trajets&trajet=ailleurs&branche=personne`)
  await place(page, 'Ce trajet n’est pas dans l’arbre.').waitFor()
  page.errors.length = 0
}

/** Another tree on the map: one person in each place. */
async function serve(page, places) {
  const people = places.map((_, i) => ({ id: `I${i}`, sex: 'U', given: `Ada ${i}`, years: '' }))
  const events = places.map(({ year = 1850 }, i) => ({
    id: `E${i}`, place: i, type: 'Birth', date: `${year}`, from: `${year}-01-01`, to: `${year}-12-31`,
    description: '', proof: 'sans_source', people: [{ person: i, role: 'Primary' }],
  }))
  const told = places.map(({ name, latitude, longitude }, i) => ({
    id: `P${i}`, label: name, names: [], region: null, country: null, latitude, longitude, wide: false, approximate: false,
  }))
  await page.route('**/api/places', (route) => route.fulfill({ json: { people, places: told, events } }))
}

/** All there is on the map is one group: it still opens. */
async function villages(page, address) {
  await serve(page, [
    { name: 'Valbrume', latitude: 45.7, longitude: 1.38 },
    { name: 'Pontvermeil', latitude: 45.745, longitude: 1.38 },
    { name: 'Isfjelden', latitude: 66, longitude: 14, year: 1700 },
  ])
  for (const period of ['&depuis=1800&jusqua=1900', '']) {
    await page.goto(`${address}/?vue=lieux${period}`)
    await badge(page, /2 lieux$/).click()
    await badge(page, 'Valbrume, 1 personne').waitFor()
    await badge(page, 'Pontvermeil, 1 personne').waitFor()
  }
  await page.unroute('**/api/places')
  assert.deepEqual(page.errors, [])
}

/** The documents of a place are filtered and sorted once, for the panel and the viewer. */
async function onlyOnce(page, address) {
  await page.goto(`${address}/?vue=liste`)
  await page.evaluate(() => {
    window.sorted = 0
    const { sort } = Array.prototype
    Array.prototype.sort = function (...how) {
      if (this[0]?.kind && this[0].places) window.sorted++
      return sort.apply(this, how)
    }
  })
  await page.getByRole('button', { name: /^Valbrume/ }).click()
  await place(page, 'Valbrume').getByRole('tab', { name: 'Documents 5' }).click()
  await page.getByRole('button', { name: 'Carte postale' }).click()
  await page.getByRole('dialog', { name: 'Visionneuse' }).locator('.count').waitFor()
  assert.equal(await page.evaluate(() => window.sorted), 1)
}

/** Ctrl+K, a place, then Enter: the map with its panel. */
async function fromSearch(page, address) {
  await page.goto(`${address}/?vue=lieux&depuis=1600&jusqua=1610`)
  await settled(page)
  for (const [typed, name] of [['sainte orline', 'Sainte-Orline'], ['pontvermeil', 'Pontvermeil']]) {
    await page.keyboard.press('Control+k')
    await page.getByRole('combobox').fill(typed)
    await page.getByRole('option').first().waitFor()
    await page.keyboard.press('Enter')
    await page.getByRole('option', { name: 'Ouvrir ce lieu', selected: true }).waitFor()
    await page.keyboard.press('Enter')
    await place(page, name).and(page.locator(':focus')).waitFor()
    assert.match(page.url(), /\?vue=lieux&lieu=P\d+$/)
    if (typed !== 'pontvermeil') await badge(page, 'Sainte-Orline, 82 personnes').waitFor()
  }
  assert.deepEqual(page.errors, [])
}

async function list(page, address) {
  await page.goto(`${address}/?vue=lieux`)
  await page.getByRole('button', { name: '3 lieux hors carte' }).click()
  await waitAddress(page, '?vue=liste')
  // The button is gone with the map: the keyboard goes on in the list.
  await page.getByRole('heading', { name: 'Lieux', exact: true }).and(page.locator(':focus')).waitFor()
  const lost = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Pas sur la carte' }) })
  await lost.getByRole('button', { name: /^Pontvermeil/ }).click()
  const panel = place(page, 'Pontvermeil')
  await panel.getByText('Pas sur la carte').waitFor()
  assert.equal(await panel.getByRole('button', { name: 'Voir sur la carte' }).count(), 0)
  await page.keyboard.press('Escape')
  await lost.getByRole('button', { name: /^Pontvermeil/ }).and(page.locator(':focus')).waitFor()
  await page.getByText('emplacement approximatif').waitFor()
  await page.goto(`${address}/?vue=liste&depuis=1600&jusqua=1610`)
  await page.getByText(/^\d lieux, sans compter \d où rien n’est connu sur ces années$/).waitFor()
  assert.deepEqual(page.errors, [])
}

/** The badges stay, at the right distance from each other, and the page says it. */
async function withoutBackground(page, address) {
  await page.route('**/assets/land-*', (route) => route.abort())
  await page.goto(`${address}/?vue=lieux`)
  await badge(page, /^France/).waitFor()
  await page.getByText('Le fond de carte n’a pas pu être chargé.').waitFor()
  await page.unroute('**/assets/land-*')
  await page.getByRole('button', { name: 'Réessayer' }).click()
  await page.getByText('Natural Earth').waitFor()
  await settled(page)
  assert.equal(await page.getByRole('button', { name: 'Réessayer' }).count(), 0)

  // Without its names, the background is there.
  await page.route('**/assets/countries-*', (route) => route.abort())
  await page.reload()
  await page.getByText('Les noms de la carte n’ont pas pu être chargés.').waitFor()
  assert.equal(await page.getByText('Le fond de carte n’a pas pu').count(), 0)
  await page.unroute('**/assets/countries-*')
  await page.getByRole('button', { name: 'Réessayer' }).click()
  await page.getByRole('alert').waitFor({ state: 'detached' })
  await settled(page)

  await page.route('**/api/places', (route) => route.fulfill({ status: 503, json: { detail: 'L’arbre ne peut pas être lu.' } }))
  await page.reload()
  await page.getByText('L’arbre ne peut pas être lu.').waitFor()
  await page.unroute('**/api/places')
  await page.getByRole('button', { name: 'Réessayer' }).click()
  await badge(page, /^France/).waitFor()
  // The files that were refused were said there.
  page.errors.length = 0
}

async function withoutWebGL(page, address) {
  await page.addInitScript(() => {
    const { getContext } = HTMLCanvasElement.prototype
    HTMLCanvasElement.prototype.getContext = function (kind, ...more) {
      return kind.startsWith('webgl') ? null : getContext.call(this, kind, ...more)
    }
  })
  await page.goto(`${address}/?vue=lieux`)
  await page.getByText(/ne sait pas dessiner la carte.*Voici la liste/).waitFor()
  await page.getByRole('button', { name: 'Liste', pressed: true }).waitFor()
  await page.getByRole('button', { name: 'Carte', pressed: false }).waitFor()
  await page.getByRole('button', { name: /^Valbrume/ }).click()
  await place(page, 'Valbrume').getByRole('tab', { name: 'Personnes 76' }).waitFor()
  assert.equal(await page.getByRole('button', { name: 'Voir sur la carte' }).count(), 0)
  // The trips are still told, by their list.
  await page.goto(`${address}/?vue=trajets`)
  await page.getByText(/ne sait pas dessiner la carte.*Voici la liste/).waitFor()
  await legend(page).getByRole('button', { name: 'Détails' }).click()
  await place(page, 'Trajets').getByRole('button', { name: /^Isfjelden → Eldrevåg/ }).waitFor()
  assert.deepEqual(page.errors, [])
  await page.close()
}

/** A tree far larger than a real one: only what is on the screen is on the page. */
async function thousands(page, address) {
  const COUNT = 5000
  const people = Array.from({ length: COUNT }, (_, i) => ({ id: `I${i}`, sex: 'U', given: `Ada ${i}`, years: '' }))
  const places = people.map((_, i) => ({
    id: `P${i}`, label: `Lieu ${i}, Limousin, France`, names: [], region: 'Limousin', country: 'France',
    latitude: 38 + ((i * 7919) % 2000) / 100, longitude: ((i * 104729) % 4000) / 100, wide: false, approximate: false,
  }))
  const events = people.map((_, i) => ({
    id: `E${i}`, place: i, type: 'Birth', date: `${1600 + (i % 300)}`, from: `${1600 + (i % 300)}-01-01`,
    to: `${1600 + (i % 300)}-12-31`, description: '', proof: 'sans_source', people: [{ person: i, role: 'Primary' }],
  }))
  await page.route('**/api/places', (route) => route.fulfill({ json: { people, places, events } }))
  await page.goto(`${address}/?vue=lieux`)
  await settled(page)
  const all = page.getByRole('group', { name: 'Lieux sur la carte' }).getByRole('button')
  const summed = (await all.evaluateAll((some) => some.map((one) => one.textContent))).reduce((sum, text) => sum + parseInt(text), 0)
  assert.equal(summed, COUNT, 'a place is missing from the groups')
  for (let i = 0; i < 6; i++) {
    await page.getByRole('button', { name: 'Agrandir' }).click()
    await page.waitForTimeout(100)
    assert.ok((await all.count()) < 700, `${await all.count()} badges on the page`)
  }
  await page.getByRole('button', { name: /^Période/ }).click()
  const took = await page.getByLabel('De l’année').evaluate(async (field) => {
    const start = performance.now()
    for (let year = 1601; year <= 1620; year++) {
      field.value = `${year}`
      field.dispatchEvent(new Event('input', { bubbles: true }))
      await new Promise(requestAnimationFrame)
    }
    return (performance.now() - start) / 20
  })
  console.log(`${COUNT} places: ${took.toFixed(0)} ms for each year of the slider`)
  assert.ok(took < 1000, `${took} ms for each year`)
  assert.deepEqual(page.errors, [])
  await page.unroute('**/api/places')
}

/** The network was lost between the places and the map: the list, then the map once it is back. */
async function withoutItsCode(page, address) {
  await page.route('**/assets/world-*.js', (route) => route.abort())
  await page.goto(`${address}/?vue=lieux`)
  await page.getByText('La carte n’a pas pu être chargée. Voici la liste des lieux.').waitFor()
  await page.unroute('**/assets/world-*.js')
  await page.getByRole('button', { name: 'Carte', exact: true }).click()
  await badge(page, /^France/).waitFor()
  page.errors.length = 0
}

/** Two fingers, one of them on a badge: closer, and nothing opens. */
async function pinch(page, address) {
  await page.goto(`${address}/?vue=lieux`)
  await settled(page)
  const { x, y } = await badge(page, /^France/).boundingBox()
  const fingers = await page.context().newCDPSession(page)
  const touch = (type, apart) => {
    const touchPoints = apart === undefined ? [] : [{ id: 0, x: x + 20, y: y + 20 }, { id: 1, x: x + 20 + apart, y: y + 20 }]
    return fingers.send('Input.dispatchTouchEvent', { type, touchPoints })
  }
  await touch('touchStart', 15)
  for (let apart = 30; apart <= 165; apart += 15) await touch('touchMove', apart)
  await touch('touchEnd')
  await badge(page, 'Valbrume, 76 personnes').waitFor()
  assert.equal(new URL(page.url()).search, '?vue=lieux')
  assert.equal(await page.evaluate(() => visualViewport.scale), 1, 'the page was zoomed, not the map')
}

/** What a user reaches for is not under something else. All of it is said at once. */
export async function checkReach(open, address, { COMPUTER, PHONE }) {
  const problems = []
  const page = await open(COMPUTER)
  for (const path of [
    '/', '/?personne=I0007', '/?vue=documents', '/?vue=documents&personne=I0007',
    '/?vue=lieux', '/?vue=lieux&lieu=P0001&depuis=1700&jusqua=1900',
    '/?vue=chronologie', '/?vue=chronologie&personne=I0007',
    '/?vue=trajets&depuis=1701&jusqua=1800', '/?vue=trajets&trajet=tous&depuis=1701&jusqua=1800',
  ]) {
    await page.goto(address + path)
    await page.locator('footer .pill').first().waitFor()
    if (/personne|lieu=|trajet=/.test(path)) await page.getByRole('dialog').waitFor()
    // Only the bars are looked at: a map drawn five hundred times would take minutes.
    await page.evaluate(() => document.querySelector('.drawing')?.style.setProperty('width', '1px'))
    const covered = []
    for (let width = 320; width <= 1920; width += 40) {
      await page.setViewportSize({ width, height: 800 })
      // The bars take the width that the panel leaves them.
      const bad = await page.evaluate(async () => {
        for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame)
        const views = document.querySelector('nav')
        // Under a panel that takes the whole screen.
        if (views.closest('[inert]')) return []
        return [...views.querySelectorAll('button')].flatMap((one) => {
          const { left, right, top, height } = one.getBoundingClientRect()
          const pressed = [left + 6, (left + right) / 2, right - 6].every((x) => one.contains(document.elementFromPoint(x, top + height / 2)))
          return pressed && left >= 0 && right <= innerWidth && one.scrollWidth <= one.clientWidth ? [] : [one.textContent.trim()]
        })
      })
      if (bad.length) covered.push(`${width} (${bad.join(', ')})`)
    }
    if (covered.length) problems.push(`views are covered on ${path} at ${covered.join(', ')}`)
  }
  await page.setViewportSize(COMPUTER.viewport)
  await page.goto(`${address}/?vue=lieux`)
  await settled(page)
  await badge(page, /^France/).dblclick()
  const opened = badge(page, 'Valbrume, 76 personnes').waitFor({ timeout: 30_000 })
  await opened.catch(() => problems.push('a double click does not open a group'))
  await page.close()

  const phone = await open({ ...PHONE, reducedMotion: 'reduce' })
  await phone.goto(`${address}/?vue=liste&lieu=P0007`)
  await phone.getByRole('button', { name: 'Voir sur la carte' }).tap()
  const found = badge(phone, /^Isfjelden/)
  await found.waitFor()
  if (!(await onTop(found))) problems.push('« Voir sur la carte » leaves the map under the panel on a phone')
  else {
    await found.and(phone.locator('.active:focus')).waitFor()
    const { x, y } = await found.boundingBox()
    assert.ok(Math.abs(x + 20 - 195) < 5 && Math.abs(y + 20 - 422) < 5, `its place is at ${x}, ${y}`)
  }

  // The two ends of the world, on a narrow screen.
  await serve(phone, [
    { name: 'Québec', latitude: 46.8, longitude: -71.2 },
    { name: 'Valbrume', latitude: 45.7, longitude: 1.38 },
    { name: 'Sydney', latitude: -33.9, longitude: 151.2 },
  ])
  for (const width of [390, 320]) {
    await phone.setViewportSize({ width, height: 780 })
    await phone.goto(`${address}/?vue=lieux&depuis=1700&jusqua=1900`)
    await settled(phone)
    const all = phone.getByRole('button', { name: 'Voir tous les lieux' })
    if (width > 340) for (let i = 0; i < 3; i++) await phone.getByRole('button', { name: 'Agrandir' }).tap()
    await all.tap()
    for (const name of ['Québec', 'Valbrume', 'Sydney']) {
      const seen = badge(phone, new RegExp(`^${name}`))
      await seen.waitFor()
      const { x } = await seen.boundingBox()
      if (x < 0 || x + 40 > width || !(await onTop(seen))) problems.push(`${name} is out of the screen at ${width}`)
    }
  }
  await phone.close()
  assert.deepEqual(problems, [])
}

const onTop = (button) =>
  button.evaluate((one) => {
    const { x, y, width, height } = one.getBoundingClientRect()
    return one.contains(document.elementFromPoint(x + width / 2, y + height / 2))
  })

async function onPhones(page, address) {
  await pinch(page, address)
  for (const width of [390, 360, 320]) {
    await page.setViewportSize({ width, height: 780 })
    await page.goto(`${address}/?vue=lieux`)
    await settled(page)
    const fits = async (when) => {
      for (const bar of ['header', 'footer', 'nav']) {
        let end = 0
        for (const one of await page.locator(`${bar} > :visible, footer .box > .pill`).all()) {
          const box = await one.boundingBox()
          if (bar !== 'footer') assert.ok(box.x >= 0 && box.x + box.width <= width, `${await one.textContent()} is cut at ${width}, ${when}`)
          end = Math.max(end, box.x + box.width)
        }
        assert.ok(end <= width, `${bar} is cut at ${width}, ${when}`)
      }
    }
    await fits('all years')
    await page.getByRole('button', { name: /^Période/ }).tap()
    await page.getByLabel('De l’année').fill('1850')
    await page.getByLabel('À l’année').fill('1900')
    await waitAddress(page, '?vue=lieux&depuis=1850&jusqua=1900')
    const menu = await page.getByRole('group', { name: 'Période' }).boundingBox()
    assert.ok(menu.x >= 0 && menu.x + menu.width <= width, `the years are cut at ${width}`)
    await page.keyboard.press('Escape')
    await fits('a period')
    const lost = page.getByRole('button', { name: /hors carte$/ }).locator('> span')
    assert.ok(await lost.evaluate((one) => one.scrollWidth <= one.clientWidth), `what is not on the map is cut at ${width}`)
    await tripsOnPhone(page, address, width, fits)
    await page.goto(`${address}/?vue=lieux`)
    await settled(page)
    await badge(page, /^Isfjelden/).tap()
    const panel = place(page, 'Isfjelden')
    await panel.waitFor()
    assert.equal((await panel.boundingBox()).width, width)
    assert.equal(await panel.evaluate((one) => one.scrollWidth), width)
    await panel.getByRole('button', { name: 'Fermer' }).tap()
    await badge(page, /^Isfjelden/).waitFor()
    // A populated place with three-digit tab counts also fits without scrolling sideways.
    await page.goto(`${address}/?vue=liste`)
    await page.getByRole('button', { name: /^Valbrume/ }).tap()
    const busy = place(page, 'Valbrume')
    await busy.getByRole('tab', { name: 'Événements 152' }).waitFor()
    assert.equal(await busy.evaluate((one) => one.scrollWidth), width)
    assert.deepEqual(page.errors, [])
  }
}

/** All the controls hold, the panel is as wide as the screen, and leads back to the map. */
async function tripsOnPhone(page, address, width, fits) {
  await page.goto(`${address}/?vue=trajets&depuis=1701&jusqua=1800&branche=I0003`)
  await counted(page, 'au XVIIIe siècle')
  await settled(page)
  await fits('the trips')
  for (const one of await page.locator('.centuries > button, .centuries .pill, .zoom').all()) {
    const box = await one.boundingBox()
    assert.ok(box.x >= 0 && box.x + box.width <= width, `a control of the trips is cut at ${width}`)
  }
  // Both ends of the branch are on the part of the map that is left.
  await page.waitForTimeout(500)
  for (const name of [/^Valbrume/, /^Sainte-Orline/]) assert.ok(await onTop(badge(page, name)), `${name} is hidden at ${width}`)
  // Lying down, the controls are not over each other either.
  await page.setViewportSize({ width: 844, height: width })
  for (const name of ['Carte', 'Trajets', 'Détails', 'Siècle suivant']) {
    const one = page.getByRole('button', { name, exact: true })
    assert.ok(await onTop(one), `${name} is hidden on a phone lying down, ${width} high`)
  }
  await page.setViewportSize({ width, height: 780 })
  await legend(page).getByRole('button', { name: 'Détails' }).tap()
  await place(page, 'Trajets').getByRole('button', { name: /^Valbrume → Sainte-Orline/ }).tap()
  const line = place(page, 'Valbrume → Sainte-Orline')
  assert.equal(await line.evaluate((one) => one.scrollWidth), width)
  await line.getByRole('button', { name: 'Voir sur la carte' }).tap()
  await line.waitFor({ state: 'detached' })
  await badge(page, /^Valbrume/).waitFor()
}

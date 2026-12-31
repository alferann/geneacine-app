/**
 * The chronology of the invented family: each fact once, the record of each sentence, and
 * the way back to the same year.
 */
import assert from 'node:assert/strict'

export async function checkTimeline(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  const page = await open({ ...COMPUTER, ...still })
  await once(page, address)
  await records(page, address)
  await twoWeddings(page, address)
  await wayBack(page, address)
  await following(page, address)
  await centuries(page, address)
  await troubles(page, address)
  await thousands(page, address)
  await fits(page, address)
  await onPhones(await open({ ...PHONE, ...still }), address)
  await lyingDown(await open({ ...PHONE, viewport: { width: 844, height: 390 }, ...still }), address)
  await backFromLine(page, address)
  await page.close()
}

const API = '**/api/chronology*'
const waitAddress = (page, asked) => page.waitForURL((url) => url.search === asked)
const answer = (page) => page.evaluate(async () => (await fetch('/api/chronology')).json())
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const viewer = (page) => page.getByRole('dialog', { name: 'Visionneuse' })
/** The line of a fact, or the card of a story, once the page has stopped there. */
async function at(page, address, moment, more = '') {
  await page.goto(`${address}/?vue=chronologie&moment=${moment}${more}`)
  await page.locator('[data-day]').first().waitFor()
  await rest(page)
}
/** Until nothing moves any more. */
const rest = (page) =>
  page.evaluate(async () => {
    for (let same = 0, last = NaN; same < 10; ) {
      await new Promise(requestAnimationFrame)
      const now = scrollY + document.documentElement.scrollHeight
      same = now === last ? same + 1 : 0
      last = now
    }
  })
const story = (page, name) => page.getByRole('article').filter({ has: page.getByRole('heading', { name, exact: true }) })

/** From the top to the end: every fact of the family, in its order, and nothing twice. */
async function once(page, address) {
  await page.getByRole('button', { name: 'Lieux' }).click()
  await page.getByRole('button', { name: 'Chronologie' }).click()
  await waitAddress(page, '?vue=chronologie')
  await page.locator('.fact').first().waitFor()
  const found = await answer(page)
  const seen = await page.evaluate(async () => {
    const seen = new Map()
    let stories = 0
    for (;;) {
      for (const one of document.querySelectorAll('[data-day]')) {
        const text = one.innerText
        if (seen.has(one)) continue
        seen.set(one, one.querySelector('.fact') && text)
        if (one.querySelector('article')) stories++
      }
      const before = scrollY
      scrollBy(0, 600)
      for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame)
      if (scrollY === before) return { facts: [...seen.values()].filter(Boolean), stories }
    }
  })
  // What was drawn again on the way is another element: only the last ones are compared.
  assert.ok(seen.facts.length >= found.facts.length + found.undated.length, `${seen.facts.length} facts`)
  assert.ok(seen.stories >= found.stories.length)
  const wedding = found.events.find(({ id }) => id === 'E0710')
  const names = wedding.people.map(({ person }) => `${found.people[person].given} ${found.people[person].surname}`)
  const told = seen.facts.filter((text) => text.includes('Mariage') && names.every((name) => text.includes(name)))
  assert.equal(new Set(told).size, 1, 'a wedding is there for each of the two')
  // What has no date has a place of its own, at the end.
  await page.getByRole('heading', { name: `Sans date ${found.undated.length} événements` }).waitFor()
  for (const word of ['Vers ', 'Avant ', 'Après ']) assert.ok(seen.facts.some((text) => text.toLowerCase().includes(word.toLowerCase())), word)
  await page.getByText(`${found.apart} personnes de l’arbre n’y sont pas`).waitFor()
  assert.deepEqual(page.errors, [])
}

/** Every sentence of these stories says what proves it, or that nothing does. */
async function records(page, address) {
  await page.goto(`${address}/?vue=chronologie`)
  const found = await answer(page)
  let [pictures, sources, nothing] = [0, 0, 0]
  for (const id of ['I0007', 'I0036', 'I0099', 'I0009']) {
    const { people, sentences } = found.stories.find(({ people }) => people.length === 1 && found.people[people[0]].id === id)
    await at(page, address, `recit~${id}`)
    const { given, surname } = found.people[people[0]]
    const card = story(page, `${given} ${surname}`)
    const signs = card.locator('.told button:not(.link)')
    assert.equal(await signs.count(), sentences.length)
    for (const [i, { event }] of sentences.entries()) {
      const { citations, documents } = found.events[event]
      const cited = citations.map((one) => found.citations[one])
      const images = [...new Set([...cited.flatMap((one) => one.documents), ...documents])]
      const before = await page.evaluate(() => scrollY)
      await signs.nth(i).click()
      if (images.length === 1 && cited.every((one) => one.documents.length)) {
        await viewer(page).waitFor()
        assert.equal(new URL(page.url()).searchParams.get('document'), found.documents[images[0]].id)
        await page.keyboard.press('Escape')
        await focused(page, signs.nth(i))
        assert.equal(await page.evaluate(() => scrollY), before, 'the page moved')
        pictures++
        continue
      }
      const said = card.locator('.said')
      await said.locator('p').first().waitFor()
      const text = await said.innerText()
      for (const { source, page: where } of cited) assert.ok(text.includes(`${found.sources[source].title}, ${where}`), text)
      for (const image of images) assert.ok(text.includes(found.documents[image].title), text)
      if (cited.length) sources++
      else {
        assert.equal(text, 'Aucun acte ni aucune source pour ce fait dans l’arbre.')
        nothing++
      }
      assert.equal(await viewer(page).count(), 0)
      await signs.nth(i).click()
      await said.locator('p').first().waitFor({ state: 'detached' })
    }
  }
  assert.ok(pictures >= 2 && sources && nothing, `${pictures} pictures, ${sources} sources, ${nothing} without any`)

  // Two dates that contradict each other are together, on the line and in the story.
  await at(page, address, 'recit~I0007')
  const birth = page.locator('.fact').filter({ hasText: 'Une autre version' })
  assert.match(await birth.innerText(), /14 février 1901[^]+Valbrume[^]+Une autre version ne dit pas la même chose[^]+1898[^]+Pontvermeil/)
  const card = story(page, 'Barnabé Valombre')
  await card.getByText('Selon une autre version').waitFor()
  // And a doubtful link is said, with the two that it ties.
  await card.getByText('Lien probable').click()
  await card.getByText('tient à un maillon seulement probable').waitFor()
  assert.deepEqual(page.errors, [])
}

/** The same person, wed twice: each wedding has its own source. */
async function twoWeddings(page, address) {
  const found = await answer(page)
  const wed = found.events.find(({ id }) => id === 'E0604')
  const second = { ...wed, id: 'E9999', date: '1970', day: '1970-01-01', from: '1970-01-01', to: '1970-12-31', documents: [] }
  const where = found.citations.length
  found.citations.push({ source: 0, page: 'premier mariage', doubtful: false, documents: [] })
  found.citations.push({ source: 1, page: 'second mariage', doubtful: true, documents: [] })
  Object.assign(wed, { citations: [where], documents: [] })
  second.citations = [where + 1]
  found.events.push(second)
  found.facts.splice(found.facts.findIndex(([first]) => found.events[first].day > second.day), 0, [found.events.length - 1])
  const [firmin] = wed.people
  found.stories = found.stories.filter(({ people }) => people.join() !== `${firmin.person}`)
  found.stories.push({
    people: [firmin.person], day: wed.day, doubt: null,
    sentences: [{ event: found.events.indexOf(wed), pieces: ['Il se marie.'] }, { event: found.events.length - 1, pieces: ['Il se remarie.'] }],
  })
  await page.route(API, (route) => route.fulfill({ json: found }))
  await at(page, address, `recit~${found.people[firmin.person].id}`)
  const card = page.getByRole('article').filter({ hasText: 'Il se remarie.' })
  for (const [i, said] of ['premier mariage', 'second mariage'].entries()) {
    await card.getByRole('button', { name: 'La source' }).nth(i).click()
    await card.locator('.said').getByText(said).waitFor()
    assert.equal(await card.locator('.said .citation').count(), 1)
  }
  await card.getByText('Notée peu fiable').waitFor()
  await page.unroute(API)
}

/** The same record proves several facts: closing it gives back the one that was read. */
async function wayBack(page, address) {
  await at(page, address, 'E0069')
  const line = page.locator('.fact').filter({ hasText: '3 mai 1853' })
  const picture = line.getByRole('button', { name: /^Ouvrir : / })
  await page.mouse.wheel(0, -260)
  await rest(page)
  const where = () => line.evaluate((one) => Math.round(one.getBoundingClientRect().top))
  const before = await where()
  await picture.click()
  await viewer(page).waitFor()
  await waitAddress(page, '?vue=chronologie&document=O0003&moment=E0069')
  await page.getByRole('button', { name: 'Fermer la visionneuse' }).click()
  await focused(page, picture)
  assert.equal(await where(), before)
  await page.goBack()
  await viewer(page).waitFor()
  await page.goBack()
  await focused(page, picture)
  assert.equal(await where(), before)

  // After a reload too, though nothing else remembers it.
  await picture.click()
  await viewer(page).waitFor()
  await page.reload()
  await viewer(page).waitFor()
  await rest(page)
  await page.keyboard.press('Escape')
  await focused(page, line.getByRole('button').first())
  assert.ok((await where()) >= 0 && (await where()) < 600, `at ${await where()}`)

  // Somebody, then a place: the line that was read does not move, though the page is narrower.
  for (const width of [1600, 1100]) {
    await page.setViewportSize({ width, height: 900 })
    await at(page, address, 'E0069')
    for (const [name, panel] of [['Mélanie Quatrevignes', 'Mélanie Quatrevignes'], ['Sainte-Orline', 'Sainte-Orline']]) {
      const pressed = line.getByRole('button', { name })
      const top = await where()
      await pressed.click()
      await focused(page, page.getByRole('dialog', { name: panel }))
      await rest(page)
      assert.ok(Math.abs((await where()) - top) < 3, `from ${top} to ${await where()} behind ${panel}, at ${width}`)
      await page.keyboard.press('Escape')
      await focused(page, pressed)
      await rest(page)
      assert.ok(Math.abs((await where()) - top) < 3, `from ${top} to ${await where()} after ${panel}, at ${width}`)
    }
  }
  await page.setViewportSize({ width: 1600, height: 1000 })
  assert.deepEqual(page.errors, [])
}

const count = async (page) => Number(/(\d+) événements?/.exec(await page.locator('.about [role=status]').innerText())[1])

/** One of the four branches, or the line of somebody, from their panel. */
async function following(page, address) {
  await at(page, address, 'E0069')
  const all = await count(page)
  const choice = page.getByRole('button', { name: 'Suivre : Toute la famille' })
  await choice.focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: 'Suivre : Branche de Firmin Valombre' }).and(page.locator(':focus')).waitFor()
  await page.getByRole('status').getByText('Branche de Firmin Valombre').waitFor()
  assert.ok((await count(page)) < all)
  await rest(page)
  // At the same year.
  assert.equal(await page.getByRole('button', { name: /^Aller au siècle/ }).innerText(), 'XIXe siècle')
  await page.getByRole('button', { name: 'Voir toute la famille' }).click()
  await waitAddress(page, '?vue=chronologie&moment=E0069')
  await focused(page, page.getByRole('heading', { name: 'Chronologie' }))
  assert.equal(await count(page), all)

  for (const from of ['/?personne=I0007', '/?vue=chronologie&personne=I0007']) {
    await page.goto(address + from)
    await page.getByRole('dialog').getByRole('button', { name: 'Sa lignée' }).click()
    await waitAddress(page, '?vue=chronologie&branche=I0007')
    await page.getByRole('status').getByText('Lignée de Barnabé Valombre').waitFor()
    await focused(page, page.getByRole('heading', { name: 'Chronologie' }))
  }
  const line = await count(page)
  assert.ok(line > 5 && line < all, `${line} facts`)
  // It is there already.
  await page.goto(`${address}/?vue=chronologie&branche=I0007&personne=I0007`)
  await page.getByRole('dialog').getByRole('button', { name: 'Centrer ici' }).waitFor()
  assert.equal(await page.getByRole('button', { name: 'Sa lignée' }).count(), 0)
  // Somebody that nothing ties to the family: only a lead.
  await page.goto(`${address}/?vue=chronologie&branche=ailleurs`)
  await page.getByText('Personne non reliée à la famille : 0 événement').waitFor()
  await page.getByRole('heading', { name: 'Rien à montrer' }).waitFor()
  assert.deepEqual(page.errors, [])
}

/** From one century to another, without the mouse, and the years of the map. */
async function centuries(page, address) {
  await page.goto(`${address}/?vue=chronologie`)
  await page.locator('.fact').first().waitFor()
  const button = page.getByRole('button', { name: /^Aller au siècle/ })
  await button.focus()
  await page.keyboard.press('Enter')
  for (const name of ['XVIIe siècle', 'XVIIIe siècle', 'XIXe siècle', 'XXe siècle', 'XXIe siècle', 'Sans date']) {
    await page.keyboard.press('ArrowDown')
    await page.getByRole('radio', { name, exact: true, checked: true }).waitFor()
    await rest(page)
    const { y } = await page.getByRole('heading', { name: new RegExp(`^${name} `) }).boundingBox()
    assert.ok(y >= 60 && y < 1000, `${name} is at ${y}`)
    assert.equal(await button.innerText(), name)
  }
  for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowUp')
  await page.keyboard.press('Enter')
  await focused(page, page.getByRole('heading', { name: /^XIXe siècle/ }))
  await rest(page)
  // The keys go on from there.
  await page.keyboard.press('Tab')
  const day = await page.evaluate(() => document.activeElement.closest('[data-day]').dataset.day)
  assert.match(day, /^18/)

  // The years chosen on the map are those of the chronology.
  await page.goto(`${address}/?vue=liste&depuis=1701&jusqua=1800`)
  await page.getByRole('button', { name: 'Chronologie' }).click()
  await waitAddress(page, '?vue=chronologie&depuis=1701&jusqua=1800')
  await page.getByRole('status').getByText(/événements, 1701 – 1800/).waitFor()
  await page.getByRole('button', { name: 'Période : XVIIIe siècle' }).waitFor()
  await page.getByRole('button', { name: 'Voir toute la famille, toutes les années' }).click()
  await waitAddress(page, '?vue=chronologie')
  assert.deepEqual(page.errors, [])
}

async function troubles(page, address) {
  await page.route(API, (route) => route.fulfill({ status: 503, json: { detail: 'L’arbre ne peut pas être lu.' } }))
  await page.goto(`${address}/?vue=chronologie`)
  await page.getByRole('heading', { name: 'L’arbre ne peut pas être lu.' }).waitFor()
  await page.unroute(API)
  await page.getByRole('button', { name: 'Réessayer' }).press('Enter')
  await focused(page, page.getByRole('heading', { name: 'Chronologie' }))
  page.errors.length = 0

  // The places come on their own: one is asked for before they could.
  await page.route('**/api/places', (route) => route.fulfill({ status: 503, json: { detail: 'L’arbre ne peut pas être lu.' } }))
  await page.goto(`${address}/?vue=chronologie`)
  await page.locator('.fact').first().getByRole('button', { name: 'Valbrume' }).click()
  await page.getByRole('alert').getByText('L’arbre ne peut pas être lu.').waitFor()
  await page.unroute('**/api/places')
  await page.getByRole('alert').getByRole('button', { name: 'Réessayer' }).click()
  await focused(page, page.getByRole('dialog', { name: 'Valbrume' }))
  page.errors.length = 0

  const found = await answer(page)
  const nothing = Object.fromEntries(Object.keys(found).map((name) => [name, []]))
  await page.route(API, (route) => route.fulfill({ json: { ...nothing, centre: null, apart: 0 } }))
  await page.goto(`${address}/?vue=chronologie`)
  await page.getByRole('heading', { name: 'Aucun événement' }).waitFor()
  assert.equal(await page.locator('footer').count(), 0)
  await page.unroute(API)
  assert.deepEqual(page.errors, [])
}

/** 1,500 people with four facts and a story each, and the same of one that a file made huge. */
function large() {
  const PEOPLE = 1500
  const found = {
    centre: 0, apart: 0, untold: 3, doubts: [], branches: [], places: [{ id: 'P1', label: 'Valbrume, Haute-Vienne' }],
    people: [], events: [], facts: [], undated: [], stories: [], citations: [],
    documents: [{ id: 'O0003', title: 'Page de registre paroissial', missing: false }],
    sources: [{ id: 'S1', title: 'Registres de Valbrume', documents: [] }],
  }
  for (let i = 0; i < PEOPLE; i++) {
    found.people.push({ id: `I${i}`, sex: 'M', given: 'Anselme', surname: `Tisserel ${i}`, years: '', branches: [i % 4], parents: [], doubt: null })
    const born = 1600 + Math.floor((i * 380) / PEOPLE)
    const own = ['Birth', 'Occupation', 'Marriage', 'Death'].map((type, step) => {
      const day = `${born + step * 20}-05-03`
      found.citations.push({ source: 0, page: `vue ${i}`, doubtful: false, documents: step ? [] : [0] })
      found.events.push({
        id: `E${i}-${step}`, type, date: `3 mai ${born + step * 20}`, day, from: day, to: day, place: 0, description: step === 1 ? 'Meunier' : '',
        proof: 'prouve', people: [{ person: i, role: 'Primary' }], citations: [found.citations.length - 1], documents: [],
      })
      return found.events.length - 1
    })
    found.stories.push({
      people: [i], day: `${born}-05-03`, doubt: null,
      sentences: own.map((event) => ({ event, pieces: ['Le 3 mai, ', { person: i, text: 'Anselme' }, ' est cité à ', { place: 0, text: 'Valbrume' }, '.'] })),
    })
  }
  const [first] = found.events
  found.stories[0].sentences = Array.from({ length: 3000 }, (_, i) => ({ event: i, pieces: [`Phrase ${i}.`] }))
  first.people = found.people.map((_, person) => ({ person, role: 'Primary' }))
  first.citations = found.citations.map((_, i) => i)
  found.facts = found.events.map((_, i) => i).sort((a, b) => (found.events[a].day < found.events[b].day ? -1 : 1)).map((i) => [i])
  return found
}

/** It scrolls without a jolt: only what is near the screen is drawn. */
async function thousands(page, address) {
  await page.route(API, (route) => route.fulfill({ json: large() }))
  await page.goto(`${address}/?vue=chronologie`)
  await page.getByRole('status').getByText('6000 événements').waitFor()
  await page.getByText('3 récits de plus seraient trop longs').waitFor()
  await page.locator('.fact').first().waitFor()
  await rest(page)
  const more = page.getByRole('button', { name: 'Lire 2975 autres phrases' })
  await more.press('Enter')
  await focused(page, page.getByRole('article').first().locator('.told button').nth(25))
  await page.getByRole('button', { name: 'Lire 2875 autres phrases' }).waitFor()
  await page.reload()
  await page.locator('.fact').first().waitFor()
  await rest(page)
  const took = await page.evaluate(async () => {
    const frames = []
    let [last, most] = [performance.now(), 0]
    const next = async () => {
      await new Promise(requestAnimationFrame)
      frames.push(performance.now() - last)
      last = performance.now()
    }
    await next()
    frames.length = 0
    // As a fast finger: three screens a second.
    for (let i = 0; i < 400; i++) {
      scrollBy(0, 50)
      await next()
      if (i % 20 === 0) most = Math.max(most, document.querySelectorAll('main *').length)
    }
    const moving = frames.splice(0).sort((a, b) => a - b)
    // The bar of the browser, dragged from one end to the other.
    let blank = 0
    for (let i = 1; i <= 20; i++) {
      scrollTo(0, (document.documentElement.scrollHeight * i) / 21)
      for (let j = 0; j < 4; j++) await next()
      const boxes = [...document.querySelectorAll('[data-day]')].map((one) => one.getBoundingClientRect())
      if (!boxes.some(({ top, bottom }) => top < innerHeight / 2 && bottom > innerHeight / 4)) blank++
    }
    return { half: moving[200], late: moving[380], worst: moving.at(-1), jump: Math.max(...frames), blank, most }
  })
  console.log(
    `1500 people: ${took.half.toFixed(0)} ms a frame, ${took.late.toFixed(0)} for the slowest of twenty, ${took.worst.toFixed(0)} at worst;` +
      ` ${took.jump.toFixed(0)} at worst from one end to the other; ${took.most} elements`,
  )
  assert.ok(took.most < 12_000, `${took.most} elements are drawn`)
  assert.ok(took.half < 60, `${took.half} ms a frame`)
  assert.equal(took.blank, 0, 'the page stays blank')
  assert.deepEqual(page.errors, [])
  await page.unroute(API)
}

/** Nothing of the bars is over something else, nor out of the screen. */
async function fits(page, address) {
  for (const path of ['/?vue=chronologie', '/?vue=chronologie&personne=I0007', '/?vue=liste&lieu=P0001']) {
    await page.goto(address + path)
    await page.locator('footer .pill').first().waitFor()
    if (!path.endsWith('chronologie')) await page.getByRole('dialog').waitFor()
    for (let width = 320; width <= 1920; width += 20) {
      await page.setViewportSize({ width, height: 800 })
      const bad = await page.evaluate(async () => {
        for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame)
        if (document.querySelector('nav').closest('[inert]')) return []
        const wide = document.documentElement.scrollWidth > innerWidth ? ['the page'] : []
        const shown = [...document.querySelectorAll('header button, header h1, .bar button')].filter((one) => one.getClientRects().length)
        return shown
          .filter((one) => {
            const { left, right, top, height } = one.getBoundingClientRect()
            const seen = (x) => one.contains(document.elementFromPoint(x, top + height / 2))
            // The title lets the mouse through.
            const over = one.matches('h1') ? shown.some((two) => two !== one && two.getBoundingClientRect().left < right && two.closest('header')) : ![left + 8, right - 8].every(seen)
            return left < 0 || right > innerWidth || over
          })
          .map((one) => one.getAttribute('aria-label') ?? one.textContent.trim())
          .concat(wide)
      })
      assert.deepEqual(bad, [], `${path} at ${width}`)
    }
  }
  await page.setViewportSize({ width: 1600, height: 1000 })
}

async function onPhones(page, address) {
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 780 })
    await at(page, address, 'recit~I0007')
    const card = story(page, 'Barnabé Valombre')
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width)
    await card.getByRole('button', { name: 'La source' }).first().tap()
    await card.locator('.said strong').waitFor()
    const where = () => card.evaluate((one) => Math.round(one.getBoundingClientRect().top))
    const before = await where()
    // The panel is over all of the page.
    await card.getByRole('button', { name: 'Apolline Tisserel' }).tap()
    const panel = page.getByRole('dialog', { name: 'Apolline Tisserel' })
    await panel.waitFor()
    assert.equal(await panel.evaluate((one) => one.scrollWidth), width)
    await panel.getByRole('button', { name: 'Fermer' }).tap()
    await focused(page, card.getByRole('button', { name: 'Apolline Tisserel' }))
    assert.equal(await where(), before)
    for (const name of [/^Suivre/, /^Aller au siècle/]) {
      await page.getByRole('button', { name }).tap()
      const menu = await page.locator('footer fieldset').boundingBox()
      assert.ok(menu.x >= 0 && menu.x + menu.width <= width, `a menu is cut at ${width}`)
      await page.keyboard.press('Escape')
    }
    assert.deepEqual(page.errors, [])
  }
  await page.close()
}

/** On a phone lying down, two bars leave little: what was read is still between them. */
async function lyingDown(page, address) {
  await at(page, address, 'E0069')
  const picture = page.locator('.fact').filter({ hasText: '3 mai 1853' }).getByRole('button', { name: /^Ouvrir : / })
  const { y } = await picture.boundingBox()
  await picture.tap()
  await viewer(page).waitFor()
  await page.goBack()
  await focused(page, picture)
  assert.equal((await picture.boundingBox()).y, y)
  assert.ok(y > 60 && y < 300, `at ${y}`)
  for (const name of [/^Suivre/, /^Aller au siècle/]) {
    await page.getByRole('button', { name }).tap()
    const menu = await page.locator('footer fieldset').boundingBox()
    assert.ok(menu.x >= 0 && menu.y >= 0 && menu.x + menu.width <= 844, `a menu is cut: ${JSON.stringify(menu)}`)
    await page.keyboard.press('Escape')
  }
  assert.deepEqual(page.errors, [])
  await page.close()
}

/** From somebody to their line, and Back: their panel, then the fact that was read. */
async function backFromLine(page, address) {
  await at(page, address, 'E0069')
  const line = page.locator('.fact').filter({ hasText: '3 mai 1853' })
  await line.getByRole('button', { name: 'Mélanie Quatrevignes' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Sa lignée' }).click()
  await page.getByRole('status').getByText('Lignée de Mélanie Quatrevignes').waitFor()
  await rest(page)
  await page.goBack()
  await page.getByRole('dialog', { name: 'Mélanie Quatrevignes' }).waitFor()
  await rest(page)
  await page.keyboard.press('Escape')
  await page.getByRole('dialog').waitFor({ state: 'detached' })
  await rest(page)
  const { y } = await line.boundingBox()
  assert.ok(y >= 0 && y < 600, `the fact that was read is at ${y}`)
  const has = await page.evaluate(() => document.activeElement.closest('[data-day]')?.dataset.day)
  assert.equal(has, '1853-05-03', 'the keys are not where they were')
}

/**
 * Uses the fan in the installed Google Chrome, as its user would.
 *
 *   node browser/try.mjs ADDRESS PART             one part of the check, fails when something is wrong
 *   node browser/try.mjs ADDRESS --speed          images per second, on a large invented tree
 *   node browser/try.mjs ADDRESS --pictures DIR   the pictures of the sheets
 *
 * scripts/browser.sh starts the application on the invented family and calls it.
 */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { checkClimb } from './climb.mjs'
import { checkDocuments } from './documents.mjs'
import { checkDoubts } from './doubts.mjs'
import { checkEditing } from './editing.mjs'
import { checkFacts } from './facts.mjs'
import { checkFiling } from './filing.mjs'
import { checkFlow } from './flow.mjs'
import { checkGaps } from './gaps.mjs'
import { invent } from './invent.mjs'
import { checkLeads } from './leads.mjs'
import { checkLinks } from './links.mjs'
import { checkNews } from './news.mjs'
import { checkOdd } from './odd.mjs'
import { checkColours, checkOrigins } from './origins.mjs'
import { checkPanel } from './panel.mjs'
import { checkPlaces, checkReach } from './places.mjs'
import { checkPortraits, invented } from './portraits.mjs'
import { checkReading } from './reading.mjs'
import { checkResearch } from './research.mjs'
import { checkTheme } from './theme.mjs'
import { checkTimeline } from './timeline.mjs'

const [address, mode, folder] = process.argv.slice(2)
const COMPUTER = { viewport: { width: 1600, height: 1000 } }
const PHONE = {
  viewport: { width: 390, height: 844 },
  deviceScaleFactor: 3,
  hasTouch: true,
  isMobile: true,
}

const SCREENS = { COMPUTER, PHONE }
/** Each on a tree of its own: scripts/browser.sh runs them side by side. */
const PARTS = {
  fan: async () => {
    await checkFan()
    await checkLeads(open, SCREENS)
    await checkDoubts(open, address, SCREENS)
    await checkFacts(open, address, SCREENS)
    await checkColours(open, address, SCREENS)
  },
  flow: () => checkFlow(open, address, SCREENS),
  person: async () => {
    await checkOdd(open, address, SCREENS)
    await checkPanel(open, address, SCREENS)
    await checkOrigins(open, address, SCREENS)
  },
  editing: async () => {
    await checkFiling(open, address, SCREENS)
    await checkEditing(open, address, SCREENS)
  },
  documents: async () => {
    await checkLinks(open, address, SCREENS)
    await checkDocuments(open, address, SCREENS)
  },
  reading: () => checkReading(open, address, SCREENS),
  portraits: () => checkPortraits(open, address, SCREENS),
  places: () => checkPlaces(open, address, SCREENS),
  timeline: () => checkTimeline(open, address, SCREENS),
  reach: () => checkReach(open, address, SCREENS),
  theme: () => checkTheme(open, address, SCREENS),
  news: () => checkNews(open, address, SCREENS),
  research: async () => {
    await checkResearch(open, address, SCREENS)
    await checkGaps(open, address, SCREENS)
    await checkClimb(open, address, SCREENS)
  },
}

const browser = await chromium.launch({ channel: 'chrome' })
try {
  if (mode === '--speed') await speed()
  else if (mode === '--pictures') await pictures()
  else {
    const start = Date.now()
    if (mode !== 'news') await seeNews()
    await PARTS[mode]()
    console.log(`${mode}: ${Math.round((Date.now() - start) / 1000)} s`)
  }
} catch (error) {
  // A wait that ends says what it wanted, not what was there instead.
  for (const page of browser.contexts().flatMap((one) => one.pages())) {
    const shown = await page.locator('body').innerText({ timeout: 5000 }).catch(() => 'nothing to read')
    console.error(`On the screen of ${page.url()}:\n${shown.slice(0, 1500)}\n`)
  }
  throw error
} finally {
  await browser.close()
}

async function open(options, tree, path = '') {
  const page = await browser.newPage(options)
  // Without a graphics card, a map drawn by another part takes the whole machine.
  page.setDefaultTimeout(90_000)
  page.errors = []
  page.on('pageerror', (error) => page.errors.push(error.message))
  page.on('console', (message) => message.type() === 'error' && page.errors.push(message.text()))
  if (tree) {
    await invented(page)
    await page.route('**/api/ancestry*', (route) => route.fulfill({ json: tree }))
    await page.route('**/api/news*', (route) => route.fulfill({ json: nothingNew(tree.fresh) }))
    await page.route('**/api/person*', (route) => {
      const id = new URL(route.request().url()).searchParams.get('id')
      return route.fulfill({ json: nothingMore(tree.people.find((one) => one.id === id)) })
    })
    await page.route('**/api/origins/person*', (route) => {
      const id = new URL(route.request().url()).searchParams.get('id')
      return route.fulfill({ json: unknownOrigins(tree.people.find((one) => one.id === id)) })
    })
    await page.route('**/api/fun-facts*', (route) => route.fulfill({ json: factsOf(tree.people) }))
    await page.route('**/api/gaps/person*', (route) => {
      const id = new URL(route.request().url()).searchParams.get('id')
      return route.fulfill({ json: { id, living: false, gaps: {}, facts: [], counts: {}, noted: false, tries: [], waiting: [], searches: [] } })
    })
  }
  await page.goto(address + path)
  await page.getByLabel('Mot de passe').fill('famille fictive')
  await page.keyboard.press('Enter')
  await page.locator('canvas, .flow, main h2').first().waitFor({ state: 'attached' })
  // The fonts, then the first image.
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(300)
  return page
}

/** Until the sheet of what is new was seen, it opens over all that the others try. */
async function seeNews() {
  const page = await open(COMPUTER)
  await page.getByRole('button', { name: 'Vu', exact: true }).click()
  await page.locator('.panel').waitFor({ state: 'detached' })
  await page.close()
}

/** Nothing to read, but somebody may shine. */
function nothingNew(people = []) {
  const none = { lines: [], sessions: [], imports: [], searched: [], waiting: [], unsaid: 0, yours: [] }
  return { mark: null, since: null, new: false, sheets: 0, counts: {}, people, ...none }
}

/** The panel of somebody of whom only the name is known. */
function nothingMore(person) {
  return {
    ...person,
    rooted: true,
    nick: '',
    names: [],
    presumed: null,
    kin: null,
    paths: { count: 0, shown: [] },
    events: [],
    undated: [],
    documents: [],
    frames: [],
    family: { parents: [], siblings: [], unions: [] },
    sources: [],
    notes: [],
    leads: { events: [], people: [] },
  }
}

/** As many remarkable facts as the server gives, all over the fan. */
function factsOf(people) {
  const some = people.slice(1).filter((_, i) => i % Math.ceil(people.length / 60) === 0)
  const facts = some.map(({ id }, person) => ({
    id: `longevite~${id}~`,
    person,
    people: [person],
    title: ['A vécu 102 ans'],
    said: [['C’est un calcul.'], ['C’est rare.']],
    events: [],
    links: [],
    proof: 'probable',
    doubt: null,
    state: null,
  }))
  return { facts, events: [], doubts: [], people: some, citations: [], sources: [], documents: [] }
}

/** Nobody noted where they were born. */
function unknownOrigins({ father, mother, ...person }) {
  const end = { person: 0, share: 1, solid: 0, paths: 1, why: 'nothing', dead: false, role: null, place: '', date: '', birth: null }
  return { named: true, born: null, moved: false, adopted: false, shares: [], unknown: { share: 1, ends: [end] }, people: [person] }
}

async function checkFan() {
  const page = await open({ ...COMPUTER, reducedMotion: 'reduce' })
  const said = page.locator('p[aria-live]')
  const zoom = page.getByRole('button', { name: 'Voir tout l’éventail' })
  const card = page.getByRole('dialog')
  const name = card.getByRole('heading', { level: 2 })

  // Keyboard only: to the father, his card, then to the centre and back.
  await page.keyboard.press('Tab')
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('ArrowUp')
  assert.match(await said.textContent(), /, père, né en 1961\. Père : .+ Mère : /)
  await page.keyboard.press('Enter')
  const father = await name.textContent()
  await page.keyboard.press('Escape')
  await page.keyboard.press('ArrowUp')
  assert.match(await said.textContent(), /, grand-père paternel, /)
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  await card.and(page.locator(':focus')).waitFor()
  // To close it, his portrait, why he may be alive, then to put him at the centre.
  for (let i = 0; i < 4; i++) await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: 'Revenir à Camille' }).waitFor()
  assert.match(page.url(), /centre=I\d+$/)
  await page.reload()
  await page.getByRole('button', { name: '13 génération' }).waitFor()
  await page.goBack()
  await page.getByRole('button', { name: '14 génération' }).waitFor()
  // Back to where he was put at the centre from.
  assert.equal(await name.textContent(), father)
  await card.getByRole('button', { name: 'Fermer' }).click()

  // The mouse: the name under the pointer, closer with the wheel, a click.
  const whole = await zoom.textContent()
  await page.mouse.move(800, 640)
  await page.getByText(father, { exact: true }).waitFor()
  await page.mouse.wheel(0, -300)
  await page.waitForFunction((before) => !document.body.innerText.includes(before), whole)
  await zoom.click()
  assert.equal(await zoom.textContent(), whole)
  await page.mouse.click(800, 640)
  assert.equal(await name.textContent(), father)
  await page.keyboard.press('Escape')

  await page.getByRole('button', { name: 'Preuves' }).click()
  await page.getByText('premier lien qui casse').waitFor()
  await page.getByRole('button', { name: '14 génération' }).click()
  await page.getByText('5', { exact: true }).click()
  await page.getByRole('button', { name: '5 générations' }).waitFor()
  assert.deepEqual(page.errors, [])

  // A zoom is seen on its way, not only at its end.
  const moving = await open(COMPUTER)
  const drawn = await moving.evaluate(async () => {
    let times = new Set()
    const { clearRect } = CanvasRenderingContext2D.prototype
    CanvasRenderingContext2D.prototype.clearRect = function (...area) {
      times.add(document.timeline.currentTime)
      return clearRect.apply(this, area)
    }
    // A busy machine may have no time for a second image: one that jumps never has any.
    for (let i = 0; i < 5 && times.size < 2; i++) {
      times = new Set()
      document.querySelector('[aria-label="Agrandir"]').click()
      await new Promise((resolve) => setTimeout(resolve, 600))
    }
    return times.size
  })
  assert.ok(drawn > 1, `a zoom drew ${drawn} image(s)`)
  assert.deepEqual(moving.errors, [])

  // Back to somebody with a smaller family, while the pointer is on a far ancestor.
  await moving.goto(`${address}/?centre=I0282`)
  await moving.getByRole('button', { name: 'Revenir à vous' }).click()
  await moving.getByRole('button', { name: '14 génération' }).waitFor()
  // Until the new fan has its size, there is nobody under the pointer.
  for (let x = 800; !(await moving.locator('.tip').isVisible()); x++) {
    assert.ok(x < 850, 'nobody under the pointer')
    await moving.mouse.move(x, 300)
    await moving.waitForTimeout(20)
  }
  await moving.goBack()
  await moving.getByRole('button', { name: 'Revenir à vous' }).waitFor()
  await moving.getByRole('button', { name: '14 génération' }).waitFor({ state: 'detached' })
  assert.deepEqual(moving.errors, [])

  const full = moving.getByRole('button', { name: 'Plein écran', exact: true })
  await full.click()
  await moving.getByRole('button', { name: 'Quitter le plein écran' }).click()
  await full.waitFor()

  // The bubble on the edge of the screen. Before the others: twenty more sign-ins end this session.
  await moving.goto(address)
  await moving.locator('canvas').waitFor()
  await moving.mouse.move(700, 500)
  for (let i = 0; i < 4; i++) {
    await moving.mouse.wheel(0, -120)
    await moving.waitForTimeout(200)
  }
  // Somebody is on the edge, between two branches or not.
  for (let y = 200; !(await moving.locator('.tip').isVisible()); y += 15) {
    assert.ok(y < 900, 'nobody on the edge')
    await moving.mouse.move(3, y)
    await moving.waitForTimeout(50)
  }
  assert.ok((await moving.locator('.tip').boundingBox()).x >= 0, 'the bubble is cut')
  await moving.close()

  // Every control stays on a narrow phone.
  for (const width of [390, 360, 320]) {
    const narrow = await open({ ...PHONE, viewport: { width, height: 780 } })
    await narrow.goto(`${address}/?centre=I0002`)
    await narrow.getByRole('button', { name: 'Preuves' }).click()
    for (const bar of ['header', 'footer']) {
      let end = 0
      for (const one of await narrow.locator(`${bar} > :visible:not(.legend)`).all()) {
        const box = await one.boundingBox()
        assert.ok(box.x >= end && box.x + box.width <= width, `${await one.textContent()} is cut at ${width}`)
        end = box.x + box.width
      }
    }
    await narrow.close()
  }
}

async function speed() {
  const tree = invent()
  // As many finds as a long absence brings.
  tree.fresh = tree.people.filter((_, i) => i % 36 === 0).map((one) => one.id)
  const faces = tree.people.filter((one) => one.portrait).length
  console.log(`${tree.people.length} ancestors, 20 generations, ${faces} portraits, ${tree.fresh.length} who shine`)
  for (const [name, options] of [
    ['computer, 1600 x 1000', COMPUTER],
    ['phone, 390 x 844 at 3x', PHONE],
  ]) {
    const page = await open(options, tree)
    const { width, height } = options.viewport
    const metrics = await page.context().newCDPSession(page)
    await metrics.send('Performance.enable')
    const script = async () => {
      const found = (await metrics.send('Performance.getMetrics')).metrics
      return found.find((one) => one.name === 'ScriptDuration').value * 1000
    }
    const measure = async (what, act) => {
      const before = await script()
      const images = page.evaluate(
        () =>
          new Promise((resolve) => {
            const times = []
            const began = performance.now()
            requestAnimationFrame(function note(now) {
              times.push(now)
              if (now - began < 2000) requestAnimationFrame(note)
              else resolve(times.slice(1).map((time, i) => time - times[i]))
            })
          }),
      )
      await act()
      const gaps = (await images).sort((a, b) => a - b)
      const spent = ((await script()) - before) / gaps.length
      const mean = gaps.reduce((sum, gap) => sum + gap, 0) / gaps.length
      console.log(
        `${name} | ${what}: ${Math.round(1000 / mean)} images/s,` +
          ` 95 % under ${gaps[Math.floor(gaps.length * 0.95)].toFixed(0)} ms,` +
          ` script ${spent.toFixed(1)} ms per image`,
      )
    }
    const wheel = (by, times) => async () => {
      for (let i = 0; i < times; i++) {
        await page.evaluate(
          ([x, y, deltaY]) =>
            document
              .querySelector('canvas')
              .dispatchEvent(new WheelEvent('wheel', { deltaY, clientX: x, clientY: y, cancelable: true })),
          [width * 0.35, height * 0.42, by],
        )
        await page.waitForTimeout(100)
      }
    }
    const drag = async () => {
      await page.mouse.move(width / 2, height / 2)
      await page.mouse.down()
      for (let i = 0; i < 110; i++) {
        await page.mouse.move(width / 2 + 100 * Math.sin(i / 12), height / 2 + 60 * Math.sin(i / 9))
        await page.waitForTimeout(12)
      }
      await page.mouse.up()
    }
    await measure('at rest', async () => {})
    await measure('moving the whole fan', drag)
    await measure('zooming in', wheel(-100, 18))
    await measure('moving, close', drag)
    await measure('zooming out', wheel(100, 18))
    // The same with the bubbles: on a phone, one at the bottom.
    await page.getByRole('button', { name: 'Fun facts', exact: true }).click()
    await page.locator('[data-fact]').first().waitFor()
    await measure('at rest, with the facts', async () => {})
    await measure('moving the whole fan, with the facts', drag)
    await measure('zooming in, with the facts', wheel(-100, 18))
    await measure('moving, close, with the facts', drag)
    await measure('zooming out, with the facts', wheel(100, 18))
    await page.close()
  }
}

async function pictures() {
  const shoot = (page, name) => page.screenshot({ path: `${folder}/${name}.png` })
  const phone = await open(PHONE)
  await phone.waitForTimeout(500)
  await shoot(phone, 'nouveautes_telephone')
  const page = await open(COMPUTER)
  // Once they breathed three times.
  await page.waitForTimeout(8000)
  await shoot(page, 'nouveautes_pc')
  await page.getByRole('button', { name: /^Annuler : Firmin/ }).click()
  await page.waitForTimeout(500)
  await shoot(page, 'nouveautes_annuler_pc')
  await page.goBack()
  await page.getByRole('button', { name: 'Vu' }).click()
  await page.locator('.panel').waitFor({ state: 'detached' })
  await page.goto(`${address}/?recherches=oui`)
  await page.getByRole('heading', { name: 'En ce moment' }).waitFor()
  await page.waitForTimeout(500)
  await shoot(page, 'recherches_pc')
  await page.getByRole('button', { name: 'Ce que nous ne savons pas encore' }).click()
  await page.locator('details.branch').nth(3).locator('summary').click()
  await page.waitForTimeout(500)
  await shoot(page, 'questions_ouvertes')
  await page.goBack()
  await page.getByText('Mes consignes', { exact: true }).click()
  const told = page.getByRole('textbox', { name: 'Mes consignes' })
  await told.fill('Le registre du moulin de Valbrume est lu en entier : ne pas le reprendre.\nCommencer par les mariages de Saint-Aubin.')
  await told.scrollIntoViewIfNeeded()
  await shoot(page, 'consignes_pc')
  await page.goto(address)
  await phone.goto(address)
  await choosePortrait(page)
  await page.reload()
  await page.waitForLoadState('networkidle')
  await page.waitForTimeout(500)
  await shoot(page, 'eventail_pc')
  await page.getByRole('button', { name: 'Preuves' }).click()
  await page.waitForTimeout(600)
  await shoot(page, 'eventail_preuves_pc')
  await page.getByRole('button', { name: 'Où chercher d’abord ?' }).click()
  await shoot(page, 'maillon_faible')
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Preuves' }).click()
  await page.mouse.move(905, 455)
  for (let i = 0; i < 4; i++) {
    await page.mouse.wheel(0, -120)
    await page.waitForTimeout(250)
  }
  await page.waitForTimeout(400)
  await shoot(page, 'eventail_zoom_pc')
  await page.close()
  await phone.waitForLoadState('networkidle')
  await shoot(phone, 'eventail_telephone')

  const miller = '/?personne=I0007'
  const panel = await open(COMPUTER, null, miller)
  await panel.waitForLoadState('networkidle')
  await shoot(panel, 'fiche_histoire_pc')
  await panel.getByRole('tab', { name: 'Famille' }).click()
  await shoot(panel, 'fiche_famille_pc')
  await panel.getByRole('button', { name: 'Modifier', exact: true }).click()
  await panel.locator('[data-line]').filter({ hasText: 'Décès' }).click()
  await panel.getByLabel('Date').fill('v. 1951')
  await panel.getByText('Date comprise').waitFor()
  await shoot(panel, 'edition')
  await panel.getByRole('button', { name: 'Ne rien changer' }).click()
  await panel.getByRole('button', { name: 'Quitter', exact: true }).click()
  await panel.locator('[data-line]').filter({ hasText: 'Garder confidentielle' }).click()
  await panel.locator('form').getByRole('button', { name: 'Garder confidentielle' }).click()
  await panel.getByRole('img', { name: 'fiche confidentielle' }).waitFor()
  await panel.waitForTimeout(400)
  await shoot(panel, 'confidentiel')
  await panel.getByRole('button', { name: 'Terminé' }).click()
  await panel.keyboard.press('Escape')
  const origins = await open(COMPUTER, null, '/?personne=I0000')
  await origins.getByRole('button', { name: /^Couleurs/ }).click()
  await origins.getByText('Par origine').click()
  await origins.getByRole('list', { name: 'Couleurs des origines' }).waitFor()
  await origins.getByRole('region', { name: 'Origines' }).getByRole('button', { name: /^Limousin/ }).click()
  await origins.mouse.move(5, 5)
  await origins.waitForTimeout(600)
  await shoot(origins, 'origines')
  await origins.close()
  for (const [one, name] of [[panel, 'recherche_pc'], [phone, 'recherche_telephone']]) {
    await one.getByRole('button', { name: 'Rechercher' }).click()
    await one.getByRole('combobox').fill('tisserel')
    await one.getByRole('option').first().waitFor()
    await one.waitForTimeout(300)
    await shoot(one, name)
  }
  await phone.goto(address + miller)
  await phone.getByRole('tab').first().waitFor()
  await phone.waitForTimeout(500)
  await shoot(phone, 'fiche_telephone')

  for (const [one, name, path] of [
    [panel, 'documents_galerie_pc', '/?vue=documents'],
    [panel, 'documents_index_pc', '/?vue=index&tri=titre'],
    [panel, 'visionneuse_pc', '/?vue=documents&document=O0011'],
    [panel, 'visionneuse_deux_pc', '/?vue=documents&document=O0009&avec=O0010'],
    [phone, 'documents_telephone', '/?vue=documents'],
    [phone, 'visionneuse_telephone', '/?vue=documents&document=O0001'],
    [panel, 'carte_pc', '/?vue=lieux'],
    [panel, 'carte_lieu_pc', '/?vue=lieux&lieu=P0001&depuis=1700&jusqua=1900'],
    [panel, 'carte_liste_pc', '/?vue=liste'],
    [phone, 'carte_telephone', '/?vue=lieux'],
    [phone, 'carte_lieu_telephone', '/?vue=lieux&lieu=P0001'],
    [panel, 'migrations', '/?vue=trajets&trajet=lignee~P0003~P0007'],
    [panel, 'chronologie', '/?vue=chronologie&moment=recit~I0007'],
    [phone, 'chronologie_telephone', '/?vue=chronologie&moment=recit~I0007'],
    [panel, 'flux', '/?vue=flux'],
    [phone, 'flux_telephone', '/?vue=flux'],
    [phone, 'migrations_telephone', '/?vue=trajets&depuis=1701&jusqua=1800'],
  ]) {
    await one.goto(address + path)
    await one.waitForLoadState('networkidle')
    // The background of the map comes after its badges, and it moves to show the trips.
    await one.locator('[aria-busy=true]').waitFor({ state: 'detached' })
    await one.waitForTimeout(800)
    await shoot(one, name)
  }
  const night = await open({ ...COMPUTER, colorScheme: 'dark' }, null, miller)
  await night.waitForLoadState('networkidle')
  await night.getByRole('button', { name: 'Menu', exact: true }).click()
  await night.waitForTimeout(500)
  await shoot(night, 'theme_sombre')
  for (const [one, name] of [[panel, 'lecture_actes'], [phone, 'lecture_telephone']]) {
    await one.goto(`${address}/?vue=documents&document=O0003`)
    await one.getByRole('button', { name: 'Lecture', exact: true }).click()
    // The second doubt: a word inside a line.
    for (let i = 0; i < 2; i++) await one.getByRole('button', { name: /^Doute suivant/ }).click()
    await one.waitForLoadState('networkidle')
    await one.waitForTimeout(300)
    await shoot(one, name)
  }
  for (const [one, where] of [[panel, 'pc'], [phone, 'telephone']]) {
    await one.goto(`${address}/?personne=I0000`)
    await one.getByRole('button', { name: 'Changer la photo' }).click()
    await one.waitForLoadState('networkidle')
    await one.waitForTimeout(300)
    await shoot(one, `portrait_choix_${where}`)
    await one.locator('dialog li [aria-current]').click()
    await one.waitForLoadState('networkidle')
    await one.waitForTimeout(300)
    await shoot(one, `portrait_cadrage_${where}`)
  }
}

/** For the person at the centre, who has none in the invented family. */
async function choosePortrait(page) {
  const status = await page.evaluate(async () => {
    const frame = 'x1=11.3&y1=11&x2=88.7&y2=69'
    return (await fetch(`/api/portrait?person=I0000&document=O0000&${frame}`, { method: 'PUT' })).status
  })
  assert.equal(status, 200)
}

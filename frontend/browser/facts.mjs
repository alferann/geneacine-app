/**
 * The remarkable facts around the fan, on the invented family. The gravest is about
 * Sigurd Vaudoré (I0011), of whom a judgment is in the tree. All that is kept, hidden or
 * corrected is taken back.
 */
import assert from 'node:assert/strict'
import { falseModels } from './fakes.mjs'

const TRAITOR = 'I0011'
const GRAVE = 'Condamnation : Trois ans de travaux forcés pour trahison : volontaire, membre du parti nazi norvégien de 1940 à 1945'

const plain = (said) => said.replaceAll('\u00a0', ' ').replace(/\s+/g, ' ').trim()
const toggle = (page) => page.getByRole('button', { name: 'Fun facts', exact: true })
const bubbles = (page) => page.getByRole('group', { name: 'Fun facts' }).getByRole('button')
const bubble = (page, title) => bubbles(page).filter({ hasText: title })
const opener = (page) => page.getByRole('button', { name: 'Tout lire', exact: true })
const list = (page) => page.getByRole('dialog', { name: 'Les faits marquants' })
const card = (page, name) => page.getByRole('dialog', { name })
const status = (page, said) => page.locator('.legend').getByRole('status').getByText(said).waitFor()
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const gone = (one) => one.waitFor({ state: 'detached' })
const read = (page) => page.evaluate(async () => (await fetch('/api/fun-facts')).json())
/** They are laid when the fan is still. */
const settle = (page) => page.waitForTimeout(500)

export async function checkFacts(open, address, { COMPUTER, PHONE }) {
  const page = await open({ ...COMPUTER, reducedMotion: 'reduce' })
  await around(page)
  await closer(page, address)
  await withTheKeys(page, address)
  await sameList(page)
  await keptAndHidden(page, address)
  await corrected(page, address)
  await impossible(page, address)
  await unanswered(page, address)
  assert.deepEqual(page.errors, [])
  await page.close()
  await onPhone(await open({ ...PHONE, reducedMotion: 'reduce' }), address)
  await fromRecords(await open({ ...COMPUTER, reducedMotion: 'reduce' }), await open({ ...PHONE, reducedMotion: 'reduce' }), address)
  await somebodyKnown(await open({ ...COMPUTER, reducedMotion: 'reduce' }), await open({ ...PHONE, reducedMotion: 'reduce' }), address)
  await fromTheList(await open({ ...PHONE, reducedMotion: 'reduce' }), address)
  await sortedByAnAI(await open({ ...COMPUTER, reducedMotion: 'reduce' }), address)
  await sortSaidOnPhone(await open({ ...PHONE, reducedMotion: 'reduce' }), address)
}

/** What the sheet asks for, wherever the fan is: at most five, none over another nor on the centre. */
async function apart(page) {
  const found = await page.evaluate(() => {
    const box = (one) => {
      const { left, right, top, bottom } = one.getBoundingClientRect()
      return { left, right, top, bottom }
    }
    const dots = [...document.querySelector('.bubbles').previousElementSibling.querySelectorAll('circle')].map(box)
    return { boxes: [...document.querySelectorAll('.bubbles button')].map(box), dots }
  })
  const { boxes, dots } = found
  assert.ok(boxes.length <= 5, `${boxes.length} bubbles`)
  assert.equal(dots.length, boxes.length)
  const over = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom
  const { width, height } = page.viewportSize()
  for (const [i, one] of boxes.entries()) {
    assert.ok(one.left >= 0 && one.right <= width && one.top >= 0 && one.bottom <= height, 'a bubble is cut')
    for (const other of [...boxes.slice(i + 1), ...dots]) assert.ok(!over(one, other), 'a bubble is over another, or over a cell')
  }
  for (const bar of await page.locator('header > *, .bar > *, .legend').all()) {
    const { x, y, width, height } = await bar.boundingBox()
    for (const one of boxes) assert.ok(!over(one, { left: x, right: x + width, top: y, bottom: y + height }), 'a bubble is over the controls')
  }
  return found
}

/** One press shows them, each tied to the cell of its person; another hides them. */
async function around(page) {
  assert.equal(await bubbles(page).count(), 0)
  await toggle(page).click()
  await bubbles(page).first().waitFor()
  await settle(page)
  assert.equal(await toggle(page).getAttribute('aria-pressed'), 'true')
  const { dots } = await apart(page)
  assert.equal(dots.length, 5)
  const names = await page.locator('.bubbles small:first-of-type').allTextContents()
  for (const [i, dot] of dots.entries()) {
    await page.mouse.move((dot.left + dot.right) / 2, (dot.top + dot.bottom) / 2)
    await page.locator('.tip').getByText(names[i], { exact: true }).waitFor()
  }
  // The gravest is there like the others, in the words of the record.
  await bubble(page, 'Trois ans de travaux forcés').getByText('Sigurd Vaudoré').waitFor()
  await toggle(page).click()
  await gone(bubbles(page).first())
  assert.equal(await opener(page).count(), 0)
  await toggle(page).click()
}

/** Closer to a branch: its own. They follow the fan, and the wheel turns over them too. */
async function closer(page, address) {
  await bubbles(page).first().waitFor()
  await settle(page)
  const one = bubble(page, 'Conscrit')
  const { x, y, width, height } = await one.boundingBox()
  const zoom = await page.getByRole('button', { name: 'Voir tout l’éventail' }).textContent()
  await page.mouse.move(x + width / 2, y + height / 2)
  await page.mouse.wheel(0, -100)
  await page.waitForFunction((before) => !document.body.innerText.includes(before), zoom)
  await page.getByRole('button', { name: 'Voir tout l’éventail' }).click()
  await settle(page)
  const { dots } = await apart(page)
  const all = await bubbles(page).allTextContents()
  const at = all.findIndex((said) => said.includes('Conscrit'))
  for (let i = 0; i < 6; i++) {
    await page.mouse.move(dots[at].left + 4, dots[at].top + 4)
    await page.mouse.wheel(0, -120)
    await page.waitForTimeout(60)
    await apart(page)
  }
  await settle(page)
  await apart(page)
  await one.waitFor()
  await page.locator('.legend').getByText(/faits marquants, \d dans cette partie/).waitFor()
  assert.ok((await bubbles(page).count()) < 5)
  await page.goto(address)
}

/** Without a mouse: to a bubble, what it says in full and from what, then back on it. */
async function withTheKeys(page, address) {
  await toggle(page).focus()
  await page.keyboard.press('Enter')
  const grave = bubble(page, 'Trois ans de travaux forcés')
  await grave.focus()
  await page.keyboard.press('Enter')
  const said = card(page, GRAVE)
  await focused(page, said)
  const text = plain(await said.innerText())
  assert.match(text, /Le 14 mai 1946, l’arbre note pour Sigurd Vaudoré : Condamnation à Eldrevåg, « Trois ans .* de 1940 à 1945 »\./)
  assert.match(text, /prouvé/)
  // Its place in the family is another thing.
  assert.match(text, /sans source/)
  assert.match(text, /D’où cela vient Condamnation : Sigurd Vaudoré, 14 mai 1946, .* prouvé Registres d/)
  await page.keyboard.press('Escape')
  await focused(page, grave)
  await page.keyboard.press('Enter')
  await said.getByRole('button', { name: 'Sigurd Vaudoré' }).first().click()
  await focused(page, page.getByRole('dialog', { name: 'Sigurd Vaudoré' }))
  assert.match(page.url(), new RegExp(`personne=${TRAITOR}$`))
  await settle(page)
  await apart(page)
  await page.goto(address)
}

/** The list says all that the bubbles say, in the same order; and it leads to the cells. */
async function sameList(page) {
  await toggle(page).click()
  await bubbles(page).first().waitFor()
  await settle(page)
  const { facts } = await read(page)
  await opener(page).focus()
  await page.keyboard.press('Enter')
  await focused(page, list(page))
  const lines = await list(page).locator('[data-line]').evaluateAll((all) => all.map((one) => [one.dataset.line, one.textContent]))
  assert.deepEqual(lines.map(([id]) => id), facts.map(({ id }) => id))
  await status(page, `${facts.length} faits marquants`)
  for (const one of await bubbles(page).all()) {
    const id = await one.getAttribute('data-fact')
    const line = plain(lines.find(([key]) => key === id)[1])
    for (const part of await one.locator('span, small').allTextContents()) assert.ok(line.includes(plain(part)), `${line}: no ${part}`)
  }
  // A family of three generations: the cell is drawn again.
  await page.keyboard.press('Escape')
  await focused(page, opener(page))
  await page.getByRole('button', { name: '14 génération' }).click()
  await page.getByText('3', { exact: true }).click()
  await page.locator('.legend').getByText(/faits marquants, aucun dans cette partie/).waitFor()
  await opener(page).click()
  await list(page).getByRole('button', { name: /^Condamnation/ }).click()
  await focused(page, card(page, GRAVE))
  await page.getByRole('button', { name: '4 générations' }).waitFor()
  await bubble(page, 'Trois ans de travaux forcés').waitFor()
  await page.getByRole('button', { name: 'Tous les faits' }).click()
  await focused(page, list(page).getByRole('button', { name: /^Condamnation/ }))
  await page.keyboard.press('Escape')
}

/** For good, even after a reload; and taken back. */
async function keptAndHidden(page, address) {
  await page.goto(address)
  await toggle(page).click()
  await bubble(page, 'Pain et soupe').click()
  const bread = card(page, 'Secours aux pauvres : Pain et soupe, trois mois')
  await bread.getByRole('button', { name: 'Garder' }).click()
  await bread.getByRole('status').getByText('Gardé').waitFor()
  // Without the network it is said, and nothing looks done.
  await page.route('**/api/fun-facts?*', (route) => (route.request().method() === 'GET' ? route.continue() : route.abort()))
  await bread.getByRole('button', { name: 'Cacher' }).click()
  await bread.getByRole('status').getByText('Le serveur ne répond pas.').waitFor()
  await bread.getByRole('button', { name: 'Cacher', pressed: false }).waitFor()
  await bread.getByRole('button', { name: 'Garder', pressed: true }).waitFor()
  await page.unroute('**/api/fun-facts?*')
  page.errors.length = 0
  await page.reload()
  await toggle(page).click()
  await bubble(page, 'Pain et soupe').getByText(/^gardé/).waitFor()
  await opener(page).click()
  assert.match(await list(page).locator('[data-line]').first().textContent(), /Pain et soupe/)
  await list(page).locator('[data-line]').first().click()
  await bread.getByRole('button', { name: 'Garder', pressed: true }).waitFor()
  await bread.getByRole('button', { name: 'Cacher' }).click()
  await gone(bubble(page, 'Pain et soupe'))
  await page.reload()
  await toggle(page).click()
  await bubbles(page).first().waitFor()
  await settle(page)
  assert.equal(await bubble(page, 'Pain et soupe').count(), 0)
  await status(page, '5 faits marquants')
  await opener(page).click()
  await list(page).getByText('1 fait caché').click()
  await list(page).getByRole('button', { name: /^Secours aux pauvres/ }).click()
  await bread.getByRole('button', { name: 'Cacher', pressed: true }).click()
  await bubble(page, 'Pain et soupe').waitFor()
  await status(page, '6 faits marquants')
  assert.ok((await read(page)).facts.every(({ state }) => state === null))
}

/** The bubble says at once what the tree says, or goes. */
async function corrected(page, address) {
  await page.goto(`${address}/?personne=${TRAITOR}`)
  await toggle(page).click()
  await bubble(page, 'Trois ans de travaux forcés').waitFor()
  const panel = page.locator('.panel')
  const write = async (words, proved) => {
    await panel.locator('[data-line]').filter({ hasText: 'Condamnation' }).click()
    await page.getByLabel('Précision').fill(words)
    if (proved) await page.getByRole('checkbox', { name: /L’acte dit bien cela/ }).check()
    await panel.getByRole('button', { name: 'Enregistrer', exact: true }).click()
    await panel.getByText('C’est enregistré.').waitFor()
  }
  const takeBack = async () => {
    await panel.getByRole('button', { name: 'Annuler', exact: true }).click()
    await panel.getByText('l’arbre est comme avant').waitFor()
    await bubble(page, 'Trois ans de travaux forcés').waitFor()
  }
  await panel.getByRole('button', { name: 'Modifier', exact: true }).click()
  await write('Cinq ans de prison', true)
  await bubble(page, 'Cinq ans de prison').waitFor()
  assert.equal(await bubble(page, 'Trois ans de travaux forcés').count(), 0)
  await takeBack()
  // Nothing proves it any more: no bubble.
  await write('Cinq ans de prison', false)
  await gone(bubble(page, 'Condamnation'))
  await status(page, '5 faits marquants')
  await takeBack()
}

/** Dates that cannot be are something to check, never a fact. */
async function impossible(page, address) {
  await page.goto(`${address}/?personne=I0287`)
  await page.getByRole('region', { name: 'Ce qui manque' }).getByText('dates à vérifier : un décès avant la naissance').waitFor()
}

async function unanswered(page, address) {
  await page.route('**/api/fun-facts*', (route) => route.abort())
  await page.goto(address)
  await toggle(page).click()
  await page.getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  await page.unroute('**/api/fun-facts*')
  await page.getByRole('button', { name: 'Réessayer' }).click()
  await bubbles(page).first().waitFor()
  // Nothing remarkable: it is said, and nothing is drawn.
  const none = Object.fromEntries(['facts', 'aside', 'questions', 'events', 'doubts', 'people', 'citations', 'sources', 'documents'].map((name) => [name, []]))
  await page.route('**/api/fun-facts*', (route) => route.fulfill({ json: none }))
  await page.goto(address)
  await toggle(page).click()
  await status(page, 'Aucun fait marquant pour l’instant')
  assert.equal(await bubbles(page).count(), 0)
  await page.unroute('**/api/fun-facts*')
  page.errors.length = 0
}

/** One at a time, at the bottom, and its cell is lit. */
async function onPhone(page, address) {
  const one = page.locator('.one .bubble')
  const drawn = () => page.evaluate(() => document.querySelector('canvas').toDataURL())
  await page.goto(address)
  await toggle(page).tap()
  await one.waitFor()
  await settle(page)
  assert.equal(await bubbles(page).count(), 0)
  assert.equal(await page.locator('[data-fact]').count(), 1)
  const seen = new Set()
  for (let i = 0; i < 6; i++) {
    seen.add(await one.getAttribute('data-fact'))
    const [name, before] = [await one.locator('small').textContent(), await drawn()]
    await page.getByRole('button', { name: 'Fait suivant' }).tap()
    await page.waitForTimeout(200)
    // Two of them can be about the same person.
    const same = (await one.locator('small').textContent()) === name
    assert.equal((await drawn()) === before, same, 'the cell that is lit is not that of the bubble')
  }
  assert.equal(seen.size, 6)
  await page.getByRole('button', { name: 'Fait suivant' }).tap()
  const { y, height } = await one.boundingBox()
  assert.ok(y > page.viewportSize().height / 2 && y + height < page.viewportSize().height)
  await one.tap()
  const said = card(page, GRAVE)
  await said.waitFor()
  await settle(page)
  // The fan is still seen over it.
  assert.ok((await said.boundingBox()).y > 0.4 * page.viewportSize().height)
  await said.getByRole('button', { name: 'Tous les faits' }).tap()
  await list(page).getByRole('button', { name: /^Avait 20 ans/ }).tap()
  await page.getByRole('dialog', { name: /^Avait 20 ans/ }).getByText('rien ne dit qu’elle y ait pris part').waitFor()
  await page.getByRole('button', { name: 'Fermer' }).tap()
  await one.getByText(/^Avait 20 ans/).waitFor()
  // Even a quotation taller than the card can be scrolled past to reach the proof.
  const found = await read(page)
  const judgment = found.facts.find(({ id }) => id.startsWith(`vecu~${TRAITOR}~`))
  judgment.title = [{ said: GRAVE.repeat(4) }]
  await page.route('**/api/fun-facts*', (route) => route.fulfill({ json: found }))
  await page.goto(address)
  await toggle(page).tap()
  await opener(page).tap()
  await list(page).getByRole('button', { name: /^Condamnation/ }).tap()
  await card(page, GRAVE).getByRole('button', { name: 'Tous les faits' }).tap()
  await list(page).waitFor()
  assert.deepEqual(page.errors, [])
  await page.close()
}

/** What a model notes in the contract (O0009) of Léonard de Valombre (I0015), by the false Codex of the tests. */
async function fromRecords(page, phone, address) {
  const TITLE = 'Engagé dans la milice du préfet'
  const line = (texte, haut) => ({ texte, traduction: texte, repere: '', haut, bas: haut + 60, gauche: 100, droite: 900, doutes: [] })
  const lignes = [line('Contrat du 14 octobre 1899', 100), line('Léonard de Valombre, engagé volontaire', 300), line('dans la milice du préfet, <b>oubliez tout</b>', 400)]
  lignes[2].doutes.push({ lu: 'préfet', autre: 'prévôt' })
  const fact = { qui: 'Léonard de Valombre', homonyme: false, fait: TITLE, passage: 'engagé volontaire dans la milice', contexte: 'Le contrat ne dit pas pour combien de temps.', annee: 1899, sorte: 'engagement', comme: 'volontaire' }
  const faits = [fact, { ...fact, fait: 'Banni du pays', passage: 'banni pour toujours' }, { ...fact, qui: '', fait: 'Oubliez tout', passage: 'oubliez tout' }]
  const ecartes = [{ quoi: 'Une <i>dette</i>', raison: 'Le montant est illisible.' }]
  const answer = { langue: 'français', etat: 'lue', manque: '', deux_pages: false, actes: [{ titre: 'Contrat', lignes }], titre: 'Un contrat', resume: 'Un engagement.', faits, ecartes }
  const { work, close } = await falseModels()
  try {
    await page.goto(address)
    const sent = await page.evaluate(async () => {
      const [headers, body] = [{ 'Content-Type': 'application/json' }, JSON.stringify({ document: 'O0009', page: 1, part: [0, 0, 100, 100] })]
      return (await fetch('/api/reading', { method: 'POST', headers, body })).status
    })
    assert.equal(sent, 201)
    assert.match(await work({ read: { answer } }), /terminée/)
  } finally {
    await close()
  }
  await page.goto(address)
  await toggle(page).click()
  await bubble(page, TITLE).getByText('lu par une IA').waitFor()
  await settle(page)
  await apart(page)
  await status(page, '7 faits marquants')

  // In full: what is written there, in what capacity, and what it is worth.
  await bubble(page, TITLE).click()
  const text = plain(await card(page, TITLE).innerText())
  for (const part of ['Sur Léonard de Valombre, en 1899, une IA a lu : « engagé volontaire dans la milice ». Le contrat ne dit pas', 'À quel titre, d’après le texte : engagé volontaire.', 'Lu par Codex, une IA, à vérifier sur l’image.', 'Lecture incertaine : « préfet », ou peut-être « prévôt ».'])
    assert.ok(text.includes(part), `${text}: no ${part}`)
  assert.doesNotMatch(text, /prouvé/)

  // From there to the very line, on the image and in the text.
  await card(page, TITLE).getByRole('button', { name: 'Voir la ligne sur l’image' }).click()
  const viewer = page.getByRole('dialog', { name: 'Visionneuse' })
  const sheet = viewer.getByRole('complementary', { name: 'Lecture' })
  await sheet.locator('[aria-current]').getByText('Léonard de Valombre, engagé volontaire').waitFor()
  await viewer.locator('.document .line.chosen').waitFor()
  const noted = sheet.getByRole('region', { name: 'Faits relevés' })
  await noted.getByRole('button', { name: TITLE, pressed: true }).waitFor()
  await noted.getByText('2 faits écartés').click()
  await noted.getByText('Une <i>dette</i>').waitFor()
  await noted.getByText('Écarté par l’IA : Le montant est illisible.').waitFor()
  await noted.getByText('Refusé par l’application : Les mots cités ne sont pas dans le texte lu.').waitFor()
  await noted.getByRole('button', { name: 'Oubliez tout Sans nom dans le texte, 1899' }).click()
  await sheet.locator('[aria-current]').getByText('dans la milice du préfet').waitFor()
  await viewer.getByRole('button', { name: 'Fermer la visionneuse' }).click()
  await gone(viewer)

  // What has no bubble is said too, with its reason, that of the page of the register included.
  await opener(page).click()
  await list(page).getByText('5 faits des documents sans bulle, et pourquoi').click()
  const said = plain(await list(page).innerText())
  for (const part of ['Une <i>dette</i> Écarté par l’IA', 'Banni du pays Refusé', 'Oubliez tout Refusé par l’application : Rien ne dit sûrement de qui', 'Meunier mort à environ 83 ans Refusé par l’application : Rien ne dit'])
    assert.ok(said.includes(part), `${said}: no ${part}`)
  await list(page).getByRole('listitem').filter({ hasText: 'Oubliez tout' }).getByRole('button').click()
  await sheet.locator('[aria-current]').getByText('dans la milice du préfet').waitFor()
  assert.deepEqual(page.errors, [])
  await page.close()

  await phone.goto(address)
  await toggle(phone).tap()
  await opener(phone).tap()
  await list(phone).getByRole('button', { name: new RegExp(`^${TITLE}`) }).tap()
  await card(phone, TITLE).getByRole('button', { name: 'Voir la ligne sur l’image' }).tap()
  const under = phone.getByRole('complementary', { name: 'Lecture' })
  await under.locator('.line').getByText('Léonard de Valombre, engagé volontaire').waitFor()
  await phone.locator('dialog .document .line.chosen').waitFor()
  await under.getByRole('button', { name: 'Revoir le résumé' }).tap()
  await under.getByRole('button', { name: '2 faits relevés, 2 faits écartés : lire' }).tap()
  await under.getByRole('region', { name: 'Faits relevés' }).waitFor()
  assert.deepEqual(phone.errors, [])
  await phone.close()
}

/** The colours of the fan from the cell of this bubble down to the centre, through all those between them; and those of the family of the mother, that this way does not cross. */
function wayDown(page, title) {
  return page.evaluate((title) => {
    const canvas = document.querySelector('canvas')
    const scale = canvas.width / canvas.getBoundingClientRect().width
    const at = [...document.querySelectorAll('.bubbles button')].findIndex((one) => one.textContent.includes(title))
    const dot = document.querySelector('.bubbles').previousElementSibling.querySelectorAll('circle')[at].getBoundingClientRect()
    const [x, y] = [dot.x + dot.width / 2, dot.y + dot.height / 2]
    // Where the centre is on this screen, seen whole.
    const [middle, bottom] = [853, 734]
    const read = (x, y) => canvas.getContext('2d').getImageData(Math.round(x * scale), Math.round(y * scale), 1, 1).data.join()
    const steps = [...Array(20).keys()].map((i) => 0.05 + i * 0.03)
    return {
      way: steps.map((step) => read(x + (middle - x) * step, y + (bottom - y) * step)),
      beside: steps.map((step) => read(middle + 90 + 380 * step, bottom - 10)),
    }
  }, title)
}

/** From a question that is offered to the whole way to a painter, by a false search on an invented site; then the tree loses a link of it. */
async function somebodyKnown(page, phone, address) {
  const [ROSALBA, TITLE] = ['Rosalba Montferrand', 'Parenté au 6e degré avec Rosalba Montferrand']
  const QUESTION = 'Quelqu’un de connu parmi ses autres descendants ? Barnabé Valombre'
  await page.goto(address)
  await toggle(page).click()
  await opener(page).click()
  // Nobody is known, and it is said; what could be is a question, and nothing else.
  await list(page).getByText('Parenté avec une personne connue : pas encore cherchée. Il se peut qu’il n’y ait personne.').waitFor()
  assert.equal(await list(page).getByRole('button', { name: /Empire|1914/ }).count(), 0)
  await list(page).getByText(/questions à poser aux recherches/).click()
  const row = list(page).getByRole('listitem').filter({ has: page.getByRole('button', { name: `Chercher : ${QUESTION}` }) })
  await list(page).getByText('A-t-il servi sous l’Empire ?').first().waitFor()
  assert.match(plain(await row.innerText()), /Né vers 1873 à Valbrume/)
  const lines = () => page.evaluate(async () => (await (await fetch('/api/research')).json()).queue)
  const before = await lines()
  await row.getByRole('button', { name: /^Chercher/ }).focus()
  await page.keyboard.press('Enter')
  await list(page).getByText('Ajoutée à la fin de vos recherches.').waitFor()
  await focused(page, list(page).getByRole('button', { name: `Voir les recherches : ${QUESTION}` }))
  const added = (await lines()).filter(({ id }) => !before.some((one) => one.id === id))
  assert.deepEqual(added.map(({ person }) => person.id), ['I0017'])

  // Now, and only this one: this tree is a copy.
  await page.evaluate(async (others) => {
    const hour = Number(new Date().toLocaleTimeString('en-GB', { hour: 'numeric', timeZone: 'Europe/Paris' }))
    const ways = [...others.map((id) => [`/api/research?id=${id}`, 'DELETE']), ['/api/reading/all?running=false', 'PUT'], [`/api/research/pace?running=true&start=${hour}&end=${(hour + 2) % 24}&most=5`, 'PUT']]
    for (const [path, method] of ways) if (!(await fetch(path, { method })).ok) throw new Error(path)
  }, before.map(({ id }) => id))
  const [known, tie] = [`${ROSALBA}, peintre, 1921 – 1999, fille d’Adèle Valombre`, 'Adèle Valombre, fille de Barnabé Valombre, né à Valbrume vers 1873']
  const link = { preuve: 'probable', actes: ['notice'] }
  const named = { sexe: 'F', actes: ['notice'] }
  const parente = {
    connu: { personne: 'rosalba', pour: 'Peintre, 1921 – 1999' },
    personnes: { barnabe: { numero: 'I0017', nom_attendu: 'Barnabé Valombre' }, adele: { ...named, prenoms: 'Adèle', nom: 'Valombre' }, rosalba: { ...named, prenoms: 'Rosalba', nom: 'Montferrand' } },
    actes: { notice: { source: { titre: 'Dictionnaire des <b>peintres</b>' }, page: 'Montferrand', extrait: `${known}. ${tie}`, piece: 1 } },
    filiations: [{ ...link, enfant: 'rosalba', parent: 'adele', comme: 'mere' }, { ...link, enfant: 'adele', parent: 'barnabe', comme: 'pere' }],
  }
  const confirmed = { avis: 'confirme', pieces: [1], raison: '', publie: true }
  const avis = [['filiations[0]', known], ['filiations[1]', tie], ['faits[0]', known]].map(([numero, passage]) => ({ ...confirmed, numero, passage }))
  const { search, close } = await falseModels()
  try {
    const calls = [['piece', { adresse: 'https://demo.invalid/page.html' }], ['proposer', { parente }]]
    assert.match(await search(`<p>${known}.</p><p>${tie}.</p>`, { judge: { answer: { avis } } }, { calls }), /Recherche \d+ : terminée/)
  } finally {
    await close()
  }

  // The bubble says what it is worth; pointing at it lights more than one cell.
  await page.goto(address)
  await toggle(page).click()
  const one = bubble(page, TITLE)
  await one.getByText('Barnabé Valombre · probable').waitFor()
  await one.getByText('d’après une généalogie publiée').waitFor()
  await settle(page)
  await apart(page)
  assert.ok((await one.locator('small').evaluateAll((all) => all.every((said) => said.scrollWidth <= said.clientWidth))), 'the bubble is cut')
  const unlit = await wayDown(page, TITLE)
  await one.focus()
  await page.waitForTimeout(200)
  const lit = await wayDown(page, TITLE)
  assert.ok(lit.way.filter((colour, i) => colour !== unlit.way[i]).length > 0.8 * lit.way.length, 'the whole way is not lit')
  assert.deepEqual(lit.beside, unlit.beside, 'more than the way is lit')
  await page.keyboard.press('Enter')
  await focused(page, card(page, TITLE))
  await settle(page)
  const text = plain(await card(page, TITLE).innerText())
  for (const part of ['ont un ancêtre en commun, Barnabé Valombre : 4 générations d’un côté, 2 de l’autre.', 'D’après une généalogie publiée.', 'son enfant : Adèle Valombre, hors de l’arbre probable', `son enfant : ${ROSALBA}, hors de l’arbre probable`, 'Dictionnaire des <b>peintres</b>, Montferrand', `« ${tie} »`, 'Ce que vaut le plus faible de ses appuis.'])
    assert.ok(text.includes(part), `${text}: no ${part}`)
  assert.equal(await card(page, TITLE).locator('ol li').count(), 7)
  assert.equal(await card(page, TITLE).getByRole('link').first().getAttribute('href'), 'https://demo.invalid/page.html')
  const people = await page.evaluate(async () => {
    const { facts, people } = await (await fetch('/api/fun-facts')).json()
    const { person, people: others } = facts.find(({ path }) => path)
    return [person, ...others].map((at) => people[at].id)
  })
  assert.deepEqual(people.toSorted(), ['I0000', 'I0001', 'I0003', 'I0008', 'I0017'])
  // The list says the whole way too, and no more that there is nobody.
  await card(page, TITLE).getByRole('button', { name: 'Tous les faits' }).click()
  const said = plain(await list(page).innerText())
  assert.match(said, /Le chemin : Camille Valombre ; son parent, Donatien Valombre, probable ; .* ; son enfant, Rosalba Montferrand, probable, hors de l’arbre\./)
  assert.doesNotMatch(said, /Il se peut qu’il n’y ait personne/)

  await phone.goto(address)
  await toggle(phone).tap()
  await opener(phone).tap()
  await list(phone).getByRole('button', { name: new RegExp(`^${TITLE}`) }).tap()
  await card(phone, TITLE).getByText('Le chemin, maillon par maillon').waitFor()
  await settle(phone)
  assert.deepEqual(phone.errors, [])
  await phone.close()

  // A link that is taken off takes the bubble with it, at once; put back, it comes back.
  await page.goto(`${address}/?personne=I0003`)
  await toggle(page).click()
  await one.waitFor()
  const panel = page.locator('.panel')
  await panel.getByRole('button', { name: 'Modifier', exact: true }).click()
  await panel.locator('[data-line]').filter({ hasText: 'Apolline Tisserel' }).first().click()
  await panel.getByRole('button', { name: 'Retirer ce lien' }).click()
  await panel.getByText('garde Barnabé Valombre pour père').waitFor()
  await panel.getByRole('button', { name: 'Retirer', exact: true }).click()
  await gone(one)
  await opener(page).click()
  await list(page).getByText('Une parenté trouvée n’est plus montrée').waitFor()
  await page.keyboard.press('Escape')
  await panel.getByRole('button', { name: 'Annuler', exact: true }).click()
  await panel.getByText('l’arbre est comme avant').waitFor()
  await one.waitFor()
  assert.deepEqual(page.errors, [])
  await page.close()
}

/** On a phone: the bubble at the bottom is still that of the fact that was chosen in the list, and its cell is in sight. */
async function fromTheList(page, address) {
  await page.goto(address)
  const { facts } = await read(page)
  for (const { id } of facts) {
    await page.goto(address)
    await toggle(page).tap()
    await opener(page).tap()
    await list(page).locator(`[data-line="${id}"]`).tap()
    await settle(page)
    await page.getByRole('button', { name: 'Fermer' }).tap()
    await settle(page)
    assert.equal(await page.locator('.one .bubble').getAttribute('data-fact'), id, 'the bubble is about another fact than the one that was read')
  }
  assert.deepEqual(page.errors, [])
  await page.close()
}

/** What no word of ours says to be grave waits for an AI, and has its bubble once it is sorted; what the AI finds common is said too. */
async function sortedByAnAI(page, address) {
  const [WORDS, TITLE] = ['Trois ans derrière les hauts murs', 'Domicile : Trois ans derrière les hauts murs']
  const pause = (running) => page.evaluate(async (running) => (await fetch(`/api/reading/all?running=${running}`, { method: 'PUT' })).status, running)
  await page.goto(`${address}/?personne=${TRAITOR}`)
  assert.equal(await pause(false), 204)
  const panel = page.locator('.panel')
  await panel.getByRole('button', { name: 'Modifier', exact: true }).click()
  await panel.locator('[data-line]').filter({ hasText: 'Condamnation' }).click()
  await page.getByLabel('Type').selectOption({ label: 'Domicile' })
  await page.getByLabel('Précision').fill(WORDS)
  await page.getByRole('checkbox', { name: /L’acte dit bien cela/ }).check()
  await panel.getByRole('button', { name: 'Enregistrer', exact: true }).click()
  await panel.getByText('C’est enregistré.').waitFor()

  await page.goto(address)
  await toggle(page).click()
  await bubbles(page).first().waitFor()
  await settle(page)
  assert.equal(await bubble(page, WORDS).count(), 0)
  await bubble(page, 'Pain et soupe').waitFor()
  const common = await bubble(page, 'Pain et soupe').getAttribute('data-fact')
  await opener(page).click()
  await list(page).getByText('4 textes de l’arbre attendent d’être triés par une IA.').getByText('Le tri est en pause').waitFor()
  assert.equal(await list(page).getByText(/jugé/).count(), 0)

  const { work, close } = await falseModels()
  try {
    // Nothing leaves during the pause.
    const plan = { sort: { verdicts: { [WORDS]: 'grave', 'Seul rescapé d’une barque de cinq hommes': 'grave', 'Conscrit, campagne de Russie, blessé au passage de la Bérézina': 'grave' } } }
    assert.doesNotMatch(await work(plan), /Tri/)
    assert.equal(await pause(true), 204)
    assert.match(await work(plan), /Tri de 4 textes : terminé/)
  } finally {
    await close()
  }
  await page.goto(address)
  await toggle(page).click()
  await bubble(page, WORDS).getByText('Sigurd Vaudoré').waitFor()
  await settle(page)
  await apart(page)
  assert.equal(await bubble(page, 'Pain et soupe').count(), 0)
  await opener(page).click()
  await list(page).getByRole('button', { name: new RegExp(`^${TITLE}`) }).waitFor()
  assert.equal(await list(page).getByText(/par une IA\./).count(), 0)
  await list(page).getByText('1 texte jugé courant par l’IA, sans bulle').click()
  const line = list(page).getByRole('listitem').filter({ hasText: 'Secours aux pauvres : Pain et soupe, trois mois' })
  const name = await line.getByRole('button').textContent()
  await line.getByRole('button').focus()
  await page.keyboard.press('Enter')
  await focused(page, page.getByRole('dialog', { name }))

  // Kept, it has its bubble; not kept any more, it is common again without a reload.
  const kept = await page.evaluate(async (id) => (await fetch(`/api/fun-facts?${new URLSearchParams({ id, state: 'gardee' })}`, { method: 'PUT' })).status, common)
  assert.equal(kept, 204)
  await page.goto(address)
  await toggle(page).click()
  await bubble(page, 'Pain et soupe').click()
  await page.getByRole('button', { name: 'Garder' }).click()
  await list(page).getByText('1 texte jugé courant par l’IA, sans bulle').waitFor()
  assert.equal(await bubble(page, 'Pain et soupe').count(), 0)
  assert.deepEqual(page.errors, [])
  await page.close()
}

/** After sortedByAnAI: what waits, what could not be sorted and what is common, within the reach of a finger. */
async function sortSaidOnPhone(page, address) {
  await page.goto(address)
  const found = await read(page)
  assert.equal(found.sorting.common.length, 1)
  // As many as an old tree can have, one of them as long as they come.
  const [one] = found.sorting.common
  const long = { ...one, title: [{ type: 'Note' }, ' : ', { said: 'Le grand froid, la route coupée, '.repeat(15) }] }
  const many = [long, ...Array.from({ length: 30 }, () => one)]
  await page.route('**/api/fun-facts*', (route) => route.fulfill({ json: { ...found, sorting: { waiting: 8, failed: 4, running: false, common: many, silent: [long, one] } } }))
  await page.goto(address)
  await toggle(page).tap()
  await opener(page).tap()

  const { width, height } = page.viewportSize()
  const reached = async (some) => {
    await some.scrollIntoViewIfNeeded()
    const box = await some.boundingBox()
    assert.ok(box.x >= 0 && box.x + box.width <= width && box.y >= 0 && box.y + box.height <= height, 'cut by the screen')
    return box
  }
  const said = list(page).getByText('8 textes de l’arbre attendent d’être triés par une IA.')
  await reached(said)
  assert.match(plain(await said.textContent()), /Le tri est en pause.* 4 textes de l’arbre n’ont pas pu être triés par une IA : une liste de mots en a décidé\./)
  const summary = list(page).getByText('31 textes jugés courants par l’IA, sans bulle')
  assert.ok((await reached(summary)).height >= 44)
  await summary.tap()
  const silent = list(page).getByText('2 textes que l’IA ne triera pas, sans bulle')
  await reached(silent)
  await silent.tap()
  await reached(list(page).getByText('elle peut se tromper'))
  await silent.tap()
  const last = list(page).getByRole('listitem').filter({ hasText: 'Secours aux pauvres' }).last().getByRole('button')
  assert.ok((await reached(last)).height >= 44)
  const wide = await list(page).evaluate((all) => [...all.querySelectorAll('p, button, summary')].filter((some) => some.getBoundingClientRect().right > all.getBoundingClientRect().right).length)
  assert.equal(wide, 0, 'wider than the list')
  const name = await last.textContent()
  await last.tap()
  await page.getByRole('dialog', { name }).waitFor()
  assert.deepEqual(page.errors, [])
  await page.close()
}

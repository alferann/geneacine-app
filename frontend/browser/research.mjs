/**
 * The searches, on the queue of demo/add_research.py. No model is called: what a search
 * under way looks like is said by an answer of the server that is changed here.
 */
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

const DEAD = 'I0035'
const FIRMIN = 'Naissance de Firmin Tisserel, vers 1812'
const BARTHELEMY = 'Où est mort Barthélemy Brisevent ?'
const ROUTE = '**/api/research'
const BACKEND = join(import.meta.dirname, '../../backend')

export async function checkResearch(open, address, { COMPUTER, PHONE }) {
  const page = await open({ ...COMPUTER, reducedMotion: 'reduce' })
  const you = await page.evaluate(async () => (await (await fetch('/api/ancestry')).json()).you)
  conceal(you)
  await oneStepAtATime(page)
  await stopped(page)
  await instructed(page)
  await order(page)
  await removed(page)
  await added(page)
  await underWay(page)
  await followed(page)
  await answers(page)
  await fromSomebody(page, address)
  await header(page, address)
  await allRead(page, address)
  const phone = await open({ ...PHONE, reducedMotion: 'reduce' })
  await silent(phone, address)
  await onPhone(phone, address)
  await allRead(phone, address)
  conceal(you, false)
  await aliveToo(page, address, you)
  assert.deepEqual([...page.errors, ...phone.errors], [])
}

const panel = (page) => page.getByRole('dialog', { name: 'Recherches', exact: true })
const opener = (page) => page.getByRole('banner').getByRole('button', { name: 'Recherches', exact: true })
const button = (page, name) => panel(page).getByRole('button', { name })
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const card = (page) => panel(page).getByRole('region', { name: 'Une question pour vous' })
const section = (page, name) => panel(page).locator('section', { has: page.getByRole('heading', { name }) })
const read = (page) => page.evaluate(async () => (await fetch('/api/research')).json())
const titles = (page) => section(page, /^Ensuite/).locator('li strong').allInnerTexts()
const onTheFan = (page) => page.waitForFunction(() => document.activeElement?.closest('main') && !document.querySelector('.panel'))

/** What the server says, changed: the panel cannot tell. Null when it is lost, and
 * nothing for what it really says. */
const changes = new WeakMap()
async function says(page, change) {
  const first = !changes.has(page)
  changes.set(page, change)
  if (!first) return
  // Never taken away: a request may still be on its way.
  await page.route(ROUTE, async (route) => {
    const how = changes.get(page)
    if (how === null) return route.abort()
    if (!how || route.request().method() !== 'GET') return route.continue()
    const response = await route.fetch()
    await route.fulfill({ response, json: how(await response.json()) })
  })
}

/** The documents are read by themselves: how far that is, what stays out of it, and how to stop it. */
async function allRead(page, address) {
  await page.goto(`${address}/?recherches=oui`)
  const all = section(page, 'Lecture des documents')
  await all.getByText(/^(Aucun|\d+)\sdocuments?\slus? · \d+\sattendent$/).waitFor()
  await all.getByText(/^Une page toutes les 15/).waitFor()
  const pause = all.getByRole('button', { name: 'Mettre les lectures en pause' })
  await pause.click()
  await all.getByText('En pause : rien n’est lu, sauf ce que vous demandez').waitFor()
  await page.reload()
  await all.getByRole('button', { name: 'Reprendre les lectures' }).click()
  await pause.waitFor()
  // Those that do not wait say why, and are one touch away.
  await all.getByText(/^\d+\sphotos : rien à lire$/).click()
  await all.getByText(/^1\squi ne s’ouvre pas$/).click()
  const lost = all.getByRole('listitem').filter({ hasText: 'Acte dont l’image manque' }).or(all.getByRole('listitem').filter({ hasText: "Acte dont l'image manque" }))
  assert.match(await lost.innerText(), /\n.+/)
  for (const one of await all.getByRole('button').and(page.locator(':visible')).all()) {
    const { height } = await one.boundingBox()
    assert.ok(height >= 40, `${await one.innerText()} is ${height} px high`)
  }
  assert.ok(await panel(page).evaluate((element) => element.scrollWidth <= element.clientWidth), 'it is wider than the panel')
  await lost.getByRole('button').click()
  await page.getByRole('dialog', { name: 'Visionneuse' }).waitFor()
  await page.goBack()
  await all.waitFor()
}

/** Escape, Back, a reload, and the way back from somebody. */
async function oneStepAtATime(page) {
  await opener(page).focus()
  await page.keyboard.press('Enter')
  await focused(page, panel(page))
  assert.match(page.url(), /\?recherches=oui$/)
  await page.reload()
  await focused(page, panel(page))

  const name = button(page, 'Donatien Tisserel').last()
  await name.focus()
  await page.keyboard.press('Enter')
  const person = page.getByRole('dialog', { name: /^Donatien Tisserel/ })
  await focused(page, person)
  assert.equal(await panel(page).count(), 0, 'the searches are still read behind somebody')
  await page.keyboard.press('Escape')
  await focused(page, name)
  await page.keyboard.press('Enter')
  await focused(page, person)
  await page.goBack()
  await focused(page, name)

  await page.evaluate(() => document.activeElement.blur())
  await page.keyboard.press('Escape')
  await onTheFan(page)
  assert.doesNotMatch(page.url(), /recherches/)
  await opener(page).click()
  await focused(page, panel(page))
  await page.goBack()
  await onTheFan(page)

  // From what is new, and back there.
  await page.getByRole('banner').getByRole('button', { name: /^Quoi de neuf : une question/ }).click()
  const news = page.getByRole('dialog', { name: 'Quoi de neuf' })
  await news.getByRole('button', { name: 'Recherches', exact: true }).click()
  await focused(page, panel(page))
  await button(page, 'Fermer').click()
  await focused(page, news)
  await page.keyboard.press('Escape')
  await onTheFan(page)
  await opener(page).click()
  await focused(page, panel(page))
}

/** Nothing runs until the user says so, and the hours are theirs. */
async function stopped(page) {
  const said = panel(page)
  await said.getByRole('status').getByText('À l’arrêt', { exact: true }).waitFor()
  await said.getByText(/vos quotas de Claude et de Codex/).waitFor()
  await said.getByText('Rien n’est cherché : les recherches sont à l’arrêt.').waitFor()
  assert.equal((await read(page)).pace.running, false)

  // Refused: what was chosen is still there.
  const [from, to, most] = await said.getByRole('combobox').all()
  await to.selectOption('1')
  await button(page, 'Allumer').click()
  await said.getByRole('alert').getByText('Choisissez deux heures différentes.').waitFor()
  assert.equal(await to.inputValue(), '1')
  assert.equal((await read(page)).pace.running, false)
  page.errors.length = 0

  await from.selectOption('22')
  await to.selectOption('5')
  await most.selectOption('3')
  await button(page, 'Allumer').focus()
  await page.keyboard.press('Enter')
  await focused(page, button(page, 'Mettre en pause'))
  await said.getByText(/^En marche · de 22\sh à 5\sh · 3\squestions par nuit au plus$/).waitFor()
  assert.deepEqual((await read(page)).pace, { running: true, start: 22, end: 5, most: 3 })
  await most.selectOption('1')
  await button(page, 'Enregistrer').click()
  await said.getByText('Enregistré.').waitFor()
  await said.getByText(/1\squestion par nuit au plus$/).waitFor()
  await button(page, 'Mettre en pause').click()
  await focused(page, button(page, 'Allumer'))
  assert.deepEqual((await read(page)).pace, { running: false, start: 22, end: 5, most: 1 })
}

/** What the user tells all the searches: with the keys, and never lost while it is written. */
async function instructed(page) {
  const summary = panel(page).getByText('Mes consignes', { exact: true })
  const field = panel(page).getByRole('textbox', { name: 'Mes consignes' })
  const alert = panel(page).getByRole('alert')
  const again = () => page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  const save = async () => {
    await page.keyboard.press('Tab')
    await focused(page, button(page, 'Enregistrer').last())
    await page.keyboard.press('Enter')
  }
  assert.equal(await field.isVisible(), false)
  await summary.focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await focused(page, field)
  await page.keyboard.type('Le moulin de Valbrume :')
  await page.keyboard.press('Enter')
  await page.keyboard.type('vue par vue')
  const text = 'Le moulin de Valbrume :\nvue par vue'

  // What the server says meanwhile, even from another device, takes nothing away.
  await says(page, (found) => ({ ...found, instructions: { said: 'Écrit ailleurs', told: true } }))
  await again()
  await page.waitForResponse(ROUTE)
  await page.waitForTimeout(200)
  assert.equal(await field.inputValue(), text)
  await says(page)

  await page.route('**/api/research/instructions', (route) => route.abort())
  await save()
  await alert.getByText('Le serveur ne répond pas.').waitFor()
  await page.unroute('**/api/research/instructions')
  await again()
  await alert.waitFor({ state: 'detached' })
  assert.equal(await field.inputValue(), text)
  await field.focus()
  await save()
  await panel(page).getByText('Enregistré.').waitFor()
  assert.deepEqual((await read(page)).instructions, { said: text, told: true })

  // Somebody confidential: refused, still written there, and the one before stays.
  const { people, you } = await page.evaluate(async () => (await fetch('/api/ancestry')).json())
  const me = people.find((one) => one.id === you)
  const hidden = `Demander à ${me.given} ${me.surname}`
  await field.fill(hidden)
  await save()
  const refusal = alert.getByText('Ces consignes nomment une personne confidentielle')
  await refusal.waitFor()
  await again()
  await page.waitForResponse(ROUTE)
  await page.waitForTimeout(200)
  await refusal.waitFor()
  assert.equal(await field.inputValue(), hidden)
  assert.equal((await read(page)).instructions.said, text)

  // Since then, it may name somebody confidential: said even when it is folded.
  await says(page, (found) => ({ ...found, instructions: { ...found.instructions, told: false } }))
  await page.reload()
  await panel(page).getByText(/^Vos consignes ne partent plus/).waitFor()
  assert.equal(await field.isVisible(), false)
  await summary.click()
  assert.equal(await field.inputValue(), text)
  await says(page)
  page.errors.length = 0
}

/** The keys stay on the arrow of the line that moves. */
async function order(page) {
  const before = await titles(page)
  assert.deepEqual(before.slice(1), [FIRMIN, BARTHELEMY])
  await section(page, /^Ensuite/).getByText('proposée par une recherche').waitFor()
  const up = button(page, `Monter : ${BARTHELEMY}`)
  await up.focus()
  await page.keyboard.press('Enter')
  await panel(page).getByRole('status').getByText(/1re sur 2\.$/).waitFor()
  await focused(page, up)
  assert.deepEqual((await titles(page)).slice(1), [BARTHELEMY, FIRMIN])
  // Already the first: nothing moves, and the keys are not lost.
  assert.equal(await up.getAttribute('aria-disabled'), 'true')
  await page.keyboard.press('Enter')
  await focused(page, up)
  await page.keyboard.press('Tab')
  await focused(page, button(page, `Descendre : ${BARTHELEMY}`))
  await page.keyboard.press('Enter')
  await panel(page).getByRole('status').getByText(/2e sur 2\.$/).waitFor()
  await focused(page, button(page, `Descendre : ${BARTHELEMY}`))
  assert.deepEqual(await titles(page), before)
}

async function removed(page) {
  await button(page, `Retirer : ${FIRMIN}`).click()
  // The next line took its place.
  await focused(page, button(page, `Retirer : ${BARTHELEMY}`))
  const done = section(page, 'Déjà faites')
  await done.locator('li', { hasText: FIRMIN }).getByText(/mise de côté · Retirée par vous\.$/).waitFor()
  await done.getByText('2 ancêtres ajoutés, 1 piste non confirmée.').waitFor()
  await button(page, `Reprendre : ${FIRMIN}`).click()
  await panel(page).getByRole('status').getByText('De nouveau à la fin de la liste.').waitFor()
  assert.deepEqual((await titles(page)).slice(1), [BARTHELEMY, FIRMIN])

  // Lost, nothing is done, and it is said on the screen.
  await page.route('**/api/research?id=*', (route) => route.abort())
  await button(page, `Retirer : ${FIRMIN}`).click()
  const alert = panel(page).getByRole('alert').getByText('Le serveur ne répond pas.')
  await alert.waitFor()
  const { y, height } = await alert.boundingBox()
  assert.ok(y >= 0 && y + height <= page.viewportSize().height, 'the refusal is out of the screen')
  await focused(page, button(page, `Retirer : ${FIRMIN}`))
  await page.unroute('**/api/research?id=*')
  page.errors.length = 0
}

async function added(page) {
  const field = panel(page).getByRole('textbox', { name: 'Que faut-il chercher ?' })
  // Somebody confidential: refused, and still written there.
  const { people, you } = await page.evaluate(async () => (await fetch('/api/ancestry')).json())
  const me = people.find((one) => one.id === you)
  const hidden = `Les cousins de ${me.given} ${me.surname}`
  await field.fill(hidden)
  await page.keyboard.press('Enter')
  await panel(page).getByRole('alert').getByText('personne ou d’une famille confidentielle').waitFor()
  assert.equal(await field.inputValue(), hidden)
  page.errors.length = 0
  await field.fill('Les parents de Mélanie Quatrevignes')
  await page.keyboard.press('Enter')
  await panel(page).getByRole('status').getByText('Ajoutée à la fin de la liste.').waitFor()
  await focused(page, field)
  assert.equal(await field.inputValue(), '')
  assert.equal((await titles(page)).at(-1), 'Les parents de Mélanie Quatrevignes')
}

/** A search under way, one to read again, and a model at rest. */
async function underWay(page) {
  const ago = new Date(Date.now() - 12 * 60_000 - 5000).toISOString()
  const until = new Date(Date.now() + 3600_000).toISOString()
  await says(page, (found) => ({
    ...found,
    pace: { running: true, start: 1, end: 6, most: 2 },
    resting: [{ model: 'codex', until, why: 'quota' }],
    queue: found.queue.map((one, i) => ({ ...one, ...[{ state: 'en_cours', started: ago }, { state: 'a_relire' }][i] })),
    ended: [{ ...found.ended[0], report: 'Un acte relu, puis un autre. '.repeat(12) }],
  }))
  await page.reload()
  const now = section(page, 'En ce moment')
  await now.getByText(/^Étape 1 sur 3 · Claude cherche · depuis 12\smin$/).waitFor()
  await now.getByText(/^Étape 2 sur 3 · .*sans voir la réponse$/).waitFor()
  await panel(page).getByText(/^Codex est au repos jusqu’.*quota épuisé/).waitFor()
  const report = panel(page).getByText('Un acte relu', { exact: false })
  assert.equal(await report.isVisible(), false)
  await panel(page).getByText('Voir le compte rendu').click()
  await report.waitFor()
}

/** It follows by itself, one request at a time, and only while somebody looks. */
async function followed(page) {
  let asked = 0
  await says(page, (found) => {
    asked++
    return { ...found, queue: [], pace: { ...found.pace, running: asked < 2 } }
  })
  const seen = (hidden) =>
    page.evaluate((value) => {
      Object.defineProperty(document, 'hidden', { configurable: true, value })
      document.dispatchEvent(new Event('visibilitychange'))
    }, hidden)
  await panel(page).getByText('Rien à chercher : la liste est vide').waitFor({ timeout: 20_000 })
  assert.equal(asked, 1)
  await seen(true)
  await page.waitForTimeout(17_000)
  assert.equal(asked, 1, 'it asks while nobody looks')
  await seen(false)
  await panel(page).getByText('Rien n’est cherché : les recherches sont à l’arrêt.').waitFor()
  for (let i = 0; i < 5; i++) await seen(false)
  await page.waitForTimeout(500)
  assert.ok(asked <= 7, `${asked} requests`)
  const before = asked
  await page.waitForTimeout(16_000)
  assert.equal(asked - before, 1, 'several requests follow each other')

  // The server is lost: what was known stays, and it comes back by itself.
  await says(page, null)
  await panel(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor({ timeout: 20_000 })
  await panel(page).getByRole('heading', { name: 'En ce moment' }).waitFor()
  await says(page)
  await button(page, 'Réessayer').click()
  await panel(page).getByRole('alert').waitFor({ state: 'detached' })
  await focused(page, panel(page))
  page.errors.length = 0
}

/** One question, three ways out; what is refused stays written. */
async function answers(page) {
  const field = card(page).getByRole('textbox', { name: 'Votre réponse' })
  const reply = '**/api/research/reply*'
  await card(page).getByRole('button', { name: 'Répondre' }).click()
  await card(page).getByRole('alert').getByText('Écrivez votre réponse.').waitFor()
  await page.route(reply, (route) => route.abort())
  await field.fill('Oui, une grand-tante')
  await page.keyboard.press('Enter')
  await card(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  assert.equal(await field.inputValue(), 'Oui, une grand-tante')
  await page.unroute(reply)

  // Another question comes while this one is being answered: it waits for its turn.
  await says(page, (found) => ({ ...found, asked: { id: 999, at: '', said: 'Une question plus pressée ?', person: null } }))
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await page.waitForResponse('**/api/research')
  await page.waitForTimeout(200)
  await card(page).getByText('Honorine').waitFor()
  assert.equal(await field.inputValue(), 'Oui, une grand-tante')
  await says(page)

  // It names somebody confidential: kept, and said that it does not leave.
  const { people, you } = await page.evaluate(async () => (await fetch('/api/ancestry')).json())
  const me = people.find((one) => one.id === you)
  await field.fill(`Oui, ${me.given} ${me.surname} en parle`)
  await page.keyboard.press('Enter')
  const kept = panel(page).getByText(/^Votre réponse est gardée, mais elle ne partira pas/)
  await focused(page, kept)
  await card(page).waitFor({ state: 'detached' })
  assert.equal((await read(page)).asked, null)
  // Its search goes on.
  assert.ok((await read(page)).queue.every((one) => one.state === 'a_faire'))
  page.errors.length = 0

  // The two others, on a question that the server only knows from here.
  for (const [name, path, said] of [
    ['Je ne sais pas', reply, /^C’est noté/],
    ['Plus tard', '**/api/research/later*', 'Cette question vous sera reposée demain.'],
  ]) {
    await says(page, (found) => ({ ...found, asked: { id: 998, at: '', said: 'Le connaissez-vous ?', person: null } }))
    let body
    await page.route(path, (route) => {
      body = route.request().postData()
      return route.fulfill(name === 'Plus tard' ? { status: 204 } : { json: { told: true } })
    })
    await page.reload()
    await card(page).getByRole('button', { name }).click()
    await focused(page, panel(page).getByText(said))
    assert.equal(body, name === 'Plus tard' ? null : '{"text":null}')
    await page.unroute(path)
  }
  await says(page)
}

/** « Chercher » needs no text. */
async function fromSomebody(page, address) {
  await page.goto(`${address}/?personne=${DEAD}`)
  const person = page.getByRole('dialog', { name: /^Mélanie Quatrevignes/ })
  const search = person.getByRole('button', { name: 'Chercher', exact: true })
  await search.focus()
  await page.keyboard.press('Enter')
  await person.getByRole('status').getByText('Ajoutée à la fin de vos recherches. Les recherches sont à l’arrêt.').waitFor()
  await focused(page, search)
  await page.keyboard.press('Enter')
  await person.getByRole('alert').getByText('Cette recherche est déjà dans la liste.').waitFor()
  page.errors.length = 0
  await person.getByRole('button', { name: 'Voir les recherches' }).click()
  await focused(page, panel(page))
  assert.equal((await titles(page)).at(-1), 'Tout ce qui manque sur Mélanie Quatrevignes')
  await page.goBack()
  await person.waitFor()

  // Of somebody confidential, nothing leaves.
  await page.goto(`${address}/?personne=${await page.evaluate(async () => (await (await fetch('/api/ancestry')).json()).you)}`)
  await page.getByRole('button', { name: 'Chercher', exact: true }).click()
  await page.getByRole('dialog').getByRole('alert').getByText('personne ou d’une famille confidentielle').waitFor()
  page.errors.length = 0
}

/** Somebody who may be alive is looked for as the others, and named as them. */
async function aliveToo(page, address, you) {
  await page.goto(`${address}/?personne=${you}`)
  await page.getByRole('dialog').getByText(/^Présumée? vivante?$/).waitFor()
  await page.getByRole('button', { name: 'Chercher', exact: true }).click()
  await page.getByRole('status').getByText(/^Ajoutée à la fin de vos recherches/).waitFor()
  const last = (await read(page)).queue.at(-1)
  assert.deepEqual([last.question, last.person.id], ['', you])
  await page.getByRole('button', { name: 'Voir les recherches' }).click()
  await button(page, /^Retirer : Tout ce qui manque sur /).last().click()
  await section(page, 'Déjà faites').getByText(/^Tout ce qui manque sur /).first().waitFor()
}

/** Only a file that is imported can say that somebody is confidential. */
export function conceal(id, hidden = true) {
  const write = `
import os, sys
from pathlib import Path
from geneacine.tree import batch, open_tree
tree = open_tree(Path(os.environ['GENEACINE_DATA']))
with batch(tree, 'essai', 'une personne confidentielle'):
    tree.execute('UPDATE person SET private = ? WHERE id = ?', (int(sys.argv[2]), sys.argv[1]))
tree.close()`
  execFileSync(join(BACKEND, '.venv/bin/python'), ['-c', write, id, hidden ? '1' : '0'])
}

/** Its button took room beside the two modes: nothing is over anything, at any width. */
async function header(page, address) {
  await page.goto(`${address}/?vue=liste`)
  await page.getByRole('group', { name: 'Présentation' }).waitFor()
  const over = []
  for (let width = 320; width <= 1000; width += 20) {
    await page.setViewportSize({ width, height: 800 })
    const bad = await page.evaluate(async () => {
      for (let i = 0; i < 2; i++) await new Promise(requestAnimationFrame)
      const all = [...document.querySelectorAll('header > *')].filter((one) => one.checkVisibility()).map((one) => one.getBoundingClientRect())
      return all.some((one, i) => one.right > innerWidth || all.some((other, j) => j > i && one.right > other.left && other.right > one.left))
    })
    if (bad) over.push(width)
  }
  assert.deepEqual(over, [], 'the header')
}

/** The server is silent from the start, then when the searches must stop: nothing is said
 * to be done that is not. */
async function silent(page, address) {
  await says(page, null)
  await page.goto(`${address}/?recherches=oui`)
  await panel(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  assert.equal(await panel(page).getByText('Chargement…').count(), 0)
  assert.equal(await panel(page).getByRole('heading', { name: 'En ce moment' }).count(), 0, 'it says what it does not know')
  await says(page)
  await button(page, 'Réessayer').tap()
  await button(page, 'Allumer').tap()
  await button(page, 'Mettre en pause').waitFor()

  const pace = '**/api/research/pace*'
  await page.route(pace, (route) => route.abort())
  await button(page, 'Mettre en pause').tap()
  await panel(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  await panel(page).getByRole('status').getByText(/^En marche/).waitFor()
  assert.equal((await read(page)).pace.running, true)
  await page.unroute(pace)
  await button(page, 'Mettre en pause').tap()
  await button(page, 'Allumer').waitFor()
  assert.equal(await panel(page).getByRole('alert').count(), 0)

  // The hour that could not be kept is still the one that was chosen, once it is back.
  const from = panel(page).getByRole('combobox').first()
  await page.route(pace, (route) => route.abort())
  await from.selectOption('4')
  await button(page, 'Enregistrer').tap()
  await panel(page).getByRole('alert').waitFor()
  await says(page, null)
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await button(page, 'Réessayer').waitFor()
  await says(page)
  await page.unroute(pace)
  await button(page, 'Réessayer').tap()
  await button(page, 'Réessayer').waitFor({ state: 'detached' })
  assert.equal(await from.inputValue(), '4', 'the hour that was chosen is lost')
  assert.equal(await panel(page).getByRole('alert').count(), 0, 'an old error is still said')

  // It comes back by itself: what could not be sent stays written, and its error goes.
  const again = () => page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  const asked = { id: 999, at: '', said: 'Une question ?', person: null }
  await says(page, (found) => ({ ...found, asked }))
  await again()
  await page.route('**/api/research/reply*', (route) => route.abort())
  const field = card(page).getByRole('textbox', { name: 'Votre réponse' })
  await field.fill('Je crois que oui')
  await card(page).getByRole('button', { name: 'Répondre' }).tap()
  await card(page).getByRole('alert').waitFor()
  await says(page, null)
  await again()
  await button(page, 'Réessayer').waitFor()
  await says(page, (found) => ({ ...found, asked }))
  await again()
  await button(page, 'Réessayer').waitFor({ state: 'detached' })
  assert.equal(await panel(page).getByRole('alert').count(), 0, 'an old error is still said')
  assert.equal(await field.inputValue(), 'Je crois que oui')

  // Lost for a moment only, nobody saw it: the same. What it refuses is still true.
  const refusal = panel(page).getByRole('alert').getByText('personne ou d’une famille confidentielle')
  await card(page).getByRole('button', { name: 'Répondre' }).tap()
  await card(page).getByRole('alert').waitFor()
  await page.route(pace, (route) => route.abort())
  await button(page, 'Enregistrer').tap()
  const unsent = panel(page).getByRole('alert').getByText('Le serveur ne répond pas.')
  await unsent.nth(1).waitFor()
  const { people, you } = await page.evaluate(async () => (await fetch('/api/ancestry')).json())
  const me = people.find((one) => one.id === you)
  await panel(page).getByRole('textbox', { name: 'Que faut-il chercher ?' }).fill(`Les cousins de ${me.given} ${me.surname}`)
  await page.keyboard.press('Enter')
  await refusal.waitFor()
  await again()
  await unsent.first().waitFor({ state: 'detached' })
  assert.equal(await from.inputValue(), '4', 'the hour that was chosen is lost')
  await page.unroute(pace)
  await panel(page).getByRole('combobox').nth(1).selectOption('4')
  await button(page, 'Enregistrer').tap()
  const sameHours = panel(page).getByRole('alert').getByText('Choisissez deux heures différentes.')
  await sameHours.waitFor()
  await says(page, null)
  await again()
  await button(page, 'Réessayer').waitFor()
  await says(page)
  await button(page, 'Réessayer').tap()
  await button(page, 'Réessayer').waitFor({ state: 'detached' })
  await refusal.waitFor()
  await sameHours.waitFor()
  await page.unroute('**/api/research/reply*')
  page.errors.length = 0
}

async function onPhone(page, address) {
  const until = new Date(Date.now() + 3600_000).toISOString()
  await says(page, (found) => ({
    ...found,
    instructions: { said: 'Un registre à la fois. '.repeat(100), told: false },
    resting: [{ model: 'claude', until, why: 'absent' }],
    asked: { id: 998, at: '', said: 'Un acte illisible : https://demo.invalid/'.padEnd(300, 'a'), person: null },
    queue: found.queue.map((one, i) => ({ ...one, failures: 2, ...(i ? {} : { state: 'a_relire' }) })),
  }))
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: width === 320 ? 568 : 844 })
    await page.goto(address)
    await opener(page).tap()
    await card(page).waitFor()
    await panel(page).getByText('Mes consignes', { exact: true }).tap()
    await panel(page).getByRole('textbox', { name: 'Mes consignes' }).waitFor()
    await fits(page, width)
    assert.ok(await panel(page).evaluate((one) => one.scrollWidth <= one.clientWidth), `it moves sideways at ${width}`)
    // The last button is not under anything.
    await button(page, /^Reprendre/).last().scrollIntoViewIfNeeded()
    await page.goBack()
    await onTheFan(page)

    await page.goto(`${address}/?personne=${DEAD}`)
    await page.getByRole('button', { name: 'Chercher', exact: true }).tap()
    await page.getByRole('button', { name: 'Voir les recherches' }).waitFor()
    await fits(page, width)
    page.errors.length = 0
  }
  // No room for its button beside the two modes: what is new leads there.
  await page.goto(`${address}/?vue=documents`)
  await page.getByRole('banner').getByRole('button', { name: /^Quoi de neuf/ }).tap()
  await page.getByRole('dialog', { name: 'Quoi de neuf' }).getByRole('button', { name: 'Recherches', exact: true }).tap()
  await panel(page).waitFor()
}

/** Nothing is cut, and a finger finds each button. */
export async function fits(page, width) {
  const bad = await page.evaluate((most) => {
    const shown = [...document.querySelectorAll('.panel, .panel *')].filter((one) => one.checkVisibility({ visibilityProperty: true }))
    const cut = shown.filter((one) => {
      const { left, right } = one.getBoundingClientRect()
      return !one.closest('.unseen') && (left < -0.5 || right > most + 0.5)
    })
    const small = shown.filter((one) => {
      // The names in a text are as small as everywhere else.
      if (!one.matches('button, select, input, textarea') || one.matches('.link, label input, .content[role=tabpanel] *')) return false
      const { width, height } = one.getBoundingClientRect()
      return width < 36 || height < 36
    })
    return [...cut, ...small].map((one) => one.outerHTML.slice(0, 120))
  }, width)
  assert.deepEqual(bad, [], `at ${width}`)
}

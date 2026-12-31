/**
 * Going up from somebody: from their record to « Recherches ». No model is called: what
 * the searches would have noted is written by the code that they use.
 */
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { conceal, fits } from './research.mjs'

const MELANIE = 'I0035'
const ROUTE = '**/api/climb'
const BACKEND = join(import.meta.dirname, '../../backend')

const panel = (page) => page.getByRole('dialog', { name: 'Recherches', exact: true })
const card = (page) => panel(page).getByRole('region', { name: /^Remontée/ })
const button = (page, name) => card(page).getByRole('button', { name, exact: true })
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const read = (page) => page.evaluate(async () => (await fetch('/api/climb')).json())
const again = (page) => page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))

export async function checkClimb(open, address, { COMPUTER, PHONE }) {
  const page = await open({ ...COMPUTER, reducedMotion: 'reduce' })
  const { people, you } = await page.evaluate(async () => (await fetch('/api/ancestry')).json())
  const [me] = people
  assert.equal(me.id, you)
  const [father, mother] = ['father', 'mother'].map((role) => people[me[role].person])
  await started(page, address)
  await replaced(page, address, me)
  await toTheSettings(page)
  prepare(me.id, father.id)
  conceal(mother.id)
  try {
    await onTheWay(page, address, { me, father, mother })
    const phone = await open({ ...PHONE, reducedMotion: 'reduce' })
    await onPhone(phone, address, father)
    await answered(page, father)
    await passed(page, people, mother)
  } finally {
    conceal(mother.id, false)
  }
  await behind(page, address, people)
  await stopped(page)
  await inTheQueue(page)
  await over(page)
  await refused(page, address, mother)
  assert.deepEqual(page.errors, [])
}

const nameOf = ({ given, surname }) => `${given} ${surname}`

/** What will happen is said first; then the user is where it happens. */
async function started(page, address) {
  await page.goto(`${address}/?personne=${MELANIE}`)
  const person = page.getByRole('dialog', { name: /^Mélanie Quatrevignes/ })
  const climb = person.getByRole('button', { name: 'Remonter depuis cette personne' })
  const before = person.getByRole('group', { name: 'Remonter depuis cette personne' })
  await climb.focus()
  await page.keyboard.press('Enter')
  await focused(page, before)
  await before.getByText(/une génération après l’autre.*jusqu’à trois recherches\. Vous en permettez \d+\spar nuit\..*à l’arrêt/s).waitFor()
  await before.getByRole('button', { name: 'Annuler' }).focus()
  await page.keyboard.press('Enter')
  await focused(page, climb)
  assert.equal((await read(page)).climb, null, 'it started before it was asked to')

  await page.keyboard.press('Enter')
  await page.route(ROUTE, (route) => route.abort())
  await before.getByRole('button', { name: 'Commencer' }).click()
  await before.getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  await page.unroute(ROUTE)
  page.errors.length = 0
  await focused(page, before.getByRole('button', { name: 'Commencer' }))
  await page.keyboard.press('Enter')
  await focused(page, card(page))
  assert.match(page.url(), /\?recherches=oui$/)
  await card(page).getByRole('heading', { name: 'Remontée depuis Mélanie Quatrevignes' }).waitFor()
  await page.goBack()
  await person.getByRole('button', { name: 'Voir sa remontée' }).click()
  await focused(page, card(page))
}

/** Another one is there: only a second yes replaces it. */
async function replaced(page, address, me) {
  await page.goto(`${address}/?personne=${me.id}`)
  await page.getByRole('button', { name: 'Remonter depuis cette personne' }).click()
  const before = page.getByRole('group', { name: 'Remonter depuis cette personne' })
  await before.getByRole('button', { name: 'Commencer' }).click()
  await before.getByRole('alert').getByText('Une remontée est déjà là, depuis Mélanie Quatrevignes').waitFor()
  assert.equal((await read(page)).climb.person.id, MELANIE)
  page.errors.length = 0
  await focused(page, before.getByRole('button', { name: 'Remplacer' }))
  await page.keyboard.press('Enter')
  await focused(page, card(page))
  assert.equal((await read(page)).climb.person.id, me.id)
}

/** Nothing goes on while the searches are off: the way to the switch, and to the number. */
async function toTheSettings(page) {
  await card(page).getByText('Les recherches sont à l’arrêt : rien n’avance.').waitFor()
  await button(page, 'Les allumer').click()
  await focused(page, panel(page).getByRole('button', { name: 'Allumer', exact: true }))
  await page.keyboard.press('Enter')
  await card(page).getByText('rien n’avance').waitFor({ state: 'detached' })
  await button(page, 'Changer le nombre de recherches par nuit').click()
  await focused(page, panel(page).getByRole('combobox').nth(2))
}

/** The starting person is finished; the search about their father asks something. */
function prepare(root, father) {
  const write = `
import os, sys
from contextlib import closing
from pathlib import Path
from geneacine import research
from geneacine.application import open_application
from geneacine.kinds import KINDS
from geneacine.news import add_searched
from geneacine.tree import open_to_read
data, (root, father) = Path(os.environ['GENEACINE_DATA']), sys.argv[1:]
with closing(open_to_read(data)) as tree, closing(open_application(data)) as base:
    for kind in KINDS:
        how = {'answered': kind != 'presse', 'found': kind == 'arbres'}
        add_searched(base, 'essai', 'Mairie', KINDS[kind].said, root, kind=kind, **how)
    line = research.add(tree, base, '', father, of_climb=True)
    base.execute("UPDATE research SET session = 'essai 2', started_at = made_at WHERE id = ?", (line,))
    research.ask_user(base, line, 'Où ses parents se sont-ils mariés ?')`
  execFileSync(join(BACKEND, '.venv/bin/python'), ['-c', write, root, father])
}

/** At a glance, then each person with what became of each kind of act. */
async function onTheWay(page, address, { me, father, mother }) {
  await page.goto(`${address}/?recherches=oui`)
  await card(page).getByText(/^1\spersonne finie sur \d+ connues$/).waitFor()
  await card(page).getByText(/^Elle attend votre réponse/).waitFor()
  await card(page).getByText(/^À \d+\srecherches? par nuit au plus, comptez .+/).waitFor()
  await card(page).getByText('ses parents · une question vous attend').waitFor()
  await card(page).getByText('ses parents · personne confidentielle, jamais cherchée').waitFor()

  const summary = card(page).getByText('Voir chaque personne, acte par acte')
  await summary.focus()
  await page.keyboard.press('Enter')
  await card(page).getByRole('list', { name: 'Légende' }).getByText('à refaire, le site n’a pas répondu').waitFor()
  const marks = card(page).locator('.marks:not(.legend) li', { hasText: 'presse' }).last()
  assert.equal((await marks.textContent()).trim(), 'presse : à refaire, le site n’a pas répondu')
  // Somebody opens over it, and the way back is where it was.
  const name = button(page, nameOf(me)).last()
  await name.focus()
  await page.keyboard.press('Enter')
  await page.getByRole('dialog', { name: nameOf(me) }).waitFor()
  await page.keyboard.press('Escape')
  await focused(page, name)
  assert.ok(await button(page, `Répondre : ${nameOf(father)}`).isVisible())
  assert.ok(await button(page, `Passer cette personne : ${nameOf(mother)}`).isVisible())
}

/** From there, whatever the question that is asked first. */
async function answered(page, father) {
  const asked = panel(page).getByRole('region', { name: 'Une question pour vous' })
  // Another one is being answered: it stays, then the one that was chosen comes.
  const first = { id: 999, at: '', said: 'Une question plus ancienne ?', person: null }
  await page.route('**/api/research', async (route) => {
    const response = await route.fetch()
    await route.fulfill({ response, json: { ...(await response.json()), asked: first } })
  })
  await page.route('**/api/research/reply?id=999', (route) => route.fulfill({ json: { told: true } }))
  await again(page)
  await asked.getByText(first.said).waitFor()
  await asked.getByRole('textbox').fill('Oui')
  await button(page, `Répondre : ${nameOf(father)}`).click()
  await asked.getByText(first.said).waitFor()
  await page.unroute('**/api/research')
  await asked.getByRole('button', { name: 'Répondre' }).click()
  await asked.getByText('Où ses parents se sont-ils mariés ?').waitFor()
  await button(page, `Répondre : ${nameOf(father)}`).click()
  await asked.getByText('Où ses parents se sont-ils mariés ?').waitFor()
  await focused(page, asked.getByRole('textbox', { name: 'Votre réponse' }))
  await page.keyboard.type('À la mairie de Valbrume')
  await page.keyboard.press('Enter')
  await focused(page, panel(page).getByText(/^Votre réponse est (gardée|enregistrée)/))
  await card(page).getByText(`Ensuite : ${nameOf(father)} · ses parents`).waitFor()
  await button(page, /^Répondre/).waitFor({ state: 'detached' })
}

/** Their parents come, and the way back is on the same line. */
async function passed(page, people, mother) {
  const pass = button(page, `Passer cette personne : ${nameOf(mother)}`)
  await page.route('**/api/climb/pass*', (route) => route.abort())
  await pass.click()
  await panel(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  await focused(page, pass)
  await page.unroute('**/api/climb/pass*')
  page.errors.length = 0

  await page.keyboard.press('Enter')
  await panel(page).getByRole('status').getByText(/^C’est noté : la remontée continue/).waitFor()
  await focused(page, card(page))
  const grandmother = people[people.find((one) => one.id === mother.id).mother.person]
  await button(page, nameOf(grandmother)).waitFor()
  await card(page).getByRole('heading', { name: 'ses grands-parents' }).waitFor()
  await button(page, `Ne plus passer : ${nameOf(mother)}`).click()
  await panel(page).getByRole('status').getByText('De nouveau dans la remontée.').waitFor()
  await button(page, nameOf(grandmother)).waitFor({ state: 'detached' })
  await focused(page, card(page))
}

/** The searches write in the tree: the fan behind their list says so by itself. */
async function behind(page, address, people) {
  const last = people.findLast((one) => !one.father && !one.mother && !one.possible)
  const gone = page.locator('.alone').getByText('n’est encore dans l’arbre.')
  await page.goto(`${address}/?centre=${last.id}&recherches=oui`)
  await gone.waitFor()
  const field = panel(page).getByRole('textbox', { name: 'Que faut-il chercher ?' })
  await field.fill('Le parrain de')
  give(last.id)
  try {
    await again(page)
    await gone.waitFor({ state: 'detached' })
    await focused(page, field)
    assert.equal(await field.inputValue(), 'Le parrain de')
    await card(page).waitFor()
  } finally {
    give(last.id, false)
  }
  // Taken away again while the keys are in the fan, they do not go nowhere.
  await page.locator('canvas').focus()
  await again(page)
  await gone.waitFor()
  await focused(page, page.locator('canvas'))
  await page.goto(`${address}/?recherches=oui`)
  await card(page).getByText('Voir chaque personne, acte par acte').click()
}

/** A father, as a search does, or no more. */
function give(child, there = true) {
  const write = `
import os, sys
from pathlib import Path
from geneacine.tree import batch, open_tree
tree = open_tree(Path(os.environ['GENEACINE_DATA']))
child, there = sys.argv[1], sys.argv[2] == '1'
with batch(tree, 'recherche 20270103T021000', 'son père'):
    if there:
        tree.execute("INSERT INTO person (id) VALUES ('I9700')")
        tree.execute("INSERT INTO name (person, given, surname) VALUES ('I9700', 'Aldo', 'Valombre')")
        tree.execute("INSERT INTO family (id, father) VALUES ('F9700', 'I9700')")
        tree.execute("INSERT INTO child (family, person) VALUES ('F9700', ?)", (child,))
    else:
        for gone in ("child WHERE family = 'F9700'", "family WHERE id = 'F9700'", "name WHERE person = 'I9700'", "person WHERE id = 'I9700'"):
            tree.execute(f'DELETE FROM {gone}')
tree.close()`
  execFileSync(join(BACKEND, '.venv/bin/python'), ['-c', write, child, there ? '1' : '0'])
}

async function stopped(page) {
  await button(page, 'Arrêter la remontée').focus()
  await page.keyboard.press('Enter')
  await focused(page, button(page, 'Reprendre la remontée'))
  await card(page).getByRole('status').getByText(/^Arrêtée/).waitFor()
  assert.equal((await read(page)).climb.running, false)
  await page.keyboard.press('Enter')
  await focused(page, button(page, 'Arrêter la remontée'))
  assert.equal((await read(page)).climb.running, true)

  // Lost for a moment: what was known stays, and it comes back.
  await page.route(ROUTE, (route) => route.abort())
  await again(page)
  await card(page).getByRole('alert').getByText('Le serveur ne répond pas.').waitFor()
  await card(page).getByText(/connues$/).waitFor()
  await page.unroute(ROUTE)
  await button(page, 'Réessayer').click()
  await card(page).getByRole('alert').waitFor({ state: 'detached' })
  page.errors.length = 0
}

/** Its searches are known from those of the user, before and after. */
async function inTheQueue(page) {
  const next = panel(page).locator('section', { has: page.getByRole('heading', { name: /^Ensuite/ }) })
  const its = next.locator('li', { hasText: 'Remontée' })
  assert.equal(await its.count(), 1)
  await its.getByRole('button', { name: /^Retirer/ }).click()
  await panel(page).getByRole('status').getByText('Retirée : la remontée passe cette personne.').waitFor()
  await panel(page).locator('.ended li', { hasText: 'Remontée' }).first().waitFor()
  await card(page).getByText('vous passez cette personne').waitFor()
}

/** What only the server can say: finished, stopped halfway, and without its first person. */
async function over(page) {
  const says = async (change, said) => {
    await page.route(ROUTE, async (route) => {
      const response = await route.fetch()
      await route.fulfill({ response, json: change(await response.json()) })
    })
    await again(page)
    await card(page).getByText(said).waitFor()
    await page.unroute(ROUTE)
  }
  await says((found) => ({ ...found, why: 'finie', next: null, left: 0 }), /^Terminée/)
  await button(page, 'Voir ce qui manque encore').waitFor()
  assert.equal(await card(page).getByText('par nuit au plus').count(), 0)
  await says(
    (found) => ({ ...found, why: 'arretee', climb: { ...found.climb, running: false }, people: found.people.map((one, i) => (i ? one : { ...one, state: 'en_cours' })) }),
    'Arrêtée : la recherche en cours va à son terme, aucune autre ne part.',
  )
  await says((found) => ({ ...found, why: 'introuvable', climb: { ...found.climb, person: null }, people: [], met: 0 }), /n’est plus dans l’arbre/)
  assert.equal(await button(page, /la remontée$/).count(), 0)
}

/** Never from somebody confidential: the server says so. */
async function refused(page, address, somebody) {
  conceal(somebody.id)
  await page.goto(`${address}/?personne=${somebody.id}`)
  await page.getByRole('button', { name: 'Remonter depuis cette personne' }).click()
  await page.getByRole('button', { name: 'Commencer' }).click()
  await page.getByRole('group', { name: 'Remonter' }).getByRole('alert').getByText('personne ou d’une famille confidentielle').waitFor()
  conceal(somebody.id, false)
  page.errors.length = 0
}

async function onPhone(page, address, father) {
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: width === 320 ? 568 : 844 })
    await page.goto(`${address}/?recherches=oui`)
    await card(page).getByText('Voir chaque personne, acte par acte').tap()
    await card(page).getByRole('list', { name: 'Légende' }).waitFor()
    await fits(page, width)
    await page.goto(`${address}/?personne=${MELANIE}`)
    await page.getByRole('button', { name: 'Remonter depuis cette personne' }).tap()
    await page.getByRole('button', { name: 'Commencer' }).waitFor()
    await fits(page, width)
  }
  await page.goto(`${address}/?recherches=oui`)
  await button(page, `Répondre : ${nameOf(father)}`).tap()
  await focused(page, panel(page).getByRole('textbox', { name: 'Votre réponse' }))
  assert.deepEqual(page.errors, [])
}

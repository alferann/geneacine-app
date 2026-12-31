/**
 * What the user corrects on the panel of somebody, on the invented family: the miller
 * (I0007), his brother's family (I0015, I0017), Clémence who may be alive (I0002) and
 * her daughter Camille at the centre. All that is changed is taken back, but for the
 * phone, which comes last.
 */
import assert from 'node:assert/strict'

export async function checkEditing(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  const page = await open({ ...COMPUTER, ...still })
  const before = await tree(page)
  await calm(page, address)
  await aName(page)
  await aDateAndAPlace(page, address)
  await newEvent(page, address)
  await proved(page, address)
  await sharedEvent(page, address)
  await anotherFather(page, address)
  await newMother(page, address)
  await aChildAndACouple(page, address)
  await passesForDead(page, address)
  await younger(page, address)
  await changedMeanwhile(page, address)
  await networkLost(page, address)
  await nothingIsLost(page, address)
  await inTheNews(page, address)
  await keptConfidential(page, address)
  await liftAnswerLost(page, address)
  await anotherMother(page, address)
  await eventAnswerLost(page, address)
  await fatherAnswerLost(page, address)
  // How sure it is was only said on the second try.
  await fatherAnswerLost(page, address, 'Je le sais')
  await takenBackWhileTyping(page, address)
  assert.deepEqual(await tree(page), before, 'the tree did not come back as it was')
  assert.deepEqual(page.errors.filter((one) => !/status of 4\d\d|ERR_FAILED/.test(one)), [])
  await page.close()

  const phone = await open({ ...PHONE, ...still, viewport: { width: 390, height: 664 } })
  await byFinger(phone, address)
  await phone.setViewportSize({ width: 320, height: 640 })
  await narrow(phone, address)
  assert.deepEqual(phone.errors, [])
}

const tree = (page) => page.evaluate(async () => (await fetch('/api/ancestry')).json())
const panel = (page) => page.locator('.panel')
const form = (page) => panel(page).locator('form')
const button = (page, name) => panel(page).getByRole('button', { name, exact: true })
const line = (page, name) => panel(page).locator('[data-line]').filter({ hasText: name }).first()
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const gone = (one) => one.waitFor({ state: 'detached' })
/** What a field proposes, not the types of an event. */
const option = (page) => panel(page).locator('[role=option]')
const press = (page, name) => button(page, name).click()
const saved = (page) => panel(page).getByText('C’est enregistré.').waitFor()

async function edit(page, address, id) {
  await page.goto(`${address}/?personne=${id}`)
  await press(page, 'Modifier')
  await line(page, 'Nom et sexe').waitFor()
}

/** What was just saved goes, and the page says so. */
async function takeBack(page) {
  await saved(page)
  await press(page, 'Annuler')
  await panel(page).getByText('l’arbre est comme avant').waitFor()
}

/** Nothing more than a button until the user wants to change something. */
async function calm(page, address) {
  await page.goto(`${address}/?personne=I0007`)
  await panel(page).getByRole('tab', { name: 'Histoire' }).waitFor()
  assert.equal(await panel(page).locator('form, input, [data-line]').count(), 0)
  // The keyboard alone: in, to the first line, in its form, then out step by step.
  await button(page, 'Modifier').focus()
  await page.keyboard.press('Enter')
  await line(page, 'Nom et sexe').waitFor()
  await focused(page, panel(page).getByRole('heading', { name: 'Modifier' }))
  assert.equal(await panel(page).getByRole('tab').count(), 0)
  await page.keyboard.press('Tab')
  await focused(page, line(page, 'Nom et sexe'))
  await page.keyboard.press('Enter')
  await focused(page, form(page).getByRole('heading', { name: 'Nom et sexe' }))
  await page.keyboard.press('Escape')
  await gone(form(page))
  await focused(page, line(page, 'Nom et sexe'))
}

async function aName(page) {
  await line(page, 'Nom et sexe').click()
  const given = page.getByLabel('Prénoms')
  assert.equal(await given.inputValue(), 'Barnabé')
  await given.fill('Barnabé Aimé')
  const drawn = page.waitForResponse((one) => one.url().endsWith('/api/ancestry'))
  await page.keyboard.press('Enter')
  // The panel, the fan and the line say it at once.
  await saved(page)
  await panel(page).getByRole('heading', { name: 'Barnabé Aimé Valombre' }).waitFor()
  await focused(page, line(page, 'Nom et sexe'))
  assert.ok((await (await drawn).json()).people.some((one) => one.given === 'Barnabé Aimé'))
  await takeBack(page)
  await panel(page).getByRole('heading', { name: 'Barnabé Valombre', exact: true }).waitFor()
}

async function aDateAndAPlace(page, address) {
  await edit(page, address, 'I0007')
  await line(page, '10 janvier 1931').click()
  await page.getByLabel('Date').fill('3 brumaire an 9')
  await form(page).getByText('Date comprise : 3 brumaire an IX (25 octobre 1800)').waitFor()
  await page.getByLabel('Date').fill('un jour')
  await form(page).getByText('Cette date n’est pas comprise').waitFor()
  await press(page, 'Enregistrer')
  await form(page).getByText('Cette date n’est pas comprise').waitFor()
  await page.getByLabel('Date').fill('entre 1930 et 1932')
  // A place of the tree, with the arrows.
  const place = page.getByRole('combobox', { name: 'Lieu' })
  assert.equal(await place.inputValue(), 'Sainte-Orline, Corrèze, Limousin, France')
  await place.fill('pontver')
  await option(page).filter({ hasText: 'Pontvermeil' }).waitFor()
  await page.keyboard.press('Escape')
  await gone(option(page))
  await form(page).getByText('Ce lieu sera ajouté').waitFor()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  assert.equal(await place.inputValue(), 'Pontvermeil, Creuse, Limousin, France')
  await form(page).getByText('Cela change aussi pour Apolline Tisserel.').waitFor()
  await press(page, 'Enregistrer')
  await saved(page)
  await line(page, 'entre 1930 et 1932 · Pontvermeil').and(page.locator(':focus')).waitFor()
  await press(page, 'Terminé')
  await focused(page, button(page, 'Modifier'))
  await panel(page).locator('.when').getByText('entre 1930 et 1932 · Pontvermeil').waitFor()
  await takeBack(page)
  await panel(page).locator('.when').getByText('10 janvier 1931 · Sainte-Orline').waitFor()

  // Saved before the pause: the date is said back first.
  await press(page, 'Modifier')
  await line(page, '10 janvier 1931').click()
  await page.getByLabel('Date').fill('11/01/1931')
  await page.keyboard.press('Enter')
  await form(page).getByText('Date comprise : 11 janvier 1931').waitFor()
  await page.keyboard.press('Enter')
  await line(page, '11 janvier 1931').waitFor()
  await takeBack(page)
  await line(page, '10 janvier 1931').waitFor()
}

async function newEvent(page, address) {
  // The map is there already: it must follow.
  await page.goto(`${address}/?vue=liste&personne=I0007`)
  await page.getByRole('button', { name: /^Valbrume/ }).first().waitFor()
  await press(page, 'Modifier')
  await press(page, 'Événement')
  await page.getByLabel('Type').selectOption({ label: 'Métier' })
  await page.getByLabel('Date').fill('vers 1925')
  await page.getByRole('combobox', { name: 'Lieu' }).fill('Le Gué-aux-Moines')
  await form(page).getByText('Ce lieu sera ajouté').waitFor()
  await page.getByLabel('Précision').fill('Garde-moulin')
  await press(page, 'Enregistrer')
  await saved(page)
  await focused(page, line(page, 'vers 1925 · Le Gué-aux-Moines · Garde-moulin'))
  await page.getByRole('button', { name: /^Le Gué-aux-Moines/ }).waitFor()
  await takeBack(page)
  await gone(line(page, 'Garde-moulin'))
  await gone(page.getByRole('button', { name: /^Le Gué-aux-Moines/ }))

  // A wedding is the one of a couple: which one is asked.
  await press(page, 'Événement')
  await page.getByLabel('Type').selectOption({ label: 'Fiançailles' })
  await press(page, 'Enregistrer')
  await form(page).getByText('Choisissez avec qui.').waitFor()
  await form(page).getByRole('radio', { name: 'Apolline Tisserel' }).check()
  await press(page, 'Enregistrer')
  await saved(page)
  await takeBack(page)
}

/** What a record proved is asked again once it says something else. */
async function proved(page, address) {
  await edit(page, address, 'I0007')
  const birth = line(page, '14 février 1901')
  await birth.getByText('prouvé').waitFor()
  const says = page.getByRole('checkbox', { name: /L’acte dit bien cela/ })
  await birth.click()
  assert.equal(await says.count(), 0)
  await page.getByLabel('Date').fill('15 février 1901')
  await form(page).getByText('Sinon, ce ne sera plus « prouvé »').waitFor()
  await press(page, 'Enregistrer')
  await line(page, '15 février 1901').getByText('sans source').waitFor()
  await takeBack(page)
  await birth.click()
  await page.getByLabel('Date').fill('15 février 1901')
  await says.check()
  await press(page, 'Enregistrer')
  await line(page, '15 février 1901').getByText('prouvé').waitFor()
  await takeBack(page)
  await birth.getByText('prouvé').waitFor()
}

async function sharedEvent(page, address) {
  await edit(page, address, 'I0007')
  const witness = line(page, 'Mariage, comme témoin')
  await witness.click()
  await press(page, 'Retirer cet événement')
  await form(page).getByText('Il reste sur la fiche de Phelim Dunmorrin et Deirdre Glasheven.').waitFor()
  await press(page, 'Ne rien changer')
  await focused(page, witness)
  await witness.click()
  await press(page, 'Retirer cet événement')
  await press(page, 'Retirer')
  await saved(page)
  await gone(witness)
  // The keys are on the line that took its place.
  await page.waitForFunction(() => document.activeElement?.matches('[data-line]'))
  await takeBack(page)
  await witness.waitFor()
}

/** The brother and the couple stay as they were. */
async function anotherFather(page, address) {
  await edit(page, address, 'I0015')
  await line(page, 'Père ·').click()
  await press(page, 'Mettre quelqu’un d’autre')
  await page.getByRole('combobox', { name: 'Chercher dans l’arbre' }).fill('donatien quatrevignes')
  await page.keyboard.press('Enter')
  await form(page).getByText('Barnabé Valombre garde son père.').waitFor()
  await form(page).getByRole('radio', { name: 'Je le sais' }).check()
  await form(page).getByText('Barnabé Valombre garde son père.').waitFor()
  await press(page, 'Enregistrer')
  await saved(page)
  await line(page, /Donatien Quatrevignes.*connu par vous/).waitFor()
  await press(page, 'Terminé')
  await panel(page).getByRole('tab', { name: 'Famille' }).click()
  await panel(page).getByText('demi-frère').waitFor()
  await takeBack(page)

  // A lead or a father who cannot be: why, and nothing is written.
  await edit(page, address, 'I0015')
  await line(page, 'Père ·').click()
  await press(page, 'Mettre quelqu’un d’autre')
  await page.getByRole('combobox', { name: 'Chercher dans l’arbre' }).fill('camille valombre')
  await option(page).filter({ hasText: /Camille Valombre/ }).click()
  await form(page).getByRole('alert').waitFor()
  await page.keyboard.press('Escape')
  await page.getByRole('dialog', { name: 'Quitter sans enregistrer ?' }).getByRole('button', { name: 'Quitter' }).click()
  await gone(form(page))
}

/** By name only, then all that goes with her when she is taken back. */
async function newMother(page, address) {
  await edit(page, address, 'I0099')
  await press(page, 'Mère')
  await page.getByRole('combobox', { name: 'Chercher dans l’arbre' }).fill('sorcha o’farrowen')
  await form(page).getByText('Personne de ce nom dans l’arbre.').waitFor()
  await press(page, 'Créer « sorcha o’farrowen »')
  assert.equal(await page.getByLabel('Prénoms').inputValue(), 'Sorcha')
  assert.equal(await page.getByLabel('Nom', { exact: true }).inputValue(), 'O’farrowen')
  await page.getByLabel('Nom', { exact: true }).fill('O’Farrowen')
  await press(page, 'Enregistrer')
  await saved(page)
  await line(page, 'Sorcha O’Farrowen').waitFor()
  assert.equal(await button(page, 'Mère').count(), 0)
  await press(page, 'Ouvrir sa fiche')
  await panel(page).getByRole('heading', { name: 'Sorcha O’Farrowen' }).waitFor()
  await page.goBack()
  // Taken off again: the new sheet stays, alone.
  await press(page, 'Modifier')
  await line(page, 'Sorcha O’Farrowen').click()
  await press(page, 'Retirer ce lien')
  await press(page, 'Retirer')
  await gone(line(page, 'Sorcha O’Farrowen'))
  await takeBack(page)
  await line(page, 'Sorcha O’Farrowen').waitFor()
  await undoLast(page)
}

/** What was left by going to another panel is still in the news. */
async function undoLast(page) {
  await page.evaluate(async () => {
    const { yours } = await (await fetch('/api/news')).json()
    // The last one that was not taken back.
    const what = yours.find((one) => !one.cancelled).id
    const { digest } = await (await fetch(`/api/news/undo?what=${what}`)).json()
    const { status } = await fetch(`/api/news/undo?what=${what}&digest=${digest}`, { method: 'POST' })
    if (status !== 204) throw new Error(`not taken back: ${status}`)
  })
}

async function aChildAndACouple(page, address) {
  await edit(page, address, 'I0001')
  await press(page, 'Enfant')
  await page.getByRole('combobox', { name: 'Chercher dans l’arbre' }).fill('Lou Valombre')
  await press(page, 'Créer « Lou Valombre »')
  // He had two: the other parent is asked, then who the other children are is said.
  await press(page, 'Enregistrer')
  await form(page).getByText('Choisissez l’autre parent.').waitFor()
  await form(page).getByRole('radio', { name: 'Clémence Vaudoré' }).check()
  await form(page).getByText('Lou Valombre rejoint les trois enfants de Donatien Valombre et Clémence Vaudoré.').waitFor()
  await page.getByRole('checkbox', { name: 'Je sais que Donatien Valombre est son père' }).check()
  await press(page, 'Enregistrer')
  await saved(page)
  await line(page, /Lou Valombre.*connu par vous/).click()
  await panel(page).getByText('Ses parents se corrigent sur sa fiche.').waitFor()
  await press(page, 'Revenir')
  await focused(page, line(page, 'Lou Valombre'))
  await takeBack(page)
  await gone(line(page, 'Lou Valombre'))

  await press(page, 'Conjoint')
  await page.getByRole('combobox', { name: 'Chercher dans l’arbre' }).fill('nuala dunmorrin')
  await option(page).first().click()
  await form(page).getByText('Les enfants déjà dans l’arbre gardent leurs parents.').waitFor()
  await press(page, 'Enregistrer')
  await saved(page)
  // Nothing holds it: it can go.
  await line(page, 'Nuala Dunmorrin').click()
  await form(page).getByText('Retirer ce couple ?').waitFor()
  await press(page, 'Ne rien changer')
  // She died two centuries ago: their dates did not agree, now they do again.
  await press(page, 'Annuler')
  await panel(page).getByRole('checkbox', { name: 'Oui, elles sont décédées' }).check()
  await press(page, 'Annuler quand même')
  await panel(page).getByText('l’arbre est comme avant').waitFor()
}

/** A wrong century is enough: they are named, and it has to be confirmed. */
async function passesForDead(page, address) {
  await edit(page, address, 'I0002')
  await line(page, 'Naissance').click()
  const birth = await page.getByLabel('Date').inputValue()
  await page.getByLabel('Date').fill('1834')
  await form(page).getByText('Date comprise : 1834').waitFor()
  await press(page, 'Enregistrer')
  const box = form(page).getByRole('checkbox', { name: /décédée/ })
  await focused(page, box)
  await form(page).locator('.dying').getByText('Clémence Vaudoré').waitFor()
  // Not confirmed: nothing is written.
  await press(page, 'Enregistrer')
  await focused(page, box)
  // Another date, and nobody is asked for any more.
  await page.getByLabel('Date').fill('1965')
  await gone(box)
  await page.getByLabel('Date').fill('1834')
  await form(page).getByText('Date comprise : 1834').waitFor()
  await press(page, 'Enregistrer')
  await box.check()
  await press(page, 'Enregistrer')
  await line(page, '1834').waitFor()
  await takeBack(page)
  await line(page, birth).waitFor()
}

/** Born after her own children: it is said once, and the user decides. */
async function younger(page, address) {
  await edit(page, address, 'I0002')
  await line(page, 'Naissance').click()
  await page.getByLabel('Date').fill('2015')
  await form(page).getByText('Date comprise : 2015').waitFor()
  await press(page, 'Enregistrer')
  await form(page).getByText('À vérifier.').first().waitFor()
  await press(page, 'Enregistrer')
  await line(page, '2015').waitFor()
  await takeBack(page)
}

/** Another device corrected the same line: both are shown, what was typed stays. */
async function changedMeanwhile(page, address) {
  const elsewhere = (date) =>
    page.evaluate(async (date) => {
      const { events } = await (await fetch('/api/edit?person=I0007')).json()
      const { id, ...event } = events.find((one) => one.type === 'Marriage' && one.date.includes('1931'))
      const how = { method: 'PUT', headers: { 'Content-Type': 'application/json' } }
      const body = JSON.stringify({ ...event, date, proof: null })
      const answer = await fetch(`/api/edit/event?id=${id}`, { ...how, body })
      if (!answer.ok) throw new Error(await answer.text())
    }, date)
  await edit(page, address, 'I0007')
  const wedding = line(page, '10 janvier 1931')
  await wedding.click()
  await page.getByLabel('Précision').fill('Au moulin')
  await page.getByLabel('Date').fill('12 janvier 1931')
  await elsewhere('février 1931')
  await form(page).getByText('Date comprise').waitFor()
  await press(page, 'Enregistrer')
  await form(page).getByText('L’arbre a changé pendant votre saisie').waitFor()
  const row = (name) => form(page).getByRole('row', { name })
  assert.deepEqual(await row(/^Date/).getByRole('cell').allInnerTexts(), ['février 1931', '12 janvier 1931'])
  assert.deepEqual(await row(/^Précision/).getByRole('cell').allInnerTexts(), ['rien', 'Au moulin'])
  assert.equal(await page.getByLabel('Précision').inputValue(), 'Au moulin')
  // The tree wins, then what was typed does.
  await press(page, 'Garder l’arbre')
  await line(page, 'février 1931').click()
  await page.getByLabel('Précision').fill('Au moulin')
  await elsewhere('mars 1931')
  await press(page, 'Enregistrer')
  await press(page, 'Garder ma saisie')
  // The date was not touched: it is the one of the other device.
  await line(page, 'mars 1931').filter({ hasText: 'Au moulin' }).waitFor()
  await takeBack(page)
  await line(page, 'mars 1931').waitFor()
  await undoLast(page)
  await undoLast(page)

  // The same for a link.
  await edit(page, address, 'I0099')
  await press(page, 'Père')
  await page.getByRole('combobox', { name: 'Chercher dans l’arbre' }).fill('phelim dunmorrin')
  await page.keyboard.press('Enter')
  await button(page, 'Changer').waitFor()
  await page.evaluate(async () => {
    const { links } = await (await fetch('/api/edit?person=I0099')).json()
    const who = { given: 'Oisín', surname: 'Dunmorrin', sex: 'M' }
    const body = JSON.stringify({ person: 'I0099', version: links, who, role: 'father' })
    await fetch('/api/edit/parent', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body })
  })
  await press(page, 'Enregistrer')
  await form(page).getByText('L’arbre a changé pendant votre saisie').waitFor()
  assert.deepEqual(await row(/^Père/).getByRole('cell').allInnerTexts(), ['Oisín Dunmorrin', 'Phelim Dunmorrin'])
  await press(page, 'Garder l’arbre')
  await line(page, 'Oisín Dunmorrin').waitFor()
  await undoLast(page)
}

async function networkLost(page, address) {
  await edit(page, address, 'I0007')
  await line(page, 'Nom et sexe').click()
  await page.getByLabel('Prénom usuel').fill('Nabé')
  await page.route('**/api/edit/person*', (route) => route.abort())
  await press(page, 'Enregistrer')
  await form(page).getByText('Le serveur ne répond pas.').waitFor()
  assert.equal(await page.getByLabel('Prénom usuel').inputValue(), 'Nabé')
  await page.unroute('**/api/edit/person*')
  await press(page, 'Enregistrer')
  await panel(page).getByText('Prénom usuel : Nabé').waitFor()
  await takeBack(page)
}

/** Whatever the way out, it asks first. */
async function nothingIsLost(page, address) {
  // Through his son, so that Back stays in the page.
  await page.goto(`${address}/?personne=I0290`)
  await panel(page).getByRole('tab', { name: 'Famille' }).click()
  await panel(page).getByRole('button', { name: /^Barnabé Valombre/ }).click()
  await panel(page).getByRole('heading', { name: 'Barnabé Valombre' }).waitFor()
  await press(page, 'Modifier')
  const asks = page.getByRole('dialog', { name: 'Quitter sans enregistrer ?' })
  const stay = asks.getByRole('button', { name: 'Continuer la saisie' })
  const given = page.getByLabel('Prénoms')
  await line(page, 'Nom et sexe').click()
  await given.fill('Barnabé Aimé')
  for (const leave of [
    () => page.keyboard.press('Escape'),
    () => press(page, 'Ne rien changer'),
    () => press(page, 'Terminé'),
    () => press(page, 'Fermer'),
    () => line(page, 'Mère ·').click(),
    () => page.getByRole('banner').getByRole('button', { name: /^Quoi de neuf/ }).click(),
    () => page.goBack(),
  ]) {
    await leave()
    await focused(page, stay).catch((error) => assert.fail(`${leave}: ${error}`))
    await page.keyboard.press('Escape')
    await gone(asks)
    assert.equal(await given.inputValue(), 'Barnabé Aimé')
    assert.match(page.url(), /personne=I0007/)
  }
  await press(page, 'Fermer')
  await asks.getByRole('button', { name: 'Quitter' }).click()
  await gone(panel(page))
  assert.doesNotMatch(page.url(), /personne/)
}

async function inTheNews(page, address) {
  await edit(page, address, 'I0007')
  await line(page, 'Nom et sexe').click()
  await page.getByLabel('Prénom usuel').fill('Nabé')
  await press(page, 'Enregistrer')
  await saved(page)
  await press(page, 'Fermer')
  await page.getByRole('banner').getByRole('button', { name: /^Quoi de neuf/ }).click()
  await panel(page).getByRole('heading', { name: 'Vos modifications' }).waitFor()
  const last = panel(page).locator('[data-group="yours"] > li').first()
  await last.getByRole('button', { name: /^Annuler : Barnabé Valombre/ }).click()
  await panel(page).getByRole('heading', { name: 'Annuler cette modification ?' }).waitFor()
  await press(page, 'Annuler cette modification')
  await last.getByRole('button', { name: /^Rétablir/ }).click()
  await panel(page).getByRole('heading', { name: 'Rétablir ?' }).waitFor()
  await press(page, 'Rétablir')
  await last.getByRole('button', { name: /^Annuler/ }).click()
  await press(page, 'Annuler cette modification')
  await last.getByRole('button', { name: /^Rétablir/ }).waitFor()
}

const lock = (page) => panel(page).getByRole('img', { name: 'fiche confidentielle' })

/** By the keyboard alone: what it changes is said, the lock is there, and the mark only goes
 * with a yes, wherever it is lifted. */
async function keptConfidential(page, address) {
  await page.evaluate(async () => {
    const body = JSON.stringify({ question: '', person: 'I0007' })
    await fetch('/api/research', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body })
  })
  await edit(page, address, 'I0007')
  assert.equal(await lock(page).count(), 0)
  await line(page, 'Garder confidentielle').focus()
  await page.keyboard.press('Enter')
  await focused(page, form(page).getByRole('heading', { name: 'Garder confidentielle ?' }))
  await form(page).getByText('ne partira plus vers aucune IA, recherches comprises').waitFor()
  await form(page).getByText('Les recherches sur cette personne s’arrêteront').waitFor()
  await form(page).getByText('Ce qui est déjà parti').waitFor()
  await page.keyboard.press('Tab')
  await focused(page, button(page, 'Garder confidentielle'))
  await page.keyboard.press('Enter')
  await saved(page)
  await lock(page).waitFor()
  await focused(page, line(page, 'Fiche confidentielle'))
  // A screen reader says it with the name.
  await page.getByRole('dialog', { name: /Barnabé Valombre fiche confidentielle/ }).waitFor()
  const { ended } = await page.evaluate(async () => (await fetch('/api/research')).json())
  assert.ok(ended.some((one) => one.person?.id === 'I0007' && /confidentielle/.test(one.report)), 'their search goes on')

  // Taking it back lifts the mark: it asks.
  await press(page, 'Annuler')
  const box = panel(page).getByRole('checkbox', { name: 'Oui, lever la marque' })
  await focused(page, box)
  await panel(page).getByText('Les recherches pourront de nouveau').waitFor()
  await press(page, 'Annuler quand même')
  await focused(page, box)
  await lock(page).waitFor()
  await page.keyboard.press('Space')
  await press(page, 'Annuler quand même')
  await panel(page).getByText('l’arbre est comme avant').waitFor()
  await gone(lock(page))

  await line(page, 'Garder confidentielle').click()
  await form(page).getByRole('button', { name: 'Garder confidentielle' }).click()
  await lock(page).waitFor()
  await line(page, 'Fiche confidentielle').click()
  await form(page).getByText('ses documents seront lus par une IA').waitFor()
  await press(page, 'Lever la marque')
  await gone(lock(page))
  await saved(page)

  // The same from the news, where it is said what changed.
  await line(page, 'Garder confidentielle').click()
  await form(page).getByRole('button', { name: 'Garder confidentielle' }).click()
  await lock(page).waitFor()
  await press(page, 'Fermer')
  await page.getByRole('banner').getByRole('button', { name: /^Quoi de neuf/ }).click()
  const last = panel(page).locator('[data-group="yours"] > li').first()
  assert.match(await last.innerText(), /Barnabé Valombre[^]*confidentielle : non\s*→\s*oui/)
  await last.getByRole('button', { name: /^Annuler/ }).click()
  await press(page, 'Annuler cette modification')
  await focused(page, box)
  await box.check()
  await press(page, 'Annuler cette modification')
  await last.getByRole('button', { name: /^Rétablir/ }).waitFor()

  // Somebody who may be alive: the same.
  await edit(page, address, 'I0002')
  await line(page, 'Garder confidentielle').click()
  await form(page).getByRole('button', { name: 'Garder confidentielle' }).click()
  await line(page, 'Fiche confidentielle').click()
  await form(page).getByText('ses documents seront lus par une IA').waitFor()
  await press(page, 'Lever la marque')
  await gone(lock(page))
}

/** The mark is gone and nobody told the page: no lock may say that nothing of them leaves. */
async function liftAnswerLost(page, address) {
  await edit(page, address, 'I0007')
  await line(page, 'Garder confidentielle').click()
  await form(page).getByRole('button', { name: 'Garder confidentielle' }).click()
  await lock(page).waitFor()
  await line(page, 'Fiche confidentielle').click()
  const cut = async (route) => {
    await route.fetch()
    await route.abort()
  }
  await page.route('**/api/edit/private*', cut, { times: 1 })
  await press(page, 'Lever la marque')
  await form(page).getByText('Le serveur ne répond pas.').waitFor()
  await press(page, 'Terminé')
  await gone(form(page))
  await lock(page).waitFor({ state: 'detached', timeout: 15_000 })
}

/** The fan follows at once, the brother and the sister stay as they were, and so does the wedding. */
async function anotherMother(page, address) {
  const ask = (path) => page.evaluate(async (path) => (await fetch(path)).json(), path)
  const mothers = async () =>
    Promise.all(
      ['Firmin', 'Zélie'].map(async (given) => {
        const { family } = await ask('/api/person?id=I0002')
        const child = family.unions.flatMap((one) => one.children).find((one) => one.given === given)
        const { parents } = await ask(`/api/edit?person=${child.id}`)
        return parents.find((one) => one.role === 'mother').person.id
      }),
    )
  const lives = async () => JSON.stringify((await ask('/api/edit?person=I0002')).events)
  const [before, life] = [await mothers(), await lives()]
  assert.deepEqual(before, ['I0002', 'I0002'])
  await edit(page, address, 'I0000')
  await line(page, 'Mère ·').click()
  await press(page, 'Mettre quelqu’un d’autre')
  await page.getByRole('combobox', { name: 'Chercher dans l’arbre' }).fill('Rose Aubépinel')
  await press(page, 'Créer « Rose Aubépinel »')
  await form(page).getByText('gardent leur mère').waitFor()
  await form(page).getByText('restent un couple').waitFor()
  await press(page, 'Enregistrer')
  await saved(page)
  await line(page, /Rose Aubépinel.*sans source/).waitFor()
  // The fan itself, as the keyboard reads it: a father, and this mother.
  await press(page, 'Fermer')
  await page.locator('canvas').focus()
  await page.keyboard.press('ArrowUp')
  // Back on the centre, whoever the arrows started from.
  await page.keyboard.press('ArrowDown')
  await page.locator('p[aria-live]').getByText('Mère : Rose Aubépinel').or(page.locator('p[aria-live]').getByText('Rose Aubépinel, mère')).waitFor()
  assert.deepEqual([await mothers(), await lives()], [before, life])
  await undoLast(page)
}

/** The server saves, and the network is cut before its answer. */
const cutAnswer = (page, path) =>
  page.route(path, async (route) => {
    if (route.request().method() !== 'POST' || route.request().url().includes('preview')) return route.continue()
    await route.fetch()
    await route.abort()
    await page.unroute(path)
  })

/** It is said to be on the panel already: it must be seen there. */
async function eventAnswerLost(page, address) {
  await edit(page, address, 'I0007')
  await press(page, 'Événement')
  await page.getByLabel('Type').selectOption({ label: 'Métier' })
  await page.getByLabel('Précision').fill('Garde-moulin')
  await cutAnswer(page, '**/api/edit/event')
  await press(page, 'Enregistrer')
  await form(page).getByText('Le serveur ne répond pas.').waitFor()
  await press(page, 'Enregistrer')
  await form(page).getByText('déjà sur la fiche').or(line(page, 'Garde-moulin')).first().waitFor()
  if (await form(page).count()) {
    await press(page, 'Ne rien changer')
    const quit = page.getByRole('button', { name: 'Quitter', exact: true })
    await quit.or(line(page, 'Garde-moulin')).first().waitFor()
    if (await quit.count()) await quit.click()
  }
  await line(page, 'Garde-moulin').waitFor({ timeout: 15_000 })
  await undoLast(page)
}

/** A second press is not a second person. */
async function fatherAnswerLost(page, address, then) {
  await edit(page, address, 'I0099')
  await press(page, 'Père')
  await page.getByRole('combobox', { name: 'Chercher dans l’arbre' }).fill('Oisín Dunmorrin')
  await press(page, 'Créer « Oisín Dunmorrin »')
  // The keyboard of a phone leaves a space after a word that it proposes.
  await page.getByLabel('Prénoms').fill('Oisín ')
  await cutAnswer(page, '**/api/edit/parent')
  await press(page, 'Enregistrer')
  await form(page).getByText('Le serveur ne répond pas.').waitFor()
  if (then) await form(page).getByRole('radio', { name: then }).check()
  await press(page, 'Enregistrer')
  // Whatever is asked, what was typed is kept: that is still one father.
  const keep = button(page, 'Garder ma saisie')
  await keep.or(line(page, 'Oisín Dunmorrin')).first().waitFor()
  while (await keep.count()) {
    await keep.click()
    await page.waitForTimeout(1500)
  }
  await line(page, 'Oisín Dunmorrin').waitFor()
  if (then) await line(page, /Oisín Dunmorrin.*connu/).waitFor()
  const all = await page.evaluate(async () => (await (await fetch('/api/search')).json()).people)
  assert.equal(all.filter((one) => one.given === 'Oisín').length, 1, 'the same father was created twice')
  await undoLast(page)
  if (then) await undoLast(page)
}

/** « Annuler » asks before it loses what is typed in a form: once agreed, nothing of it stays half there. */
async function takenBackWhileTyping(page, address) {
  await edit(page, address, 'I0007')
  await line(page, 'Nom et sexe').click()
  await page.getByLabel('Prénom usuel').fill('Nabé')
  await press(page, 'Enregistrer')
  await saved(page)
  await line(page, 'Nom et sexe').click()
  await page.getByLabel('Prénoms').fill('Barnabé Aimé')
  await press(page, 'Annuler')
  const asks = page.getByRole('dialog', { name: 'Quitter sans enregistrer ?' })
  await asks.getByRole('button', { name: 'Quitter' }).click()
  await panel(page).getByText('l’arbre est comme avant').waitFor()
  if (await form(page).count()) {
    // Still there: then it is still what was typed, and leaving it asks.
    await press(page, 'Terminé')
    await asks.waitFor({ timeout: 5000 }).catch(() => assert.fail('what is still typed is lost without a word'))
    await asks.getByRole('button', { name: 'Quitter' }).click()
  }
}

const inSight = (page, one) =>
  one.evaluate((element) => {
    const { left, right, top, bottom } = element.getBoundingClientRect()
    return left >= 0 && right <= innerWidth && top >= 0 && bottom <= innerHeight
  })

async function byFinger(page, address) {
  await page.goto(`${address}/?personne=I0007`)
  await button(page, 'Modifier').tap()
  await line(page, '10 janvier 1931').tap()
  await page.getByLabel('Date').fill('1932')
  await form(page).getByText('Date comprise : 1932').waitFor()
  await button(page, 'Enregistrer').tap()
  await saved(page)
  await line(page, '1932').waitFor()
  // The way back is in sight wherever the panel is.
  assert.ok(await inSight(page, button(page, 'Annuler')))
  await button(page, 'Annuler').tap()
  await panel(page).getByText('l’arbre est comme avant').waitFor()
  await line(page, 'Garder confidentielle').tap()
  await form(page).getByRole('button', { name: 'Garder confidentielle' }).tap()
  await lock(page).waitFor()
  await line(page, 'Fiche confidentielle').tap()
  await button(page, 'Lever la marque').tap()
  await gone(lock(page))
  await button(page, 'Conjoint').tap()
  await page.getByRole('combobox', { name: 'Chercher dans l’arbre' }).fill('nuala')
  await option(page).first().tap()
  await button(page, 'Changer').waitFor()
  await button(page, 'Terminé').tap()
  const quit = page.getByRole('dialog', { name: 'Quitter sans enregistrer ?' }).getByRole('button', { name: 'Quitter' })
  await quit.tap()
  await button(page, 'Modifier').waitFor()
}

/** Nothing is cut, and all that is pressed is large enough for a finger. */
async function narrow(page, address) {
  const check = async (what) => {
    const small = await panel(page).evaluate((element) => {
      const wide = element.scrollWidth > element.clientWidth ? ['the panel scrolls sideways'] : []
      const all = [...element.querySelectorAll('.line, .adds button, form button, form input, form select, form label:has(input), .done')]
      const isSmall = (one) => {
        const { height, width, left, right } = (one.closest('label') ?? one).getBoundingClientRect()
        return width && (height < 44 || left < 0 || right > innerWidth)
      }
      return [...wide, ...all.filter(isSmall).map((one) => one.outerHTML.slice(0, 120))]
    })
    assert.deepEqual(small, [], what)
  }
  await edit(page, address, 'I0007')
  await check('the lines')
  await line(page, 'Nom et sexe').tap()
  await check('a name')
  await line(page, 'Garder confidentielle').tap()
  await check('who is kept confidential')
  await line(page, '14 février 1901').tap()
  await page.getByLabel('Date').fill('1902')
  await page.getByRole('combobox', { name: 'Lieu' }).fill('val')
  await option(page).first().waitFor()
  await check('an event')
  await button(page, 'Ne rien changer').tap()
  await page.getByRole('button', { name: 'Quitter', exact: true }).tap()
  await line(page, 'Père ·').tap()
  await button(page, 'Mettre quelqu’un d’autre').tap()
  await page.getByRole('combobox', { name: 'Chercher dans l’arbre' }).fill('Un Meunier')
  await button(page, 'Créer « Un Meunier »').tap()
  await check('somebody new')
}

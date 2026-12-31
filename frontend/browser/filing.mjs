/**
 * What the user corrects of a document, on the invented family: a telegram that is about
 * somebody (O0007), the mill on a bridge (O0008), and a photo that is sent, then deleted.
 * All of it is taken back, but for the photo itself.
 */
import assert from 'node:assert/strict'

const MEDIA = new URL('../../demo/media/', import.meta.url).pathname

export async function checkFiling(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  const page = await open({ ...COMPUTER, ...still })
  const before = await tree(page)
  await itsKind(page, address)
  await itsDate(page, address)
  await takenOff(page, address)
  await changedMeanwhile(page, address)
  await nothingIsLost(page, address)
  assert.deepEqual(await tree(page), before, 'the tree did not come back as it was')
  await deleted(page, address)
  assert.deepEqual(page.errors.filter((one) => !/status of 4\d\d/.test(one)), [])
  await page.close()

  const phone = await open({ ...PHONE, ...still, viewport: { width: 390, height: 664 } })
  await byFinger(phone, address)
  assert.deepEqual(phone.errors, [])
  await phone.close()
}

const tree = (page) => page.evaluate(async () => (await fetch('/api/ancestry')).json())
const asJson = (page, path) => page.evaluate(async (path) => (await fetch(path)).json(), path)
const viewer = (page) => page.getByRole('dialog', { name: 'Visionneuse' })
const about = (page) => viewer(page).getByRole('complementary', { name: 'Informations' })
const form = (page) => about(page).locator('form')
const button = (page, name) => about(page).getByRole('button', { name, exact: true })
const line = (page, key) => about(page).locator(`[data-line="${key}"]`)
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const gone = (one) => one.waitFor({ state: 'detached' })
const press = (page, name) => button(page, name).click()
const cards = (page) => page.locator('main li')
const quit = (page) => page.getByRole('dialog', { name: 'Quitter sans enregistrer ?' })

async function edit(page, address, id, before = 'vue=documents') {
  await page.goto(`${address}/?${before}&document=${id}`)
  await press(page, 'Modifier')
  await line(page, 'kind').waitFor()
}

async function takeBack(page) {
  await press(page, 'Annuler')
  await about(page).getByText('l’arbre est comme avant').waitFor()
}

/** With the keyboard alone, and the gallery follows. */
async function itsKind(page, address) {
  await page.goto(`${address}/?vue=documents&document=O0007`)
  await button(page, 'Modifier').focus()
  await page.keyboard.press('Enter')
  await focused(page, about(page).getByRole('heading', { name: 'Modifier' }))
  await line(page, 'kind').getByText('Autre').waitFor()
  // An original is never deleted.
  assert.equal(await line(page, 'delete').count(), 0)
  await line(page, 'kind').focus()
  await page.keyboard.press('Enter')
  await focused(page, form(page).getByRole('heading', { name: 'Type' }))
  await page.keyboard.press('Tab')
  await focused(page, form(page).getByRole('radio', { checked: true }))
  // The arrows choose, they do not go to another document.
  await form(page).getByRole('radio', { name: 'Acte ou source' }).focus()
  await page.keyboard.press('Space')
  await page.keyboard.press('Enter')
  await about(page).getByText('C’est enregistré.').waitFor()
  await focused(page, line(page, 'kind'))
  await line(page, 'kind').getByText('choisi par vous').waitFor()
  await page.goto(`${address}/?vue=documents&type=acte`)
  await cards(page).filter({ hasText: 'Télégramme' }).waitFor()

  // Back to what is worked out, then that is taken back too.
  await edit(page, address, 'O0007')
  await line(page, 'kind').click()
  await press(page, 'Revenir au calcul automatique : autre')
  await line(page, 'kind').getByText('Autre').waitFor()
  assert.equal(await line(page, 'kind').getByText('choisi par vous').count(), 0)
  await takeBack(page)
  await line(page, 'kind').getByText('Acte ou source').waitFor()
  await line(page, 'kind').click()
  await press(page, 'Revenir au calcul automatique : autre')
  await line(page, 'kind').getByText('Autre').waitFor()
}

async function itsDate(page, address) {
  await edit(page, address, 'O0008')
  await line(page, 'date').getByText('2 août 1936').waitFor()
  await line(page, 'date').click()
  const date = form(page).getByLabel('Date')
  await date.fill('un jour')
  await press(page, 'Enregistrer')
  await form(page).getByText('Cette date n’est pas comprise').waitFor()
  await date.fill('vers 1890')
  await form(page).getByText('Date comprise : vers 1890').waitFor()
  await press(page, 'Enregistrer')
  await line(page, 'date').getByText('corrigée par vous').waitFor()
  await focused(page, line(page, 'date'))
  // The gallery behind and the caption say it at once.
  await cards(page).filter({ hasText: 'Photo du moulin' }).getByText('vers 1890').waitFor()
  await press(page, 'Terminé')
  await focused(page, button(page, 'Modifier'))
  await about(page).getByText('vers 1890').waitFor()
  await press(page, 'Modifier')
  await line(page, 'date').click()
  await press(page, 'Revenir au calcul automatique : 2 août 1936')
  await line(page, 'date').getByText('2 août 1936').waitFor()
  assert.equal(await line(page, 'date').getByText('corrigée par vous').count(), 0)
  await takeBack(page)
  await line(page, 'date').getByText('vers 1890').waitFor()

  // It is among what the user did, and undone from there.
  await page.goto(address)
  await page.getByRole('button', { name: /^Quoi de neuf/ }).click()
  await page.locator('[data-group="yours"]').getByText('document corrigé').first().waitFor()
  await edit(page, address, 'O0008')
  await line(page, 'date').click()
  await press(page, 'Revenir au calcul automatique : 2 août 1936')
  await line(page, 'date').getByText('2 août 1936').waitFor()
}

/** Off one panel: the document stays where it is. */
async function takenOff(page, address) {
  await edit(page, address, 'O0007', 'personne=I0009')
  await line(page, 'person:I0009').click()
  await form(page).getByText('Il quitte sa fiche, et reste dans vos documents.').waitFor()
  await press(page, 'Retirer')
  await about(page).getByText('C’est enregistré.').waitFor()
  await gone(line(page, 'person:I0009'))
  await focused(page, about(page).getByRole('heading', { name: 'Modifier' }))
  assert.equal((await asJson(page, '/api/person?id=I0009')).documents?.some((one) => one.id === 'O0007') ?? false, false)
  await takeBack(page)
  await line(page, 'person:I0009').waitFor()
}

/** Another device corrected it: both are shown, and what was typed stays. */
async function changedMeanwhile(page, address) {
  await edit(page, address, 'O0008')
  await line(page, 'date').click()
  await form(page).getByLabel('Date').fill('1901')
  await form(page).getByText('Date comprise : 1901').waitFor()
  const undo = await page.evaluate(async () => {
    const { version } = await (await fetch('/api/edit/document?id=O0008')).json()
    const body = JSON.stringify({ version, date: '1902' })
    const how = { method: 'PUT', body, headers: { 'Content-Type': 'application/json' } }
    return (await (await fetch('/api/edit/document?id=O0008', how)).json()).undo
  })
  await press(page, 'Enregistrer')
  await button(page, 'Garder ma saisie').waitFor()
  await form(page).getByText('1902').waitFor()
  assert.equal(await form(page).getByLabel('Date').inputValue(), '1901')
  await press(page, 'Garder l’arbre')
  await line(page, 'date').getByText('1902').waitFor()
  await page.evaluate(async (what) => {
    const { digest } = await (await fetch(`/api/news/undo?what=${what}`)).json()
    await fetch(`/api/news/undo?what=${what}&digest=${digest}`, { method: 'POST' })
  }, undo)
}

/** Whatever would lose what is typed asks first. */
async function nothingIsLost(page, address) {
  await edit(page, address, 'O0008')
  await line(page, 'date').click()
  await form(page).getByLabel('Date').fill('19')
  const next = viewer(page).getByRole('button', { name: /suivant/i }).first()
  const ways = {
    Escape: () => page.keyboard.press('Escape'),
    'the next one': () => next.click(),
    information: () => viewer(page).getByRole('button', { name: 'Informations' }).click(),
    close: () => viewer(page).getByRole('button', { name: 'Fermer la visionneuse' }).click(),
    done: () => press(page, 'Terminé'),
  }
  for (const [way, go] of Object.entries(ways)) {
    await go()
    await quit(page).waitFor()
    await quit(page).getByRole('button', { name: 'Continuer la saisie' }).click()
    assert.equal(await form(page).getByLabel('Date').inputValue(), '19', way)
  }
  // In the field, the arrows and the letters are those of the field.
  await form(page).getByLabel('Date').press('ArrowLeft')
  await form(page).getByLabel('Date').press('r')
  assert.match(page.url(), /document=O0008/)
  await page.keyboard.press('Escape')
  await quit(page).getByRole('button', { name: 'Quitter' }).click()
  await gone(form(page))
  await focused(page, line(page, 'date'))
  await page.keyboard.press('Escape')
  await focused(page, button(page, 'Modifier'))
  await page.keyboard.press('Escape')
  await gone(viewer(page))
}

/** A photo that was sent, with the portrait framed in it, and both come back. */
async function deleted(page, address) {
  const panel = page.locator('.panel')
  const ids = async () => (await asJson(page, '/api/documents')).documents.map((one) => one.id)
  const there = await ids()
  await page.goto(`${address}/?personne=I0012`)
  await panel.getByRole('button', { name: 'Mettre une photo' }).click()
  const chooser = page.getByRole('dialog', { name: /^Portrait d/ })
  await chooser.locator('input[type=file]').setInputFiles(`${MEDIA}portraits/chapeau.jpg`)
  await chooser.getByRole('button', { name: 'Enregistrer' }).click()
  await gone(chooser)
  await panel.locator('.portrait img').waitFor()
  const sent = (await asJson(page, '/api/ancestry')).people.find((one) => one.id === 'I0012')
  const id = (await ids()).find((one) => !there.includes(one))

  await edit(page, address, id, 'personne=I0012')
  await line(page, 'delete').click()
  await form(page).getByText(/Elle quitte la fiche .* Le portrait .* en vient\s: il part aussi\./).waitFor()
  await press(page, 'Supprimer la photo')
  await about(page).getByText('Elle reste 30 jours dans la corbeille').waitFor()
  await focused(page, about(page).locator('.bar'))
  // The panel behind lost its portrait; the photo cannot be asked for any more.
  await gone(panel.locator('.portrait img'))
  assert.equal(await page.evaluate(async (id) => (await fetch(`/api/document/image?id=${id}&size=small&page=1`)).status, id), 404)
  await takeBack(page)
  await page.waitForFunction(() => {
    const images = [...document.querySelectorAll('dialog .document img')]
    return images.length > 1 && images.every((one) => one.complete && one.naturalWidth)
  })
  await panel.locator('.portrait img').waitFor({ state: 'attached' })
  assert.equal((await asJson(page, '/api/ancestry')).people.find((one) => one.id === 'I0012').portrait !== undefined, sent.portrait !== undefined)
}

async function byFinger(page, address) {
  for (const [width, height] of [[390, 664], [320, 640]]) {
    await page.setViewportSize({ width, height })
    await page.goto(`${address}/?vue=documents&document=O0007`)
    await viewer(page).getByRole('button', { name: 'Informations' }).tap()
    await button(page, 'Modifier').tap()
    await line(page, 'kind').waitFor()
    await fits(page, `the lines at ${width}`)
    await line(page, 'kind').tap()
    await fits(page, `the kind at ${width}`)
    await button(page, 'Ne rien changer').tap()
    await line(page, 'date').tap()
    await form(page).getByLabel('Date').fill('1912')
    await form(page).getByText('Date comprise : 1912').waitFor()
    await fits(page, `the date at ${width}`)
    await button(page, 'Enregistrer').tap()
    await line(page, 'date').getByText('1912').waitFor()
    await takeBack(page)
    await line(page, 'person:I0009').tap()
    await fits(page, `off a panel at ${width}`)
    await button(page, 'Ne rien changer').tap()
  }
}

/** Nothing is cut, and all that is pressed is large enough for a finger. */
async function fits(page, what) {
  const small = await about(page).evaluate((element) => {
    const isSmall = (one) => {
      const { height, width, left, right } = (one.closest('label') ?? one).getBoundingClientRect()
      return width && (height < 44 || left < 0 || right > innerWidth)
    }
    const wide = element.scrollWidth > element.clientWidth ? ['it scrolls sideways'] : []
    return [...wide, ...[...element.querySelectorAll('button, input')].filter(isSmall).map((one) => one.outerHTML.slice(0, 120))]
  })
  assert.deepEqual(small, [], what)
}

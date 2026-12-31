/**
 * What a document leads to: those to compare with it, side by side in one gesture, and the
 * details that are cut out of it, with the mouse, the keys and a finger.
 */
import assert from 'node:assert/strict'

const REGISTER = '/?vue=documents&document=O0003'
const BOOKLET = 'Livret de famille'

export async function checkLinks(open, address, { COMPUTER, PHONE }) {
  const still = { reducedMotion: 'reduce' }
  const page = await open({ ...COMPUTER, ...still })
  await sideBySide(page, address)
  await cutByMouse(page, address)
  await cutByKeyboard(page, address)
  await anImageOfItsOwn(page, address)
  await deleted(page, address)
  await page.close()
  await onPhone(await open({ ...PHONE, ...still }), address)
}

const viewer = (page) => page.getByRole('dialog', { name: 'Visionneuse' })
const press = (page, name) => viewer(page).getByRole('button', { name, exact: true })
const way = (page, text) => viewer(page).locator('.way').filter({ hasText: text })
const frame = (page) => viewer(page).locator('.document .frame')
const naming = (page) => viewer(page).getByRole('textbox', { name: 'Nom du détail' })
const captions = (page) => viewer(page).locator('.caption h2')
const waitAddress = (page, asked) => page.waitForURL((url) => decodeURIComponent(url.search) === asked)
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const about = (page, title) => viewer(page).getByRole('complementary').getByRole('heading', { level: 2, name: title }).waitFor()

async function isDrawn(page, slot = 0) {
  await page.waitForFunction((slot) => {
    const shown = document.querySelectorAll('dialog .document')[slot]
    const images = shown?.querySelectorAll('img') ?? []
    return shown?.clientWidth && images.length > 1 && [...images].every((one) => one.complete && one.naturalWidth)
  }, slot)
}

const details = (page) =>
  page.evaluate(async () => (await (await fetch('/api/documents')).json()).documents.filter((one) => one.cut).map(({ id, title, cut }) => ({ id, title, page: cut.page, part: cut.part })))

const near = (one, other, by) => assert.ok(one.every((at, i) => Math.abs(at - other[i]) < by), `${one} is not near ${other}`)

async function sideBySide(page, address) {
  const asked = []
  page.on('request', (request) => request.method() !== 'GET' && asked.push(request.url()))
  // Beside what is read.
  await page.goto(address + REGISTER)
  await isDrawn(page)
  await viewer(page).getByText('pas une preuve').waitFor()
  assert.match(await way(page, BOOKLET).innerText(), /Même événement : Recensement, Firmin Valombre et Barnabé Valombre/)
  // A lead is said to be one.
  assert.match(await way(page, 'Télégramme').innerText(), /simple piste : Barnabé Valombre/)
  await way(page, BOOKLET).click()
  await waitAddress(page, '?vue=documents&document=O0003&avec=O0004')
  await isDrawn(page, 0)
  await isDrawn(page, 1)
  // The other one takes the place of the first, when it is the one looked at.
  await page.keyboard.press('i')
  await about(page, BOOKLET)
  await way(page, 'Recensement, page').click()
  await waitAddress(page, '?vue=documents&document=O0011&avec=O0004')
  await page.keyboard.press('Escape')
  await waitAddress(page, '?vue=documents&document=O0011')
  // Nothing was written, nor sent.
  assert.deepEqual(asked, [])
  assert.deepEqual(page.errors, [])
}

async function cutByMouse(page, address) {
  await page.goto(address + REGISTER)
  await isDrawn(page)
  // The frame starts around the line where the user is.
  await viewer(page).getByRole('button', { name: /^la signature/ }).first().click()
  await press(page, 'Découper un détail').click()
  const box = await frame(page).boundingBox()
  assert.ok(box.width > 2 * box.height)
  // By a corner, then by its middle.
  await page.mouse.move(box.x + box.width, box.y + box.height)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width - 30, box.y + box.height + 40, { steps: 4 })
  await page.mouse.up()
  const larger = await frame(page).boundingBox()
  near([larger.x, larger.y, larger.width, larger.height], [box.x, box.y, box.width - 30, box.height + 40], 2)
  await page.mouse.move(larger.x + larger.width / 2, larger.y + larger.height / 2)
  await page.mouse.down()
  await page.mouse.move(larger.x + larger.width / 2 - 50, larger.y + larger.height / 2 + 20, { steps: 4 })
  await page.mouse.up()
  const moved = await frame(page).boundingBox()
  near([moved.x, moved.y, moved.width, moved.height], [larger.x - 50, larger.y + 20, larger.width, larger.height], 2)
  const image = await viewer(page).locator('.document').boundingBox()
  await naming(page).fill('Le curé')
  await naming(page).press('Enter')
  // It is there at once, and has the keys.
  await viewer(page).getByText('C’est gardé.').waitFor()
  await focused(page, viewer(page).locator('[data-detail]'))
  const [made] = await details(page)
  assert.deepEqual([made.title, made.id.split(':')[0], made.page], ['Le curé', 'detail', 1])
  const percent = (x, y) => [(100 * (x - image.x)) / image.width, (100 * (y - image.y)) / image.height]
  near(made.part, [...percent(moved.x, moved.y), ...percent(moved.x + moved.width, moved.y + moved.height)], 0.5)
  assert.deepEqual(page.errors, [])
}

async function cutByKeyboard(page, address) {
  await page.goto(address + REGISTER)
  await isDrawn(page)
  await page.keyboard.press('i')
  await press(page, 'Découper un détail').press('Enter')
  await focused(page, viewer(page).locator('.stage'))
  const box = await frame(page).boundingBox()
  await page.keyboard.press('ArrowLeft')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Shift+ArrowRight')
  await page.keyboard.press('Shift+ArrowUp')
  const now = await frame(page).boundingBox()
  near([now.x, now.y, now.width, now.height], [box.x - 10, box.y + 10, box.width + 10, box.height - 10], 1)
  // Left aside: nothing is kept, and the viewer stays.
  await page.keyboard.press('Escape')
  await frame(page).waitFor({ state: 'detached' })
  await focused(page, viewer(page).locator('.stage'))
  assert.equal((await details(page)).length, 1)
  await press(page, 'Découper un détail').press('Enter')
  await page.keyboard.press('Enter')
  await viewer(page).getByText('C’est gardé.').waitFor()
  assert.equal((await details(page)).length, 2)
  assert.deepEqual(page.errors, [])
}

async function anImageOfItsOwn(page, address) {
  await page.goto(`${address}/?vue=documents`)
  await page.getByText('14 documents, dont 2 détails découpés').waitFor()
  const card = page.locator('main li').filter({ hasText: 'Le curé' })
  assert.match(await card.innerText(), /Découpé dans « Une sépulture/)
  const [{ id }] = await details(page)
  await card.getByRole('button').click()
  await waitAddress(page, `?vue=documents&document=${id}`)
  await isDrawn(page)
  await about(page, 'Le curé')
  await viewer(page).locator('.caption').getByText(/^Découpé dans « Une sépulture/).waitFor()
  // There is nothing to read there, nor to correct, nor to cut again.
  for (const name of ['Lecture', 'Modifier', 'Découper un détail']) assert.equal(await press(page, name).count(), 0)
  await press(page, 'Ouvrir le document à côté').click()
  await waitAddress(page, `?vue=documents&document=${id}&avec=O0003`)
  await isDrawn(page, 1)
  await press(page, 'Comparer').click()
  // Where it was cut out.
  await page.keyboard.press('i')
  await press(page, 'Voir dans le document').click()
  await waitAddress(page, '?vue=documents&document=O0003')
  await isDrawn(page)
  assert.equal(await viewer(page).locator('.document .chosen').count(), 1)
  assert.deepEqual(page.errors, [])
}

async function deleted(page, address) {
  for (const { id } of await details(page)) {
    await page.goto(`${address}/?vue=documents&document=${id}`)
    await press(page, 'Supprimer ce détail').click()
    await viewer(page).getByText('Le document ne change pas').waitFor()
    await focused(page, press(page, 'Supprimer'))
    // One thing at a time.
    await page.keyboard.press('Escape')
    await focused(page, press(page, 'Supprimer ce détail'))
    await press(page, 'Supprimer ce détail').click()
    await press(page, 'Supprimer').click()
    await waitAddress(page, '?vue=documents&document=O0003')
    await isDrawn(page)
  }
  assert.deepEqual(await details(page), [])
  await page.keyboard.press('Escape')
  await page.getByText('12 documents', { exact: true }).waitFor()
  assert.deepEqual(page.errors, [])
}

async function onPhone(page, address) {
  await page.goto(`${address}/?vue=documents&document=O0004`)
  await isDrawn(page)
  await press(page, 'Informations').tap()
  await press(page, 'Découper un détail').tap()
  // The sheet makes room for the image.
  await viewer(page).getByRole('complementary').waitFor({ state: 'detached' })
  const [box, form] = [await frame(page).boundingBox(), await viewer(page).getByRole('form', { name: 'Découper un détail' }).boundingBox()]
  assert.ok(form.x >= 0 && form.x + form.width <= 390 && box.y + box.height < form.y)
  // One finger, as the browser sends it.
  const touch = await page.context().newCDPSession(page)
  const send = (type, ...at) => touch.send('Input.dispatchTouchEvent', { type, touchPoints: at.length ? [{ x: at[0], y: at[1] }] : [] })
  await send('touchStart', box.x + 4, box.y + 4)
  for (const by of [10, 20, 30]) await send('touchMove', box.x + 4 + by, box.y + 4 + by)
  await send('touchEnd')
  const now = await frame(page).boundingBox()
  near([now.x, now.y, now.width, now.height], [box.x + 30, box.y + 30, box.width - 30, box.height - 30], 2)
  await press(page, 'Garder').tap()
  await viewer(page).getByText('C’est gardé.').waitFor()
  const [made] = await details(page)
  assert.equal(made.title, `Détail : ${BOOKLET}`)

  // Two of them are one over the other, or side by side once it is on its side.
  await way(page, 'Recensement, page').tap()
  await waitAddress(page, '?vue=documents&document=O0004&avec=O0011')
  const inSight = async (width, height) => {
    await page.setViewportSize({ width, height })
    await isDrawn(page, 1)
    const boxes = []
    for (const slot of [0, 1]) {
      const image = await viewer(page).locator('.document').nth(slot).boundingBox()
      const buttons = await viewer(page).locator('.controls').nth(slot).boundingBox()
      const title = await captions(page).nth(slot).boundingBox()
      assert.ok(image.height > 100 && image.y + image.height <= title.y + 1, `${width} × ${height}`)
      assert.ok(title.y + title.height <= buttons.y, `${width} × ${height}`)
      assert.ok(buttons.x >= 0 && buttons.x + buttons.width <= width, `${width} × ${height}`)
      boxes.push(image)
    }
    return boxes
  }
  for (const [width, height] of [[390, 844], [320, 640]]) {
    const [one, other] = await inSight(width, height)
    assert.ok(one.y + one.height < other.y)
  }
  const [left, right] = await inSight(844, 390)
  assert.ok(left.x + left.width < right.x)
  // What is read leaves room for one only: the one that it is about.
  await page.setViewportSize({ width: 390, height: 844 })
  await press(page, 'Lecture').tap()
  await page.waitForFunction(() => [...document.querySelectorAll('dialog .pane')].filter((one) => one.clientHeight).length === 1)
  await press(page, 'Lecture').tap()
  await isDrawn(page, 1)
  // The way back of a telephone, like Escape.
  await press(page, 'Comparer').tap()
  await waitAddress(page, '?vue=documents&document=O0004')

  await page.goto(`${address}/?vue=documents&document=${made.id}`)
  await press(page, 'Informations').tap()
  await press(page, 'Supprimer ce détail').tap()
  await press(page, 'Supprimer').tap()
  await waitAddress(page, '?vue=documents&document=O0004')

  // Two signatures of one document are put together from one of them.
  await isDrawn(page)
  const two = await page.evaluate(async () => {
    const cut = async (title, part) => {
      const body = JSON.stringify({ document: 'O0004', title, part })
      const headers = { 'Content-Type': 'application/json' }
      return (await (await fetch('/api/edit/document/clipping', { method: 'POST', body, headers })).json()).id
    }
    return [await cut('Une signature', [10, 10, 40, 30]), await cut('Une autre signature', [50, 50, 90, 80])]
  })
  await page.goto(`${address}/?vue=documents&document=${two[0]}`)
  await isDrawn(page)
  await press(page, 'Informations').tap()
  await way(page, 'Une autre signature').getByText('Même document').waitFor()
  await way(page, 'Une autre signature').tap()
  await isDrawn(page, 1)
  assert.deepEqual(await captions(page).allInnerTexts(), ['Une signature', 'Une autre signature'])
  // What comes next counts the documents.
  const gone = (id) => page.evaluate(async (id) => (await fetch(`/api/edit/document/clipping?id=${id}`, { method: 'DELETE' })).status, id)
  for (const id of two) assert.equal(await gone(id), 204)
  assert.deepEqual(page.errors, [])
  await page.close()
}

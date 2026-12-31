/**
 * The mark of a lead in the fan, on the invented family: nobody knows the father of its
 * weaver (I0014), but there is a namesake.
 */
import assert from 'node:assert/strict'

const WEAVER = 'Benedita Pedralmar'
const SAID = `Une piste existe pour le père de ${WEAVER}`

export async function checkLeads(open, { COMPUTER, PHONE }) {
  await computer(await open({ ...COMPUTER, reducedMotion: 'reduce' }))
  await phone(await open({ ...PHONE, reducedMotion: 'reduce' }))
}

const spoken = (page) => page.locator('p[aria-live]').textContent()
const proofs = (page) => page.getByRole('button', { name: 'Preuves' })

/** With the arrows only, from the centre to the place of the lead. */
async function reach(page) {
  await page.locator('canvas').focus()
  for (let i = 0; i < 6; i++) await page.keyboard.press('ArrowDown')
  for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowUp')
  for (let i = 0; !(await spoken(page)).startsWith(WEAVER); i++) {
    assert.ok(i < 8, 'the weaver is not where she was')
    await page.keyboard.press('ArrowRight')
  }
}

/** The middle of the mark: at the height of the bubble, which may be moved sideways. */
async function pointed(page) {
  const top = await page.locator('.tip').evaluate((one) => parseFloat(one.style.top))
  // Until the last move is drawn.
  await page.waitForTimeout(200)
  const left = await page.locator('canvas').evaluate((canvas, y) => {
    const density = canvas.width / canvas.clientWidth
    const { data } = canvas.getContext('2d').getImageData(0, Math.round(y * density), canvas.width, 1)
    // The stroke of a letter is as dark, but never as wide.
    for (let x = 0, wide = 0; x < canvas.width; x++) {
      const dark = data[4 * x + 3] === 255 && data[4 * x] < 34
      if (!dark && wide > 6 * density) return (x - wide / 2) / density
      wide = dark ? wide + 1 : 0
    }
    return null
  }, top)
  assert.ok(left, 'the mark is not drawn')
  return [left, top]
}

/** The panel of the child, on her leads. */
async function isOnLeads(page) {
  const leads = page.locator('.leads')
  await leads.and(page.locator(':focus')).waitFor()
  await page.getByRole('heading', { level: 2, name: WEAVER }).waitFor()
  await leads.getByRole('button', { name: /Duarte Pedralmar.*père possible/ }).waitFor()
  await page.waitForFunction(() => {
    const { top, bottom } = document.querySelector('.leads').getBoundingClientRect()
    const tabs = document.querySelector('.tabs').getBoundingClientRect()
    return top >= tabs.bottom && bottom <= innerHeight
  })
}

async function computer(page) {
  const canvas = page.locator('canvas')
  const panel = page.getByRole('dialog')
  const tip = page.locator('.tip')

  // Without the proofs, nothing is there.
  await reach(page)
  assert.match(await spoken(page), /Père : inconnu\. /)
  assert.equal(await page.getByText('une piste existe').count(), 0)
  await proofs(page).click()
  await page.getByText('une piste existe', { exact: true }).waitFor()
  assert.match(await page.locator('.legend strong').textContent(), /^\d+ ancêtres sur 2\d\d$/)

  // The keyboard: her mother first, whom somebody knows, then beside her.
  await reach(page)
  assert.match(await spoken(page), /Père : inconnu, une piste existe\. /)
  await page.keyboard.press('ArrowUp')
  assert.doesNotMatch(await spoken(page), /piste/)
  await page.keyboard.press('ArrowLeft')
  assert.equal(await spoken(page), `${SAID}.`)
  assert.equal((await tip.innerText()).trim(), SAID)
  await page.keyboard.press('Enter')
  await isOnLeads(page)
  assert.match(page.url(), /\?personne=I0014$/)
  await page.keyboard.press('Escape')
  await panel.waitFor({ state: 'detached' })
  await canvas.and(page.locator(':focus')).waitFor()
  assert.equal(await spoken(page), `${SAID}.`)
  // The panel moved the fan.
  const [x, y] = await pointed(page)
  await page.keyboard.press('ArrowDown')
  assert.ok((await spoken(page)).startsWith(WEAVER))

  // The mouse, then again while her panel is open on something else.
  await page.mouse.move(x, y)
  await tip.getByText(SAID).waitFor()
  assert.equal(await canvas.evaluate((one) => getComputedStyle(one).cursor), 'pointer')
  await page.mouse.click(x, y)
  await isOnLeads(page)
  await panel.getByRole('tab', { name: 'Notes' }).click()
  await page.locator('.leads').waitFor({ state: 'detached' })
  await reach(page)
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('ArrowLeft')
  await page.mouse.click(...(await pointed(page)))
  await isOnLeads(page)
  // Somebody else opens at the top, as always.
  await page.locator('.leads').getByRole('button', { name: /Duarte/ }).click()
  await page.getByRole('heading', { level: 2, name: /^Duarte/ }).waitFor()
  await panel.and(page.locator(':focus')).waitFor()
  assert.equal(await panel.evaluate((one) => one.scrollTop), 0)
  await page.keyboard.press('Escape')

  // Back to her before her mother came: her panel loads again, then shows her leads.
  const home = page.url().replace(/\?.*/, '')
  await page.goto(`${home}?personne=I0014`)
  await page.getByRole('heading', { level: 2, name: WEAVER }).waitFor()
  await proofs(page).click()
  await page.getByText('une piste existe', { exact: true }).waitFor()
  await page.route('**/api/person*', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 800))
    await route.continue()
  })
  await reach(page)
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('Enter')
  await page.locator('canvas').focus()
  await page.keyboard.press('ArrowLeft')
  await page.keyboard.press('Enter')
  await page.waitForTimeout(1800)
  await isOnLeads(page)
  await page.unroute('**/api/person*')
  await page.keyboard.press('Escape')
  await panel.waitFor({ state: 'detached' })

  // With fewer generations, the mark is not drawn: neither the legend nor she says it.
  await page.getByRole('button', { name: /générations/ }).click()
  await page.getByText('4', { exact: true }).click()
  await page.getByRole('button', { name: '4 générations' }).waitFor()
  assert.equal(await page.getByText('une piste existe', { exact: true }).count(), 0)
  await reach(page)
  assert.match(await spoken(page), /Père : inconnu\. /)
  await page.goto(home)
  await proofs(page).click()

  // The place goes with the proofs: the keyboard is not left on it.
  await reach(page)
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('ArrowLeft')
  await proofs(page).click()
  await canvas.focus()
  assert.ok((await spoken(page)).startsWith(WEAVER))

  // Nobody knows a parent of his, but there is a lead: the legend says what the mark is.
  await page.goto(`${home}?centre=I0041`)
  await proofs(page).click()
  await page.getByText('une piste existe', { exact: true }).waitFor()
  assert.equal(await page.locator('.legend strong, .alone').count(), 0)
  assert.deepEqual(page.errors, [])
  await page.close()
}

async function phone(page) {
  await proofs(page).tap()
  // In the whole fan, her father's place is too narrow to be drawn on a phone.
  for (let i = 0; i < 4; i++) await page.getByRole('button', { name: 'Agrandir' }).tap()
  await reach(page)
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('ArrowLeft')
  const [x, y] = await pointed(page)
  // A finger is never quite on it.
  await page.touchscreen.tap(x - 7, y + 7)
  await isOnLeads(page)
  assert.deepEqual(page.errors, [])
  await page.close()
}

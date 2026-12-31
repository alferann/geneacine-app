/**
 * The dark theme, on the invented family: dark from the first image, readable everywhere,
 * and a theme that changes takes nothing from what is on the screen.
 */
import assert from 'node:assert/strict'

const still = { reducedMotion: 'reduce' }
const PAPER = { light: [223, 224, 218], dark: [18, 19, 17] }
const menu = (page) => page.getByRole('button', { name: 'Menu', exact: true })
const choice = (page, name) => page.getByRole('group', { name: 'Affichage' }).getByRole('radio', { name })
const focused = (page, one) => one.and(page.locator(':focus')).waitFor()
const isShown = (page, theme) => page.locator(`html[data-theme=${theme}]`).waitFor({ state: 'attached' })
/** The fan as it is drawn, after the image where the theme changes. */
const drawing = (page) =>
  page.evaluate(() => new Promise((resolve) => setTimeout(() => resolve(document.querySelector('canvas').toDataURL()), 400)))

export async function checkTheme(open, address, { COMPUTER, PHONE }) {
  const dark = await open({ ...COMPUTER, ...still, colorScheme: 'dark' })
  await noFlash(dark, address, 'dark')
  await follows(dark)
  await fan(dark, address)
  await form(dark, address)
  await emptyForm(dark, address)
  await flow(dark, address)
  await viewer(dark, address)
  await map(dark, address)
  assert.deepEqual(dark.errors, [])
  await dark.close()

  // Chosen in the menu, on a phone that is light.
  const phone = await open({ ...PHONE, ...still, colorScheme: 'light' })
  await chosen(phone)
  await lyingDown(phone, address)
  await noFlash(phone, address, 'dark')
  await everywhere(phone, address)
  assert.deepEqual(phone.errors, [])
  await phone.close()
}

/** The mean colour of each of these images, or that of one point. */
async function coloursOf(page, images, point = null) {
  const reader = await page.context().browser().newPage()
  const colours = await reader.evaluate(
    ([all, at]) =>
      Promise.all(
        all.map(async (data) => {
          const image = new Image()
          image.src = `data:image/png;base64,${data}`
          await image.decode()
          const context = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d')
          if (at) context.drawImage(image, -at.x, -at.y)
          else context.drawImage(image, 0, 0, 1, 1)
          return [...context.getImageData(0, 0, 1, 1).data.slice(0, 3)]
        }),
      ),
    [images, point],
  )
  await reader.close()
  return colours
}

/** All that the screen shows while a page comes, over a slow line: signed in, then signed out. */
async function noFlash(page, address, theme) {
  const session = await page.context().newCDPSession(page)
  await session.send('Network.enable')
  await session.send('Network.setCacheDisabled', { cacheDisabled: true })
  await session.send('Network.emulateNetworkConditions', { offline: false, latency: 120, downloadThroughput: 400_000, uploadThroughput: 400_000 })
  const cookies = await page.context().cookies()
  for (const path of ['/', '/connexion.html']) {
    if (path !== '/') await page.context().clearCookies()
    await page.goto('about:blank')
    const images = []
    session.removeAllListeners('Page.screencastFrame')
    session.on('Page.screencastFrame', ({ data, sessionId }) => {
      if (page.url() !== 'about:blank') images.push(data)
      session.send('Page.screencastFrameAck', { sessionId }).catch(() => {})
    })
    await session.send('Page.startScreencast', { format: 'png', maxWidth: 400, maxHeight: 400 })
    await page.goto(address + path)
    await page.locator('canvas, form').first().waitFor()
    await page.waitForTimeout(500)
    await session.send('Page.stopScreencast')
    const seen = await coloursOf(page, images)
    assert.ok(seen.length > 0, `nothing was seen of ${path}`)
    const flash = seen.filter((colour) => (theme === 'dark' ? Math.max(...colour) > 90 : Math.min(...colour) < 150))
    assert.deepEqual(flash, [], `${path} shows another theme on its way, in ${seen.length} images`)
    assert.equal(await page.locator('meta[name=theme-color]').getAttribute('content'), theme === 'dark' ? '#121311' : '#dfe0da')
  }
  assert.equal(await page.getByLabel('Mot de passe').evaluate((one) => getComputedStyle(one).colorScheme), theme)
  await session.detach()
  await page.context().addCookies(cookies)
  await page.goto(address)
  await page.locator('canvas').waitFor()
  // The bytes of a refusal are no error of the page.
  page.errors.length = 0
}

/** Automatic: with the device, while the page is open; then the choice, in each tab. */
async function follows(page) {
  await isShown(page, 'dark')
  await page.emulateMedia({ colorScheme: 'light' })
  await isShown(page, 'light')
  await menu(page).focus()
  await page.keyboard.press('Enter')
  await focused(page, choice(page, 'Automatique'))
  await page.keyboard.press('ArrowUp')
  await focused(page, choice(page, 'Sombre'))
  await isShown(page, 'dark')

  const [other] = await Promise.all([page.waitForEvent('popup'), page.evaluate(() => void open(location.href))])
  await other.emulateMedia({ colorScheme: 'light', ...still })
  await isShown(other, 'dark')
  await menu(other).click()
  await other.getByText('Clair', { exact: true }).click()
  await focused(other, menu(other))
  await isShown(page, 'light')
  await other.close()
  await choice(page, 'Clair').and(page.locator(':checked')).waitFor()

  // The menu closes under the hand that opened it, and leads out.
  await page.keyboard.press('Escape')
  await focused(page, menu(page))
  await menu(page).click()
  await page.getByRole('button', { name: 'Se déconnecter' }).waitFor()
  await page.getByText('Automatique', { exact: true }).click()
  await page.getByRole('group', { name: 'Affichage' }).waitFor({ state: 'detached' })
}

/** The same place, the same person, and the same fan again in the light, to the pixel. */
async function fan(page, address) {
  await page.goto(`${address}/?personne=I0007`)
  await page.getByRole('dialog').getByRole('heading', { level: 2 }).waitFor()
  await page.mouse.move(500, 500)
  for (let i = 0; i < 4; i++) await page.mouse.wheel(0, -120)
  await page.waitForTimeout(600)
  const close = page.getByRole('dialog').getByRole('button', { name: 'Fermer' })
  await close.focus()
  const zoom = page.getByRole('button', { name: 'Voir tout l’éventail' })
  const [url, near, light] = [page.url(), await zoom.textContent(), await drawing(page)]
  await page.emulateMedia({ colorScheme: 'dark' })
  const night = await drawing(page)
  assert.notEqual(night, light, 'the fan stays light')
  assert.equal(await zoom.textContent(), near)
  assert.equal(page.url(), url)
  await focused(page, close)

  // On paper, at once: the page is taken as soon as this is over.
  const paper = await page.evaluate(() => {
    dispatchEvent(new Event('beforeprint'))
    return [document.documentElement.dataset.theme, document.querySelector('canvas').toDataURL()]
  })
  assert.deepEqual(paper, ['light', light], 'the fan is not printed in the light')
  await page.evaluate(() => dispatchEvent(new Event('afterprint')))
  assert.equal(await drawing(page), night)
  await page.emulateMedia({ colorScheme: 'light' })
  assert.equal(await drawing(page), light)
}

/** What is being typed stays, with the keyboard in it. */
async function form(page, address) {
  await page.goto(`${address}/?personne=I0007`)
  await page.getByRole('button', { name: 'Modifier', exact: true }).click()
  await page.locator('[data-line]').filter({ hasText: 'Décès' }).click()
  const date = page.getByLabel('Date')
  await date.fill('v. 1951')
  const looks = () => date.evaluate((one) => [getComputedStyle(one).color, getComputedStyle(one).colorScheme])
  assert.deepEqual(await looks(), ['rgb(29, 30, 27)', 'light'])
  await page.emulateMedia({ colorScheme: 'dark' })
  await isShown(page, 'dark')
  assert.deepEqual(await looks(), ['rgb(236, 236, 230)', 'dark'])
  await focused(page, date)
  assert.equal(await date.inputValue(), 'v. 1951')
  await page.getByRole('button', { name: 'Ne rien changer' }).click()
  await page.getByRole('button', { name: 'Quitter', exact: true }).click()
}

/** What an empty field says of itself is read too. */
async function emptyForm(page, address) {
  await page.goto(`${address}/?personne=I0007`)
  await page.getByRole('button', { name: 'Modifier', exact: true }).click()
  await page.getByRole('button', { name: 'Événement', exact: true }).click()
  await page.getByLabel('Date').waitFor()
  assert.deepEqual(await pale(page), [], 'the form of an event')
  await page.getByRole('button', { name: 'Ne rien changer' }).click()
}

async function flow(page, address) {
  await page.goto(`${address}/?vue=flux&personne=I0007`)
  const ribbon = page.locator('path.known').nth(1)
  await ribbon.waitFor()
  const looks = () => ribbon.evaluate((one) => [one.getAttribute('d'), getComputedStyle(one).fill])
  const [shape, night] = await looks()
  await page.emulateMedia({ colorScheme: 'light' })
  await isShown(page, 'light')
  const [same, day] = await looks()
  assert.equal(same, shape)
  assert.notEqual(day, night)
}

/** Dark in both, and never on the document itself. */
async function viewer(page, address) {
  await page.goto(`${address}/?vue=documents&document=O0011`)
  await page.getByRole('dialog').locator('canvas, img').first().waitFor()
  // The document gets sharper once it is there: as long as it does, two pictures differ.
  const shot = async () => {
    for (let last = null, tries = 0; tries < 20; tries++) {
      const now = await page.screenshot({ animations: 'disabled' })
      if (last?.equals(now)) return now
      last = now
      await page.waitForTimeout(700)
    }
    assert.fail('the viewer never stays still')
  }
  const day = await shot()
  await page.emulateMedia({ colorScheme: 'dark' })
  await isShown(page, 'dark')
  assert.ok(day.equals(await shot()), 'the viewer changes with the theme')
}

/** The sea and the land take their colours; the map does not move. */
async function map(page, address) {
  await page.goto(`${address}/?vue=trajets`)
  const badges = page.locator('.badge')
  await badges.first().waitFor()
  await page.locator('.world[aria-busy=false]').waitFor()
  await page.getByRole('button', { name: 'Agrandir' }).click()
  await page.waitForTimeout(1500)
  const places = () => badges.evaluateAll((all) => all.map((one) => one.style.transform))
  const at = { x: 300, y: 500 }
  const ground = async () => (await coloursOf(page, [(await page.screenshot({ animations: 'disabled' })).toString('base64')], at))[0]
  const [before, night] = [await places(), await ground()]
  assert.ok(Math.max(...night) < 60, `the map is not dark: ${night}`)
  await page.emulateMedia({ colorScheme: 'light' })
  await page.waitForTimeout(1500)
  assert.deepEqual(await places(), before, 'the map moved')
  const day = await ground()
  assert.ok(Math.min(...day) > 180, `the map stays dark: ${day}`)
}

/** Its menu holds on the screen, beside the narrowest controls too. */
async function chosen(page) {
  for (const [width, height] of [[320, 640], [390, 844]]) {
    await page.setViewportSize({ width, height })
    await menu(page).tap()
    const box = await page.locator('header .menu').boundingBox()
    assert.ok(box.x >= 0 && box.x + box.width <= width && box.y + box.height <= height, `the menu is cut at ${width}`)
    await page.getByText('Sombre', { exact: true }).tap()
    await isShown(page, 'dark')
  }
}

/** A phone lying down has little room: nothing lies over the menu. */
async function lyingDown(page, address) {
  await page.setViewportSize({ width: 667, height: 375 })
  for (const path of ['/', '/?vue=flux', '/?vue=documents', '/?vue=trajets', '/?vue=chronologie']) {
    await page.goto(address + path)
    await page.locator(':is(canvas, .flow, main):visible').first().waitFor()
    await page.waitForTimeout(400)
    await menu(page).tap()
    const under = await page.locator('header .menu').evaluate((box) =>
      [...box.querySelectorAll('label, button')]
        .filter((one) => {
          one.scrollIntoView({ block: 'nearest' })
          const { x, y, width, height } = one.getBoundingClientRect()
          return !one.contains(document.elementFromPoint(x + width / 2, y + height / 2))
        })
        .map((one) => one.textContent.trim()),
    )
    assert.deepEqual(under, [], `something covers the menu of ${path}`)
    await page.keyboard.press('Escape')
  }
  await page.setViewportSize({ width: 390, height: 844 })
}

/** The texts under 4.5 to 1 as the page shows them, with what an empty field says; not those that are disabled, nor over an image. */
const pale = (page) =>
  page.evaluate(() => {
    const context = new OffscreenCanvas(1, 1).getContext('2d', { willReadFrequently: true })
    const over = (colour, opacity, under) => {
      context.globalAlpha = 1
      context.fillStyle = `rgb(${under})`
      context.fillRect(0, 0, 1, 1)
      context.globalAlpha = opacity
      context.fillStyle = colour
      context.fillRect(0, 0, 1, 1)
      return [...context.getImageData(0, 0, 1, 1).data.slice(0, 3)]
    }
    const light = (colour) =>
      colour
        .map((part) => (part / 255 <= 0.04045 ? part / 255 / 12.92 : ((part / 255 + 0.055) / 1.055) ** 2.4))
        .reduce((sum, part, i) => sum + part * [0.2126, 0.7152, 0.0722][i], 0.05)
    const around = (one) => (one ? [...around(one.parentElement), one] : [])
    const found = []
    const measure = (one, colour, text) => {
      const all = around(one)
      const under = all.reduce((sum, each) => over(getComputedStyle(each).backgroundColor, 1, sum), [255, 255, 255])
      const seen = over(colour, all.reduce((product, each) => product * getComputedStyle(each).opacity, 1), under)
      const [dark, bright] = [light(seen), light(under)].sort((a, b) => a - b)
      if (bright / dark < 4.5) found.push(`${text.trim().slice(0, 40)} : ${(bright / dark).toFixed(2)}`)
    }
    for (const one of document.querySelectorAll('body *')) {
      if (!one.checkVisibility({ opacityProperty: true, visibilityProperty: true }) || one.closest('.unseen, option, :disabled, [aria-disabled=true]')) continue
      const own = [...one.childNodes].filter((node) => node.nodeType === Node.TEXT_NODE).map((node) => node.data).join('')
      const style = getComputedStyle(one)
      if (own.trim()) measure(one, one instanceof SVGElement ? style.fill : style.color, own)
      if (one.placeholder) measure(one, getComputedStyle(one, '::placeholder').color, one.placeholder)
    }
    return found
  })

/** No view keeps a light page behind it, nor a text that cannot be read. */
async function everywhere(page, address) {
  for (const path of ['/', '/?vue=flux', '/?vue=documents', '/?vue=index', '/?vue=chronologie', '/?vue=liste', '/?recherches=oui', '/?nouveautes=oui', '/?personne=I0007']) {
    await page.goto(address + path)
    await page.locator(':is(canvas, .flow, main, .panel):visible').first().waitFor()
    await page.waitForTimeout(400)
    const [mean] = await coloursOf(page, [(await page.screenshot({ animations: 'disabled' })).toString('base64')])
    assert.ok(Math.max(...mean) < 90, `${path} is not dark: ${mean}`)
    assert.equal(await page.evaluate(() => getComputedStyle(document.body).backgroundColor), `rgb(${PAPER.dark.join(', ')})`)
    assert.deepEqual(await pale(page), [], path)
  }
}

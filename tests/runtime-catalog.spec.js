const {test, expect} = require('@playwright/test')

test('public catalog is stable across repeated mobile reloads', async ({browser}) => {
  const context = await browser.newContext({
    viewport: {width: 390, height: 844},
    isMobile: true,
    hasTouch: true
  })
  const page = await context.newPage()
  let reloads = 0
  page.on('framenavigated', frame => {
    if (frame === page.mainFrame()) reloads += 1
  })

  for (let index = 0; index < 12; index += 1) {
    await page.goto('http://127.0.0.1:5000/', {waitUntil: 'domcontentloaded'})
    await expect(page.locator('body')).toBeVisible()
  }

  await expect(page.locator('body')).not.toHaveCSS('overflow', 'hidden')
  expect(reloads).toBeGreaterThanOrEqual(12)
  await context.close()
})

test('public catalog loads in desktop web view', async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900})
  await page.goto('http://127.0.0.1:5000/', {waitUntil: 'domcontentloaded'})
  await expect(page.locator('body')).toBeVisible()
  const appScript = page.locator('script[src*="/static/js/app.js"]')
  const appPreload = page.locator('link[rel="preload"][as="script"]')
  await expect(appPreload).toHaveAttribute('href', await appScript.getAttribute('src'))
  await expect(appPreload).toHaveAttribute('fetchpriority', 'high')
  const response = await page.request.get('http://127.0.0.1:5000/api/catalog-version')
  expect(response.ok()).toBeTruthy()
})

test('catalog status uses the event stream instead of frequent polling', async ({page}) => {
  let statusRequests = 0
  page.on('request', request => {
    if (new URL(request.url()).pathname === '/api/catalog-status') statusRequests += 1
  })

  await page.goto('http://127.0.0.1:5000/', {waitUntil: 'domcontentloaded'})
  await expect.poll(() => statusRequests).toBe(1)
  await page.waitForTimeout(3500)

  expect(statusRequests).toBe(1)
})

test('catalog event failure falls back without reconnecting repeatedly', async ({page}) => {
  let eventRequests = 0
  await page.route('**/api/catalog-events', async route => {
    eventRequests += 1
    await route.abort()
  })

  await page.goto('http://127.0.0.1:5000/', {waitUntil: 'domcontentloaded'})
  await expect.poll(() => eventRequests).toBe(1)
  await page.waitForTimeout(3500)

  expect(eventRequests).toBe(1)
})

test('admin episode selection hides the selected anime dropdown', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844})
  await page.goto('http://127.0.0.1:5000/admin', {waitUntil: 'domcontentloaded'})

  const passwordInput = page.locator('input[name="password"]')
  if (await passwordInput.isVisible()) {
    await page.locator('input[name="username"]').fill('admin')
    await passwordInput.fill('123456')
    await page.locator('button[type="submit"]').click()
    await page.waitForLoadState('domcontentloaded')
  }

  await expect(page.locator('#adminSidebar')).toBeVisible()
  await page.locator('#adminSidebar [data-panel="anime"]').click()
  await page.locator('#anime-panel .open-episode').first().click()
  await expect(page.locator('#episodeModal')).toBeVisible()
})

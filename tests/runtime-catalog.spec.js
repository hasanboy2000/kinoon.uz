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
  let catalogStatusRequests = 0
  let catalogStatusResponses = 0
  let catalogEventRequests = 0
  let adminNavigations = 0
  page.on('request', request => {
    const pathname = new URL(request.url()).pathname
    if (pathname === '/api/catalog-status') catalogStatusRequests += 1
    if (pathname === '/api/catalog-events') catalogEventRequests += 1
  })
  page.on('framenavigated', frame => {
    if (frame === page.mainFrame() && new URL(frame.url()).pathname === '/admin') {
      adminNavigations += 1
    }
  })
  await page.route('**/api/catalog-status', route => {
    catalogStatusResponses += 1
    const revision = catalogStatusResponses === 1 ? 1 : 2
    return route.fulfill({
      json: {ok: true, revision, content_count: 0, episode_count: 0}
    })
  })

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
  await expect.poll(() => catalogStatusRequests).toBeGreaterThan(0)
  const navigationsAfterLogin = adminNavigations
  await expect.poll(() => catalogStatusRequests, {timeout: 12000}).toBeGreaterThan(1)
  await expect.poll(() => adminNavigations, {timeout: 5000}).toBeGreaterThan(navigationsAfterLogin)
  expect(catalogEventRequests).toBe(0)
  const selectFontSize = await page.locator('.episode-panel .panel-title select').first().evaluate(element => {
    const rules = Array.from(document.styleSheets).flatMap(sheet => Array.from(sheet.cssRules))
    return rules.find(rule => rule.selectorText === '.panel-title select')?.style.fontSize
  })
  expect(selectFontSize).toBe('10px')
  await page.locator('#adminSidebar [data-panel="anime"]').click()
  await expect(page.locator('#anime-panel')).toHaveCSS('animation-name', 'adminPanelEnter')
  await page.locator('#anime-panel .open-episode').first().click()
  await expect(page.locator('#episodeModal')).toBeVisible()
})

test('public sidebar displays the provided icons in order', async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900})
  await page.goto('http://127.0.0.1:5000/', {waitUntil: 'domcontentloaded'})

  const icons = page.locator('.desktop-sidebar-nav img')
  await expect(icons).toHaveCount(15)
  const iconNames = await icons.evaluateAll(elements =>
    elements.map(element => new URL(element.src).pathname.split('/').pop())
  )
  expect(iconNames).toEqual([
    '01-home.png',
    '02-favorites.png',
    '03-sections.png',
    '04-translate.png',
    '05-india.png',
    '06-uk.png',
    '07-uzbek.png',
    '08-turkey.png',
    '09-kazakhstan.png',
    '10-russia.png',
    '11-series.png',
    '12-anime.png',
    '13-trailers.png',
    '14-premieres.png',
    '15-collections.png'
  ])
  await expect.poll(() =>
    icons.evaluateAll(elements =>
      elements.every(element => element.complete && element.naturalWidth > 0)
    )
  ).toBe(true)
})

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
  const appScript = page.locator('script[src*="/static/img/app.js"]')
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

test('admin stays loaded when the catalog revision changes', async ({page}) => {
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
  await page.addInitScript(() => {
    sessionStorage.setItem('kinoon-pending-admin-revision', 'stale-revision')
    sessionStorage.setItem('kinoon-admin-retry-count', '0')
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
  await page.waitForTimeout(1000)
  expect(adminNavigations).toBe(navigationsAfterLogin)
  expect(await page.evaluate(() => sessionStorage.getItem('kinoon-pending-admin-revision'))).toBeNull()
  expect(catalogEventRequests).toBe(0)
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

test('catalog updates wait for an open video surface to close', async ({page}) => {
  const baseUrl = process.env.KINOON_BASE_URL || 'http://127.0.0.1:5000'
  let statusRevision = 1
  let documentNavigations = 0
  page.on('request', request => {
    if (request.isNavigationRequest() && request.frame() === page.mainFrame()) {
      documentNavigations += 1
    }
  })
  await page.route('**/api/catalog-status', route => route.fulfill({
    json: {ok: true, revision: statusRevision, content_count: 0, episode_count: 0}
  }))
  await page.addInitScript(() => {
    class MockEventSource extends EventTarget {
      constructor() {
        super()
        window.__catalogEventStream = this
        window.setTimeout(() => this.onopen?.(new Event('open')), 0)
      }

      close() {}
    }
    window.EventSource = MockEventSource
  })

  await page.goto(`${baseUrl}/`, {waitUntil: 'domcontentloaded'})
  await page.waitForResponse(response => new URL(response.url()).pathname === '/api/catalog-status')
  await page.waitForTimeout(100)
  await page.evaluate(() => {
    history.replaceState(history.state, '', '#watch/test-video')
    document.getElementById('playerModal').hidden = false
    const event = new Event('catalog-changed')
    Object.defineProperty(event, 'data', {
      value: JSON.stringify({revision: 2})
    })
    window.__catalogEventStream.dispatchEvent(event)
  })
  statusRevision = 2
  await page.waitForTimeout(500)
  expect(documentNavigations).toBe(1)

  await page.locator('#closePlayer').click()
  await expect.poll(() => documentNavigations).toBe(2)
  await expect(page.locator('#playerModal')).toBeHidden()
  await expect(page).not.toHaveURL(/#watch\//)
})

test('watch route does not reopen automatically after a page reload', async ({page}) => {
  const baseUrl = process.env.KINOON_BASE_URL || 'http://127.0.0.1:5000'
  await page.goto(`${baseUrl}/#home`, {waitUntil: 'domcontentloaded'})
  const firstVideo = page.locator('[data-player][data-content-id]').first()
  if (await firstVideo.count() === 0) test.skip(true, 'No public video is available in this test database')

  const contentId = await firstVideo.getAttribute('data-content-id')
  await page.evaluate(id => {
    location.hash = `#watch/${encodeURIComponent(id)}`
  }, contentId)
  await expect(page.locator('#detailModal')).toBeVisible()

  await page.reload({waitUntil: 'domcontentloaded'})
  await expect(page.locator('#detailModal')).toBeHidden()
  await expect(page).not.toHaveURL(/#watch\//)
})

test('new app version does not auto-open a saved watch route', async ({page}) => {
  const baseUrl = process.env.KINOON_BASE_URL || 'http://127.0.0.1:5000'
  await page.goto(`${baseUrl}/#home`, {waitUntil: 'domcontentloaded'})
  const firstVideo = page.locator('[data-player][data-content-id]').first()
  if (await firstVideo.count() === 0) test.skip(true, 'No public video is available in this test database')

  const contentId = await firstVideo.getAttribute('data-content-id')
  const updatedUrl = new URL(`${baseUrl}/?app-version-test=2`)
  updatedUrl.hash = `watch/${encodeURIComponent(contentId)}`
  await page.evaluate(() => sessionStorage.setItem('kinoon-app-version', 'previous-version'))
  await page.goto(updatedUrl.toString(), {waitUntil: 'domcontentloaded'})

  await expect(page.locator('#detailModal')).toBeHidden()
  await expect(page).not.toHaveURL(/#watch\//)
})

test('mobile inline player centers play and keeps seeking below the video', async ({page}) => {
  const baseUrl = process.env.KINOON_BASE_URL || 'http://127.0.0.1:5000'
  await page.setViewportSize({width: 390, height: 844})
  await page.goto(`${baseUrl}/#home`, {waitUntil: 'domcontentloaded'})
  await expect(page.locator('#detailInlineControls')).toBeHidden()
  expect(await page.locator('#detailInlineControls').evaluate(element =>
    element.previousElementSibling?.id
  )).toBe('detailInlineStage')

  await page.evaluate(() => {
    const detailModal = document.getElementById('detailModal')
    const stage = document.getElementById('detailInlineStage')
    const video = document.getElementById('detailInlineVideo')
    document.getElementById('detailInlineFullscreen').hidden = false
    detailModal.hidden = false
    stage.classList.add('is-playing', 'has-custom-video')
    video.hidden = false
    let paused = true
    Object.defineProperty(video, 'paused', {configurable: true, get: () => paused})
    video.play = () => {
      paused = false
      video.dispatchEvent(new Event('play'))
      return Promise.resolve()
    }
    video.pause = () => {
      paused = true
      video.dispatchEvent(new Event('pause'))
    }
    stage.requestFullscreen = () => {
      window.__fullscreenRequests = (window.__fullscreenRequests || 0) + 1
      return Promise.resolve()
    }
    video.dispatchEvent(new Event('pause'))
  })

  const centerPlay = page.locator('#detailInlineCenterPlay')
  await expect(centerPlay).toBeVisible()
  await expect(page.locator('#detailInlineControls')).toBeVisible()
  await page.locator('#detailInlineVideo').click({position: {x: 12, y: 12}})
  await expect(centerPlay).toBeHidden()
  await page.locator('#detailInlineVideo').click({position: {x: 12, y: 12}})
  await expect(centerPlay).toBeVisible()
  await page.locator('#detailInlineFullscreen').click()
  await expect.poll(() => page.evaluate(() => window.__fullscreenRequests)).toBe(1)
})

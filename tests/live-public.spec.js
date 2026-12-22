const {test, expect} = require('@playwright/test')

test('live public account and reload flow', async ({browser}) => {
  test.setTimeout(240_000)
  const context = await browser.newContext({
    viewport: {width: 390, height: 844},
    isMobile: true,
    hasTouch: true
  })
  const page = await context.newPage()
  await page.goto('https://kinoonuz.uz/', {waitUntil: 'domcontentloaded', timeout: 90_000})

  await page.locator('#profileToggle').click()
  await expect(page.locator('#authModal')).toBeVisible()
  await page.locator('#registerFromWelcome').click()
  await expect(page.locator('#accountRegisterStep')).toBeVisible()
  await page.locator('#registerPassword').fill('Test1234!')
  await page.locator('#createIdAccount').click()

  await expect(page.locator('#accountCreatedModal')).toBeVisible({timeout: 90_000})
  await expect(page.locator('#accountCreatedId')).not.toBeEmpty()

  for (let index = 0; index < 12; index += 1) {
    await page.waitForTimeout(300)
    await page.reload({waitUntil: 'domcontentloaded', timeout: 90_000})
    await expect(page.locator('body')).toBeVisible()
  }
  await context.close()
})

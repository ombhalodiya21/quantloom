import { expect, test } from '@playwright/test'

test('switches Obsidian and Sunlit themes without hydration warnings', async ({ page }) => {
  const hydrationWarnings: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error' && /hydration|did not match/i.test(message.text())) {
      hydrationWarnings.push(message.text())
    }
  })
  page.on('pageerror', (error) => {
    if (/hydration|did not match/i.test(error.message)) hydrationWarnings.push(error.message)
  })
  await page.addInitScript(() => localStorage.setItem('quantloom_theme', 'dark'))
  await page.goto('/lab')

  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expect(page.locator('[data-editor-theme="dark"]')).toBeVisible()
  await expect(page.locator('[data-chart-theme="dark"]')).toBeVisible()
  await expect.poll(() => page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe('rgb(17, 19, 24)')
  await page.getByRole('button', { name: 'Switch to light mode' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  await expect(page.locator('[data-editor-theme="light"]')).toBeVisible()
  await expect(page.locator('[data-chart-theme="light"]')).toBeVisible()
  await expect.poll(() => page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe('rgb(246, 247, 249)')
  await page.getByRole('button', { name: 'Switch to dark mode' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.getByRole('button', { name: 'Use system theme' }).click()
  await expect.poll(() => page.evaluate(() => localStorage.getItem('quantloom_theme'))).toBe('system')
  expect(hydrationWarnings).toEqual([])
})

import { expect, test } from '@playwright/test'

test.describe('QuantLoom Critical E2E Smoke Suite', () => {
  test('renders dark & light themes cleanly, switches symbols via Ctrl+K, runs AI Strategist, Backtest, Paper Order & Kill Switch', async ({
    page,
  }) => {
    const consoleErrors: string[] = []
    const pageErrors: string[] = []

    page.on('console', (msg) => {
      if (msg.type() === 'error') {
        consoleErrors.push(msg.text())
      }
    })
    page.on('pageerror', (err) => {
      pageErrors.push(String(err))
    })

    await page.goto('/lab')
    await expect(page.getByRole('navigation', { name: 'Workspace sections' }).getByRole('button', { name: 'Lab' })).toBeVisible()

    // 1. Verify Obsidian Dark then Sunlit Light rendering with zero console/hydration errors
    const darkBg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor)
    expect(darkBg).toBe('rgb(17, 19, 24)')

    const lightToggle = page.getByRole('button', { name: 'Switch to light mode' })
    await lightToggle.click()
    const lightBg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor)
    expect(lightBg).toBe('rgb(246, 247, 249)')

    // Restore dark theme
    await page.getByRole('button', { name: 'Switch to dark mode' }).click()
    await expect(page.locator('canvas').first()).toBeVisible()

    // 2. Command Palette (Ctrl+K) switches active symbol & updates Lightweight Chart
    await page.keyboard.press('Control+k')
    const cmdDialog = page.getByRole('dialog', { name: 'Command Palette' })
    await expect(cmdDialog).toBeVisible()
    const cmdInput = cmdDialog.getByPlaceholder(/Jump to symbol/i)
    await expect(cmdInput).toBeVisible()
    await cmdInput.fill('ETHUSDT')
    await cmdDialog.getByRole('button', { name: /ETHUSDT/i }).first().click()
    await expect(page.locator('#bt-symbol')).toHaveValue('ETHUSDT')

    // 3. AI Strategist offline quantitative synthesis + WFO/MC scorecard + Load into IDE
    await page.getByRole('button', { name: 'AI Strategist' }).click()
    await page.getByRole('button', { name: /Generate & Validate Strategy/i }).click()

    const verdictBadge = page.locator('span', {
      hasText: /^(PAPER-READY|REJECTED: OVERFIT \/ WEAK EDGE)$/,
    })
    await expect(verdictBadge.first()).toBeVisible({ timeout: 30_000 })
    await expect(page.getByText(/Walk-Forward Windows/i)).toBeVisible()
    await expect(page.getByText('MC 95% Drawdown')).toBeVisible()

    await page.getByRole('button', { name: 'Load Code into IDE' }).click()
    await expect(page.getByRole('button', { name: 'Run Backtest' })).toBeVisible()

    // 4. Run Backtest -> renders KPI metrics & tear sheet cleanly
    await page.getByRole('button', { name: 'Run Backtest' }).click()
    await expect(page.getByText('Total Return')).toBeVisible({ timeout: 25_000 })
    await expect(page.getByText('Sharpe (Ann.)')).toBeVisible()
    await expect(page.getByText('Max Drawdown')).toBeVisible()
    await expect(page.getByText('Equity Curve')).toBeVisible()

    // 5. Switch to Paper mode -> submit order updates Positions -> Kill Switch halts cleanly
    await page.getByRole('button', { name: 'Paper', exact: true }).click()
    await page.locator('#qt-qty').fill('0.05')
    await page.getByRole('button', { name: /Submit BUY MARKET/i }).click()
    await expect(page.getByText(/ETHUSDT.*\[FILLED\]/i)).toBeVisible({ timeout: 15_000 })
    await expect(page.locator('tbody').getByText('ETHUSDT').first()).toBeVisible()

    // Trigger Emergency Kill Switch then restore clean armed state
    await page.getByRole('button', { name: 'Emergency Kill Switch' }).click()
    await expect(page.getByText('HALTED')).toBeVisible({ timeout: 10_000 })
    await expect(page.getByRole('button', { name: 'Reset Kill Switch' })).toBeVisible()
    await page.getByRole('button', { name: 'Reset Kill Switch' }).click()
    await expect(page.getByRole('button', { name: 'Emergency Kill Switch' })).toBeVisible()

    // Filter out benign offline external-IP fetch/WS noise if network restricted, enforce zero React hydration/runtime errors
    const fatalConsoleErrors = consoleErrors.filter(
      (txt) =>
        /hydration|Minified React error|Uncaught|TypeError|ReferenceError/i.test(txt),
    )
    expect(pageErrors).toEqual([])
    expect(fatalConsoleErrors).toEqual([])
  })
})

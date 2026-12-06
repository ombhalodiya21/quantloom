#!/usr/bin/env node
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'

const require = createRequire(import.meta.url)

function resolvePlaywright() {
  if (process.env.PLAYWRIGHT_PATH && fs.existsSync(process.env.PLAYWRIGHT_PATH)) {
    return require(process.env.PLAYWRIGHT_PATH)
  }
  try {
    return require('playwright')
  } catch {
    const localAppData = process.env.LOCALAPPDATA || ''
    const npxCache = path.join(localAppData, 'npm-cache', '_npx')
    if (fs.existsSync(npxCache)) {
      for (const entry of fs.readdirSync(npxCache)) {
        const candidate = path.join(npxCache, entry, 'node_modules', 'playwright')
        if (fs.existsSync(candidate)) {
          return require(candidate)
        }
      }
    }
    throw new Error('Could not locate playwright package. Set PLAYWRIGHT_PATH.')
  }
}

const { chromium } = resolvePlaywright()

const BASE_URL = process.env.QUANTLOOM_FRONTEND_URL || 'http://localhost:3000'
const DEMO_EMAIL = process.env.DEMO_EMAIL || 'demo@quantloom.dev'
const DEMO_PASSWORD = process.env.DEMO_PASSWORD || 'QuantLoomDemo!2026'

const ROOT_DIR = process.cwd()
const SCREENSHOT_DIR = path.join(ROOT_DIR, 'docs', 'media', 'screenshots')
const DEMO_DIR = path.join(ROOT_DIR, 'docs', 'media', 'demos')
const TMP_VIDEO_DIR = path.join(ROOT_DIR, 'tmp_videos')

fs.mkdirSync(SCREENSHOT_DIR, { recursive: true })
fs.mkdirSync(DEMO_DIR, { recursive: true })
fs.rmSync(TMP_VIDEO_DIR, { recursive: true, force: true })
fs.mkdirSync(TMP_VIDEO_DIR, { recursive: true })

const qaDiagnostics = {
  visitedRoutes: [],
  pageErrors: [],
  consoleErrors: [],
  http5xx: [],
  brokenImages: [],
  screenshots: [],
  videos: [],
}

function attachListeners(page, routeLabel) {
  page.on('pageerror', (err) => {
    qaDiagnostics.pageErrors.push({ route: `${routeLabel} (${page.url()})`, message: String(err?.message || err) })
  })
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      qaDiagnostics.consoleErrors.push({ route: `${routeLabel} (${page.url()})`, text: msg.text() })
    }
  })
  page.on('response', (res) => {
    if (res.status() >= 500) {
      qaDiagnostics.http5xx.push({ route: `${routeLabel} (${page.url()})`, url: res.url(), status: res.status() })
    }
  })
}

async function waitForPageReady(page, routeLabel, waitMs = 900) {
  await page.waitForLoadState('domcontentloaded')
  try {
    await page.waitForLoadState('networkidle', { timeout: 6000 })
  } catch {
    // WebSocket streams stay open intentionally; ignore networkidle timeout
  }
  await page.evaluate(() => document.fonts?.ready)
  await page.waitForTimeout(waitMs)
  const broken = await page.evaluate(() => {
    return Array.from(document.images)
      .filter((img) => img.complete && img.naturalWidth === 0)
      .map((img) => img.getAttribute('src') || img.alt || 'unknown-img')
  })
  for (const src of broken) {
    qaDiagnostics.brokenImages.push({ route: routeLabel, src })
  }
  qaDiagnostics.visitedRoutes.push(routeLabel)
}

async function setTheme(page, mode) {
  const ariaLabel = mode === 'light' ? 'Switch to light mode' : 'Switch to dark mode'
  const btn = page.locator(`button[aria-label="${ariaLabel}"]`).first()
  if ((await btn.count()) > 0) {
    await btn.click()
  } else {
    await page.evaluate((m) => {
      localStorage.setItem('quantloom_theme', m)
      document.documentElement.setAttribute('data-theme', m)
    }, mode)
  }
  await page.waitForTimeout(450)
}

async function loginAsDemo(page) {
  await page.goto(`${BASE_URL}/login`, { waitUntil: 'domcontentloaded' })
  await waitForPageReady(page, '/login', 400)
  await page.fill('input[name="email"]', DEMO_EMAIL)
  await page.fill('input[name="password"]', DEMO_PASSWORD)
  await Promise.all([
    page.waitForURL((url) => !url.pathname.startsWith('/login'), { timeout: 10000 }),
    page.click('button[type="submit"], form button:not([type="button"])'),
  ])
  await waitForPageReady(page, '/lab (post-login)', 800)
}

async function capturePng(page, filename) {
  const outPath = path.join(SCREENSHOT_DIR, filename)
  await page.screenshot({ path: outPath, fullPage: false })
  const sizeBytes = fs.statSync(outPath).size
  qaDiagnostics.screenshots.push({ file: filename, sizeBytes })
  return outPath
}

async function runScreenshotsAndQa(browser) {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 2,
    colorScheme: 'dark',
  })
  const page = await context.newPage()
  attachListeners(page, 'main-qa')

  // 1. Landing Light & Dark
  await page.goto(`${BASE_URL}/`, { waitUntil: 'domcontentloaded' })
  await waitForPageReady(page, '/ (landing)', 900)
  await setTheme(page, 'light')
  await capturePng(page, 'landing-light.png')
  await setTheme(page, 'dark')
  await capturePng(page, 'landing-dark.png')

  // 2. Sign in as demo user and capture auth state for crisp zero-login demo recordings
  await loginAsDemo(page)
  const storageState = await context.storageState()
  const sessionJwt = await page.evaluate(() => sessionStorage.getItem('quantloom_session_jwt_v1') || '')

  // 3. Workstation IDE Dark (collapse watchlist when LoomAgent opens so Chart+Monaco+Ticket+Agent shine)
  await page.goto(`${BASE_URL}/lab/demo-proj-crypto`, { waitUntil: 'domcontentloaded' })
  await waitForPageReady(page, '/lab/demo-proj-crypto', 1600)
  await setTheme(page, 'dark')
  const collapseBtn = page.locator('aside button').first()
  if ((await collapseBtn.count()) > 0) {
    await collapseBtn.click()
    await page.waitForTimeout(250)
  }
  const loomBtn = page.getByRole('button', { name: /LoomAgent/i }).first()
  if ((await loomBtn.count()) > 0) {
    await loomBtn.click()
    await page.waitForTimeout(550)
  }
  await capturePng(page, 'lab-workstation-dark.png')

  // Restore watchlist & close LoomAgent for clean Light Workstation showcase
  const closeLoomBtn = page.locator('button[aria-label="Close LoomAgent drawer"]').first()
  if ((await closeLoomBtn.count()) > 0) {
    await closeLoomBtn.click()
    await page.waitForTimeout(250)
  }
  const expandBtn = page.locator('aside button').first()
  if ((await expandBtn.count()) > 0) {
    await expandBtn.click()
    await page.waitForTimeout(250)
  }
  await setTheme(page, 'light')
  await page.waitForTimeout(600)
  await capturePng(page, 'lab-workstation-light.png')

  // Switch back to Dark and capture Visual Bracket / OCO Modal with populated TP/SL Risk/Reward ladder
  await setTheme(page, 'dark')
  await page.waitForTimeout(400)
  const bracketBuilderBtn = page.getByRole('button', { name: /Open Visual Bracket \/ OCO Builder/i }).first()
  if ((await bracketBuilderBtn.count()) > 0) {
    await bracketBuilderBtn.click()
    await page.waitForTimeout(450)
    const tpInput = page.locator('input[placeholder="Target price"]').first()
    const slInput = page.locator('input[placeholder="Stop price"]').first()
    if ((await tpInput.count()) > 0 && (await slInput.count()) > 0) {
      await tpInput.fill('46200')
      await slInput.fill('43500')
      await page.waitForTimeout(350)
    }
    await capturePng(page, 'bracket-oco-modal.png')
    await page.keyboard.press('Escape')
    await page.waitForTimeout(250)
  }

  // 4. Prop-Desk Live Suite Dark & Light
  await page.goto(`${BASE_URL}/live/demo-paper-run-btc`, { waitUntil: 'domcontentloaded' })
  await waitForPageReady(page, '/live/demo-paper-run-btc', 1400)
  await setTheme(page, 'dark')
  await page.waitForTimeout(500)
  await capturePng(page, 'live-propdesk-dark.png')
  await setTheme(page, 'light')
  await page.waitForTimeout(600)
  await capturePng(page, 'live-propdesk-light.png')
  await setTheme(page, 'dark')

  // 5. Optimizer 2D Heatmap
  await page.goto(`${BASE_URL}/projects/demo-proj-crypto/optimize`, { waitUntil: 'domcontentloaded' })
  await waitForPageReady(page, '/projects/demo-proj-crypto/optimize', 1200)
  await page.evaluate(() => window.scrollTo(0, 260))
  await page.waitForTimeout(400)
  await capturePng(page, 'optimizer-heatmap.png')

  // 6. Pipeline + Research Notebook QA & Execute Cell before screenshot
  await page.goto(`${BASE_URL}/pipeline`, { waitUntil: 'domcontentloaded' })
  await waitForPageReady(page, '/pipeline', 900)
  await capturePng(page, 'pipeline-kanban.png')

  await page.goto(`${BASE_URL}/research/demo-proj-crypto`, { waitUntil: 'domcontentloaded' })
  await waitForPageReady(page, '/research/demo-proj-crypto', 1200)
  const runCellBtn = page.getByRole('button', { name: /Run \(Shift\+Enter\)|Run All/i }).first()
  if ((await runCellBtn.count()) > 0) {
    await runCellBtn.click()
    await page.waitForTimeout(2400)
  }
  await capturePng(page, 'pipeline-notebook.png')

  // 7. Data Library, Samples, Docs, Community Explorer QA
  await page.goto(`${BASE_URL}/data`, { waitUntil: 'domcontentloaded' })
  await waitForPageReady(page, '/data', 1000)
  await capturePng(page, 'docs-samples-data.png')

  for (const extraRoute of ['/samples', '/docs', '/strategies', '/backtests', '/projects']) {
    await page.goto(`${BASE_URL}${extraRoute}`, { waitUntil: 'domcontentloaded' })
    await waitForPageReady(page, extraRoute, 700)
  }

  await context.close()
  return { storageState, sessionJwt }
}

async function recordDemoFlow(browser, authSession, name, flowFn) {
  const videoOutDir = path.join(TMP_VIDEO_DIR, name)
  fs.mkdirSync(videoOutDir, { recursive: true })
  const context = await browser.newContext({
    viewport: { width: 1280, height: 720 },
    colorScheme: 'dark',
    storageState: authSession.storageState,
    recordVideo: { dir: videoOutDir, size: { width: 1280, height: 720 } },
  })
  await context.addInitScript(({ token }) => {
    if (token) {
      sessionStorage.setItem('quantloom_session_jwt_v1', token)
    }
    localStorage.setItem('quantloom_theme', 'dark')
    document.documentElement?.setAttribute('data-theme', 'dark')
  }, { token: authSession.sessionJwt })
  const page = await context.newPage()
  attachListeners(page, `video-${name}`)
  const video = page.video()

  try {
    await flowFn(page)
  } finally {
    await context.close()
  }
  const savedVideoPath = await video.path()
  qaDiagnostics.videos.push({ name, path: savedVideoPath })
}

async function main() {
  const browser = await chromium.launch({ headless: true })
  try {
    const authSession = await runScreenshotsAndQa(browser)

    // Video 1: Workstation -> Run Backtest -> Tear Sheet -> LoomAgent
    await recordDemoFlow(browser, authSession, '01-workstation-backtest-agent', async (page) => {
      await page.goto(`${BASE_URL}/lab/demo-proj-crypto`, { waitUntil: 'domcontentloaded' })
      await waitForPageReady(page, 'v1-lab', 1300)
      await page.waitForTimeout(900)
      const runBtn = page.getByRole('button', { name: /Run Backtest/i }).first()
      if ((await runBtn.count()) > 0) {
        await runBtn.click()
        await page.waitForTimeout(2400)
      }
      const tearBtn = page.getByRole('button', { name: /Tear Sheet/i }).first()
      if ((await tearBtn.count()) > 0) {
        await tearBtn.click()
        await page.waitForTimeout(1700)
      }
      const splitBtn = page.getByRole('button', { name: /Split Pane/i }).first()
      if ((await splitBtn.count()) > 0) {
        await splitBtn.click()
        await page.waitForTimeout(800)
      }
      const loomBtn = page.getByRole('button', { name: /LoomAgent/i }).first()
      if ((await loomBtn.count()) > 0) {
        await loomBtn.click()
        await page.waitForTimeout(1600)
      }
    })

    // Video 2: Optimizer Heatmap -> Pipeline -> Research Notebook
    await recordDemoFlow(browser, authSession, '02-optimizer-and-notebook', async (page) => {
      await page.goto(`${BASE_URL}/projects/demo-proj-crypto/optimize`, { waitUntil: 'domcontentloaded' })
      await waitForPageReady(page, 'v2-optimize', 1100)
      await page.waitForTimeout(900)
      await page.evaluate(() => window.scrollTo({ top: 300, behavior: 'smooth' }))
      await page.waitForTimeout(1400)

      await page.goto(`${BASE_URL}/pipeline`, { waitUntil: 'domcontentloaded' })
      await waitForPageReady(page, 'v2-pipeline', 900)
      await page.waitForTimeout(1400)

      await page.goto(`${BASE_URL}/research/demo-proj-crypto`, { waitUntil: 'domcontentloaded' })
      await waitForPageReady(page, 'v2-notebook', 1100)
      await page.waitForTimeout(900)
      const runCellBtn = page.getByRole('button', { name: /Run \(Shift\+Enter\)|Run All/i }).first()
      if ((await runCellBtn.count()) > 0) {
        await runCellBtn.click()
        await page.waitForTimeout(2200)
      }
    })

    // Video 3: Prop-Desk Live Suite -> Tabs -> Visual Bracket OCO Modal
    await recordDemoFlow(browser, authSession, '03-live-propdesk-and-bracket', async (page) => {
      await page.goto(`${BASE_URL}/live/demo-paper-run-btc`, { waitUntil: 'domcontentloaded' })
      await waitForPageReady(page, 'v3-live', 1200)
      await page.waitForTimeout(1100)
      for (const tabRegex of [/Orders/i, /Portfolio State/i, /Risk & News Monitor/i, /Statistics & Equity/i]) {
        const tabBtn = page.getByRole('button', { name: tabRegex }).first()
        if ((await tabBtn.count()) > 0) {
          await tabBtn.click()
          await page.waitForTimeout(1050)
        }
      }
      const bracketBtn = page.getByRole('button', { name: /^Bracket Order$/i }).first()
      if ((await bracketBtn.count()) > 0) {
        await bracketBtn.click()
        await page.waitForTimeout(600)
        const tpInput = page.locator('input[placeholder="Target price"]').first()
        const slInput = page.locator('input[placeholder="Stop price"]').first()
        if ((await tpInput.count()) > 0 && (await slInput.count()) > 0) {
          await tpInput.fill('46200')
          await slInput.fill('43500')
        }
        await page.waitForTimeout(1600)
      }
    })
  } finally {
    await browser.close()
  }

  console.log(JSON.stringify(qaDiagnostics, null, 2))
  const totalIssues =
    qaDiagnostics.pageErrors.length +
    qaDiagnostics.consoleErrors.length +
    qaDiagnostics.http5xx.length +
    qaDiagnostics.brokenImages.length
  if (totalIssues > 0) {
    console.error(`QA FAILED with ${totalIssues} runtime/UI issue(s).`)
    process.exit(1)
  }
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})

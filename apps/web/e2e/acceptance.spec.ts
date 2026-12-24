import { expect, test } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

const QA_DIR = path.resolve('../../artifacts/qa/screenshots')

test.beforeAll(() => {
  fs.mkdirSync(QA_DIR, { recursive: true })
})

test('landing page visual acceptance and interactive scroll stages', async ({ page }) => {
  const consoleErrors: string[] = []
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text())
  })

  await page.setViewportSize({ width: 1366, height: 768 })
  await page.goto('/')
  await page.waitForSelector('h1')
  await page.waitForTimeout(800)

  // Verify no horizontal overflow and crisp 2-line hero headline
  const overflowDesktop = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  )
  expect(overflowDesktop).toBe(false)
  await page.screenshot({ path: path.join(QA_DIR, 'landing-hero-1366.png') })

  // Scroll to Chapter B (Individually harmless)
  await page.locator('[data-scene="posts"]').scrollIntoViewIfNeeded()
  await page.waitForTimeout(450)
  await page.screenshot({ path: path.join(QA_DIR, 'landing-posts-1366.png') })

  // Scroll to Chapter C (Cinematic evidence graph + unrelated tray)
  await page.locator('[data-scene="connections"]').scrollIntoViewIfNeeded()
  await page.waitForTimeout(450)
  await expect(page.getByTestId('unrelated-tray')).toBeVisible()
  await page.screenshot({ path: path.join(QA_DIR, 'landing-connections-1366.png') })

  // Scroll to Chapter D (Tipping point)
  await page.locator('[data-scene="tipping"]').scrollIntoViewIfNeeded()
  await page.waitForTimeout(450)
  await page.screenshot({ path: path.join(QA_DIR, 'landing-tipping-1366.png') })

  // Scroll to Chapter E (Intervention demo manual stage verification)
  await page.locator('[data-scene="intervention"]').scrollIntoViewIfNeeded()
  await page.waitForTimeout(300)
  await page.getByRole('button', { name: 'Original' }).click()
  await expect(page.getByTestId('intervention-cost')).toContainText('0')
  await page.screenshot({ path: path.join(QA_DIR, 'landing-intervention-0.png') })

  await page.getByRole('button', { name: 'First blur' }).click()
  await expect(page.getByTestId('intervention-cost')).toContainText('1')
  await expect(page.getByText(/Still active/i)).toBeVisible()
  await page.screenshot({ path: path.join(QA_DIR, 'landing-intervention-1.png') })

  await page.getByRole('button', { name: 'Both blurs' }).click()
  await expect(page.getByTestId('intervention-cost')).toContainText('2')
  await expect(page.getByText(/Support paths broken/i)).toBeVisible()
  await page.screenshot({ path: path.join(QA_DIR, 'landing-intervention-2.png') })

  // Technology section wording check
  await page.locator('#technology').scrollIntoViewIfNeeded()
  await expect(
    page.getByText('saved fictional evidence and live deterministic analysis', {
      exact: false,
    }),
  ).toBeVisible()
  await page.screenshot({ path: path.join(QA_DIR, 'landing-tech-1366.png') })

  // Closing CTA
  await page.getByRole('heading', { name: /See what others could infer/i }).scrollIntoViewIfNeeded()
  await page.waitForTimeout(450)
  await page.screenshot({ path: path.join(QA_DIR, 'landing-closing-1366.png') })

  // Mobile hero check
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.waitForSelector('h1')
  await page.waitForTimeout(500)
  const overflowMobile = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  )
  expect(overflowMobile).toBe(false)
  await page.screenshot({ path: path.join(QA_DIR, 'landing-hero-mobile.png') })

  expect(consoleErrors.filter((e) => !e.includes('WebGL'))).toEqual([])
})

test('workspace core flows: graph, exclude/restore p3, fix plan, replay separation', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  await page.goto('/workspace')
  await expect(page.getByText('1 finding')).toBeVisible()
  await page.waitForTimeout(400)
  await page.screenshot({ path: path.join(QA_DIR, 'workspace-desktop-1366.png') })

  // Select finding node -> inspector shows full statement
  await page.getByRole('button', { name: /inference:/i }).click()
  await page.waitForTimeout(250)
  await page.screenshot({ path: path.join(QA_DIR, 'workspace-inspector-1366.png') })

  // Exclude Post 3 -> finding disappears & Simulated badge appears
  const post3Card = page.locator('article').nth(2)
  await post3Card.getByRole('button', { name: /Exclude/i }).click()
  await expect(page.getByText('No rules triggered with current selection')).toBeVisible()
  await expect(page.getByText('Simulated').first()).toBeVisible()

  // Restore Post 3 -> finding returns
  await post3Card.getByRole('button', { name: /Restore/i }).click()
  await expect(page.getByText('1 finding')).toBeVisible()

  // Minimal fix drawer (Simulated · verified: false, cost 2)
  await page.getByRole('button', { name: /Find minimal fix/i }).first().click()
  await expect(page.getByText('Simulated · verified: false')).toBeVisible()
  await expect(page.getByText('Total cost 2')).toBeVisible()
  await page.waitForTimeout(250)
  await page.screenshot({ path: path.join(QA_DIR, 'workspace-fix-1366.png') })
  await page.getByRole('button', { name: 'Close panel' }).click()

  // Historical replay drawer (separate Gemini caption_edit on p3, cost 3)
  await page.getByRole('button', { name: /Historical replay/i }).click()
  await expect(page.getByText('Previously verified · saved run')).toBeVisible()
  await expect(page.getByText('caption edit on p3 (cost 3)', { exact: true })).toBeVisible()
  await page.waitForTimeout(250)
  await page.screenshot({ path: path.join(QA_DIR, 'workspace-replay-1366.png') })
  await page.getByRole('button', { name: 'Close panel' }).click()

  // Switch to Tara (home_routine_exposure, Sev 5, no historical replay)
  await page.getByRole('button', { name: 'Tara' }).first().click()
  await expect(page.getByText('Home routine exposure').first()).toBeVisible()
  await expect(page.getByRole('button', { name: /Historical replay/i })).toHaveCount(0)
  await page.waitForTimeout(250)
  await page.screenshot({ path: path.join(QA_DIR, 'workspace-tara-1366.png') })

  // Switch to Arjun (negative control, no rules triggered)
  await page.getByRole('button', { name: 'Arjun' }).first().click()
  await expect(page.getByText('No rules triggered with current selection')).toBeVisible()
  await expect(page.getByRole('button', { name: /Historical replay/i })).toHaveCount(0)
  await page.waitForTimeout(250)
  await page.screenshot({ path: path.join(QA_DIR, 'workspace-arjun-1366.png') })

  // Switch back to Mira -> replay returns
  await page.getByRole('button', { name: 'Mira' }).first().click()
  await expect(page.getByRole('button', { name: /Historical replay/i })).toBeVisible()
  await expect(page.getByText('1 finding')).toBeVisible()

  // Mobile workspace check
  await page.setViewportSize({ width: 390, height: 844 })
  await page.waitForTimeout(300)
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  )
  expect(overflow).toBe(false)
  await page.screenshot({ path: path.join(QA_DIR, 'workspace-mobile.png') })
})

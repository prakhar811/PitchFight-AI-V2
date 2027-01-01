import { test } from '@playwright/test'

// Visual QA pass: walks the whole product against the deterministic E2E
// backend and captures one screenshot per screen into test-results/screens
// (gitignored) so each route can be compared against its reference in
// docs/Design/layout reference/. Not an assertion suite — it exists so a
// visual regression can be eyeballed quickly after any styling change.
const DIR = 'test-results/screens'

test('capture every screen', async ({ page }) => {
  test.setTimeout(120_000)
  await page.setViewportSize({ width: 1440, height: 900 })
  const email = `shot-${Date.now()}@example.com`

  const shot = async (name: string) => {
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.waitForTimeout(700)
    await page.screenshot({ path: `${DIR}/${name}.png`, fullPage: false })
  }

  await page.goto('/')
  await shot('01-landing')

  await page.goto('/auth')
  await shot('02-auth-signin')
  await page.getByRole('tab', { name: /create account/i }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('correcthorse123')
  await shot('03-auth-register')
  await page.getByRole('button', { name: /create account/i }).click()

  await page.waitForURL(/\/dashboard/)
  await shot('04-dashboard-empty')

  await page.getByRole('main').getByRole('link', { name: /enter arena/i }).click()
  await page.waitForURL(/\/arena\/new\/pitch/)
  await shot('05-pitch-setup-blank')
  await page.getByRole('button', { name: /use sample pitch/i }).click()
  await shot('06-pitch-setup-filled')

  await page.getByRole('button', { name: /continue to opponent selection/i }).click()
  await page.waitForURL(/\/arena\/new\/judge/)
  await shot('07-judge-selection')
  await page.getByText('Skeptical VC').click()
  await page.getByText('Boardroom').click()
  await shot('08-judge-selected')

  await page.getByRole('button', { name: /continue to ready check/i }).click()
  await page.waitForURL(/\/arena\/new\/ready/)
  await shot('09-ready-check')

  await page.getByRole('button', { name: /start battle/i }).click()
  await page.waitForURL(/\/arena\/[0-9a-f-]+$/, { timeout: 20_000 })
  await shot('10-arena')

  // one answer in flight, to capture the thinking state
  await page.getByLabel('Your response').fill('We have 500 paying users growing 20% MoM.')
  await page.getByRole('button', { name: /submit answer/i }).click()
  await page.waitForTimeout(120)
  await page.screenshot({ path: `${DIR}/11-arena-thinking.png` })

  for (let round = 0; round < 6; round++) {
    const textarea = page.getByLabel('Your response')
    if (!(await textarea.isVisible().catch(() => false))) break
    await textarea.fill('We have 500 paying users and grew 20% month over month.')
    await page.getByRole('button', { name: /submit answer/i }).click()
    await page.waitForTimeout(500)
  }

  await page.waitForURL(/\/score$/, { timeout: 25_000 })
  await shot('12-pitch-scorecard')

  await page.getByRole('button', { name: /retry an answer/i }).click()
  await page.waitForURL(/\/retry$/)
  await shot('13-retry-empty')
  await page.getByLabel('Improved answer').fill('500 paying users, $10k MRR, 20% MoM growth.')
  await page.getByRole('button', { name: /submit improved answer/i }).click()
  await page.getByText(/^(Improved|Not there yet)$/).waitFor({ timeout: 20_000 })
  await shot('14-retry-feedback')

  await page.getByRole('button', { name: /back to scorecard/i }).click()
  await page.waitForURL(/\/score$/)
  await page.getByRole('button', { name: /enter negotiation/i }).click()
  await page.waitForURL(/\/deal$/)
  await shot('15-deal-empty')

  await page.getByLabel('Your message').fill('We are raising $500k at a $5M cap.')
  await page.getByRole('button', { name: /^send$/i }).click()
  await page.waitForTimeout(1500)
  await shot('16-deal-conversation')

  await page.getByLabel('Your message').fill("Let's close at those terms.")
  await page.getByRole('button', { name: /finalize negotiation/i }).click()
  await page.waitForURL(/\/report$/, { timeout: 25_000 })
  await shot('17-final-report')
  await page.screenshot({ path: `${DIR}/18-final-report-full.png`, fullPage: true })

  await page.getByRole('link', { name: /^pitch history$/i }).click()
  await page.waitForURL(/\/history$/)
  await shot('19-history')

  await page.getByText('StudyPlanner AI').first().click()
  await page.waitForURL(/\/history\/[0-9a-f-]+$/)
  await shot('20-replay')

  // mobile composition check
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/dashboard')
  await shot('21-dashboard-mobile')
})

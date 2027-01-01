import { expect, test } from '@playwright/test'

// One complete, deterministic walkthrough against the local backend running
// scripts/run_e2e_backend.py's scripted AI (see that file's docstring) —
// never Modal/vLLM/Nemotron. Covers register -> dashboard -> full setup
// wizard -> a full 6-round battle -> pitch score -> retry -> deal ->
// finalize -> final report -> history -> replay.
test('full deterministic battle flow', async ({ page }) => {
  const email = `pw-${Date.now()}@example.com`

  await page.goto('/auth')
  await page.getByRole('tab', { name: /create account/i }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('correcthorse123')
  await page.getByRole('button', { name: /create account/i }).click()

  await expect(page).toHaveURL(/\/dashboard/)
  await expect(page.getByText(/haven't entered the arena yet/i)).toBeVisible()

  await page.getByRole('main').getByRole('link', { name: /enter arena/i }).click()
  await expect(page).toHaveURL(/\/arena\/new\/pitch/)

  await page.getByRole('button', { name: /use sample pitch/i }).click()
  await page.getByRole('button', { name: /continue to opponent selection/i }).click()

  await expect(page).toHaveURL(/\/arena\/new\/judge/)
  await page.getByText('Skeptical VC').click()
  await page.getByText('Boardroom').click()
  await page.getByRole('button', { name: /continue to ready check/i }).click()

  await expect(page).toHaveURL(/\/arena\/new\/ready/)
  await page.getByRole('button', { name: /start battle/i }).click()

  await expect(page).toHaveURL(/\/arena\/[0-9a-f-]+$/, { timeout: 15_000 })

  for (let round = 0; round < 6; round++) {
    const textarea = page.getByLabel('Your response')
    await expect(textarea).toBeVisible({ timeout: 15_000 })
    await textarea.fill('We have 500 paying users and grew 20% month over month.')
    await page.getByRole('button', { name: /submit answer/i }).click()
    await page.waitForTimeout(300)
  }

  await expect(page).toHaveURL(/\/score$/, { timeout: 20_000 })
  await expect(page.getByText('Overall pitch score')).toBeVisible()

  await page.getByRole('button', { name: /retry an answer/i }).click()
  await expect(page).toHaveURL(/\/retry$/)
  await page.getByLabel('Improved answer').fill('500 paying users, $10k MRR, growing 20% MoM.')
  await page.getByRole('button', { name: /submit improved answer/i }).click()
  await expect(page.getByText(/^(Improved|Not there yet)$/)).toBeVisible({ timeout: 15_000 })
  await page.getByRole('button', { name: /back to scorecard/i }).click()

  await expect(page).toHaveURL(/\/score$/)
  await expect(page.getByText('Overall pitch score')).toBeVisible({ timeout: 15_000 })
  const enterNegotiation = page.getByRole('button', { name: /enter negotiation/i })
  const finish = page.getByRole('button', { name: /^finish$/i })
  await expect(enterNegotiation.or(finish)).toBeVisible({ timeout: 15_000 })
  if (await enterNegotiation.isVisible()) {
    await enterNegotiation.click()
    await expect(page).toHaveURL(/\/deal$/)

    await page.getByLabel('Your message').fill('We are looking for $500k at a $5M cap.')
    await page.getByRole('button', { name: /^send$/i }).click()
    await page.waitForTimeout(1000)

    await page.getByLabel('Your message').fill("Let's lock in those terms.")
    await page.getByRole('button', { name: /finalize negotiation/i }).click()
    await expect(page).toHaveURL(/\/report$/, { timeout: 20_000 })
  } else {
    await finish.click()
    await expect(page).toHaveURL(/\/report$/, { timeout: 20_000 })
  }

  await expect(page.getByText(/final battle report/i)).toBeVisible()

  await page.getByRole('link', { name: /^pitch history$/i }).click()
  await expect(page).toHaveURL(/\/history$/)
  await expect(page.getByText('StudyPlanner AI', { exact: true })).toBeVisible()

  await page.getByText('StudyPlanner AI', { exact: true }).click()
  await expect(page).toHaveURL(/\/history\/[0-9a-f-]+$/)
  await expect(page.getByText('Final score')).toBeVisible()
})

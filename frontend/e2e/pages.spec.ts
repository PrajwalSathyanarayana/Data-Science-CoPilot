import { expect, test } from '@playwright/test'

// Pages that don't need an analysis: the legal texts, addresses that don't exist, and sign-in being off on a copy
// of Strata without accounts.

test('the legal page switches between the privacy policy and the terms', async ({ page }) => {
  await page.goto('/legal#terms')
  await expect(page.getByRole('tab', { name: /Terms/ })).toHaveAttribute('aria-selected', 'true')
  await page.getByRole('tab', { name: /Privacy/ }).click()
  await expect(page).toHaveURL(/#privacy$/)
})

test('an unknown address and an unknown sample show the not-found page', async ({ page }) => {
  for (const address of ['/no-such-page', '/samples/not-a-sample']) {
    await page.goto(address)
    await expect(page.getByRole('heading', { name: "There's nothing here" })).toBeVisible()
  }
})

test('without accounts, the sign-in page says so', async ({ page }) => {
  await page.goto('/signin')
  await expect(page.getByRole('heading', { name: "Sign-in isn't set up here" })).toBeVisible()
})

import { expect, test } from '@playwright/test'

// The sample reports: opened from the home page's cards, served from the committed examples/ folder, open to
// everyone, with downloads that need no sign-in.

test('open a sample report from the home page and download its PDF', async ({ page }) => {
  await page.goto('/')
  await page.locator('a[href="/samples/hospital-readmissions"]').first().click()

  await expect(page).toHaveURL('/samples/hospital-readmissions')
  await expect(page.getByRole('heading', { level: 1, name: 'hospital_readmissions.xlsx' })).toBeVisible()
  const strip = page.getByRole('region', { name: 'About this sample' })
  await expect(strip).toContainText('A sample report on made-up data. It is a real Strata run, shown read-only.')
  await expect(page.getByText('More about your data', { exact: true }).first()).toBeVisible()

  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'PDF report' }).click()
  expect((await download).suggestedFilename()).toBe('hospital-readmissions-report.pdf')

  // The made-up data itself, under its own name, to try the upload with
  const data = page.waitForEvent('download')
  await strip.getByRole('link', { name: 'Download the data' }).click()
  expect((await data).suggestedFilename()).toBe('hospital_readmissions.xlsx')

  await strip.getByRole('link', { name: 'Analyse your own file' }).click()
  await expect(page).toHaveURL('/')
})

test('every sample on the home page opens', async ({ page }) => {
  for (const [slug, file] of [
    ['hospital-readmissions', 'hospital_readmissions.xlsx'],
    ['online-orders', 'online_orders.csv'],
    ['city-energy-daily', 'city_energy_daily.csv'],
    ['customer-usage', 'customer_usage.csv'],
  ]) {
    await page.goto(`/samples/${slug}`)
    await expect(page.getByRole('heading', { level: 1, name: file })).toBeVisible()
  }
})

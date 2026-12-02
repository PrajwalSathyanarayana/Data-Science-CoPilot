import path from 'node:path'

import { expect, test } from '@playwright/test'

// The main journey: choose a file on the home page, answer what the file needs, start the analysis, watch it run,
// read the report and take its downloads. The server's stand-in for Claude declines everything, so the report is
// built from the tools' own findings.

const WEATHER = path.join(import.meta.dirname, '..', '..', 'tests', 'sample_data', 'weather_ddmm.csv')

test('upload a file, analyse it and download the report', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel('Choose a CSV or Excel file').setInputFiles(WEATHER)
  // The server reads the file and says what it found before going on
  await expect(page.getByText('Checked: 340 rows and 5 columns, ready to set up.')).toBeVisible()
  await page.getByRole('button', { name: 'Continue' }).click()

  // The setup page: the file's name, and an Analyse button once every question is answered
  await expect(page.getByRole('heading', { level: 1, name: 'weather_ddmm.csv' })).toBeVisible()
  const dayFirst = page.getByRole('button', { name: 'Day/month (31/12)' })
  if (await dayFirst.isVisible()) await dayFirst.click()
  await page.getByRole('button', { name: 'Analyse' }).click()

  // Progress, then the report on the same address
  await expect(page).toHaveURL(/\/reports\/[0-9a-f]{32}$/)
  // The progress page shows the file name too, so wait for what only the finished report has
  await expect(page.getByRole('heading', { name: 'Take it with you' })).toBeVisible({ timeout: 90_000 })
  await expect(page).toHaveTitle('Report: weather_ddmm.csv - Strata')
  const title = page.getByRole('heading', { level: 1, name: 'weather_ddmm.csv' })
  await expect(
    page.getByRole('navigation', { name: 'Report sections' }).getByRole('link', { name: 'Findings' }),
  ).toBeVisible()

  // Both downloads come from signed links that work straight away
  const header = page.locator('header', { has: title })
  for (const [button, file] of [
    ['PDF report', 'report.pdf'],
    ['Notebook', 'notebook.ipynb'],
  ]) {
    const download = page.waitForEvent('download')
    await header.getByRole('button', { name: button }).click()
    expect((await download).suggestedFilename()).toBe(file)
  }
})

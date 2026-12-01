import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'

import { fileProblem } from '@/api/upload'
import { renderAt } from '@/test/render'
import { server, WEATHER_PREVIEW } from '@/test/server'

import { loadPreview } from './previewStore'

function csv(name: string, text = 'a,b\n1,2\n', size?: number): File {
  const file = new File([text], name, { type: 'text/csv' })
  if (size !== undefined) Object.defineProperty(file, 'size', { value: size })
  return file
}

describe('checks made in the browser before anything is sent', () => {
  it.each([
    [csv('report.pdf'), "report.pdf isn't a spreadsheet. Strata reads CSV, XLSX and XLS files."],
    [csv('notes'), "notes isn't a spreadsheet. Strata reads CSV, XLSX and XLS files."],
    [csv('empty.csv', ''), 'empty.csv is empty.'],
    [csv('big.csv', 'x', 63.2 * 1024 * 1024), /big\.csv is 63\.2 MB\. Strata takes files up to 50 MB/],
  ])('%s', (file, message) => {
    expect(fileProblem(file)).toMatch(message)
  })

  it('accepts CSV and Excel, in any case', () => {
    expect([fileProblem(csv('a.csv')), fileProblem(csv('b.XLSX')), fileProblem(csv('c.xls'))]).toEqual([
      null,
      null,
      null,
    ])
  })
})

describe('the upload area', () => {
  const choose = (file: File) => userEvent.upload(screen.getByLabelText('Choose a CSV or Excel file'), file)

  it('uploads, shows the check, and carries the file on to the setup page', async () => {
    server.use(http.post('*/api/preview', () => HttpResponse.json(WEATHER_PREVIEW)))
    const { router } = renderAt('/')
    await choose(csv('weather_ddmm.csv'))
    expect(await screen.findByText('Checked: 340 rows and 5 columns, ready to set up.')).toBeInTheDocument()
    expect(loadPreview()?.preview_id).toBe(WEATHER_PREVIEW.preview_id)
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
    expect(router.state.location.pathname).toBe('/analyze')
  })

  it('says what is wrong without sending a file that is not a spreadsheet', async () => {
    let sent = false
    server.use(http.post('*/api/preview', () => ((sent = true), HttpResponse.json(WEATHER_PREVIEW))))
    renderAt('/')
    await userEvent.upload(screen.getByLabelText('Choose a CSV or Excel file'), csv('report.pdf'), {
      applyAccept: false,
    })
    expect(await screen.findByRole('alert')).toHaveTextContent("report.pdf isn't a spreadsheet")
    expect(sent).toBe(false)
    expect(screen.getByRole('button', { name: 'Choose another file' })).toBeInTheDocument()
  })

  it("shows the server's reason when the file can't be read", async () => {
    server.use(
      http.post('*/api/preview', () =>
        HttpResponse.json(
          { detail: 'Could not read the file as Excel (xlsx): File is not a zip file' },
          { status: 400 },
        ),
      ),
    )
    renderAt('/')
    await choose(new File(['not excel'], 'survey.xlsx'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not read the file as Excel')
  })

  it('names the file when the server says it is too large', async () => {
    server.use(
      http.post('*/api/preview', () => HttpResponse.json({ detail: 'The file is too large.' }, { status: 413 })),
    )
    renderAt('/')
    await choose(csv('huge.csv'))
    expect(await screen.findByRole('alert')).toHaveTextContent('huge.csv is too large. Strata takes files up to 50 MB.')
  })

  it('lights up while a file is dragged over it', async () => {
    renderAt('/')
    const zone = screen.getByTestId('drop-zone')
    zone.dispatchEvent(new Event('dragover', { bubbles: true, cancelable: true }))
    await waitFor(() => expect(screen.getByText('Drop it to upload')).toBeInTheDocument())
    zone.dispatchEvent(new Event('dragleave', { bubbles: true }))
    await waitFor(() => expect(screen.getByText('Drop a CSV or Excel file here')).toBeInTheDocument())
  })
})

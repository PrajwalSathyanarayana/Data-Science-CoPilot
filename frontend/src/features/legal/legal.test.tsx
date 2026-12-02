import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import privacyText from '../../../../legal/privacy.md?raw'
import termsText from '../../../../legal/terms.md?raw'
import { renderAt } from '@/test/render'

import { LEGAL_DOCS } from './documents'
import { parseInline, parseLegal } from './legalText'

const squash = (text: string) => text.replace(/\s+/g, ' ').trim()

// Every line of a legal file as a reader sees it: markup removed, links reduced to their words. The Contents
// heading is the only line the page writes differently (it draws its own contents box with the same entries).
function readableLines(markdown: string): string[] {
  return markdown
    .replace(/\r\n/g, '\n')
    .split('\n')
    .filter((line) => line.trim() && !/^\|[\s|:-]+\|$/.test(line) && line !== '## Contents')
    .flatMap((line) => (line.startsWith('|') ? line.split('|') : [line]))
    .map((line) =>
      squash(
        line
          .replace(/^#{1,2} |^- |^\d+\.\s+/, '')
          .replace(/\*\*/g, '')
          .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1'),
      ),
    )
    .filter(Boolean)
}

describe('the legal files', () => {
  it.each([
    ['privacy', privacyText],
    ['terms', termsText],
  ])('%s: the Contents list matches the numbered sections, in order', (key, text) => {
    const doc = parseLegal(text, key)
    expect(doc.contents).toEqual(doc.sections.map((s) => s.heading.replace(/^\d+\.\s+/, '')))
    expect(doc.sections.map((s) => s.id)).toEqual(doc.sections.map((_, n) => `${key}-${n + 1}`))
  })

  it('reads the title, effective date and contact from the top of each file', () => {
    expect(LEGAL_DOCS.privacy.title).toBe('Strata Privacy Policy')
    expect(LEGAL_DOCS.terms.title).toBe('Strata Terms of Service')
    for (const doc of Object.values(LEGAL_DOCS)) {
      expect(doc.effectiveDate).toMatch(/\d{4}$/)
      expect(doc.contact).toMatch(/@/)
    }
  })

  it('finds the providers table with every row', () => {
    const providers = LEGAL_DOCS.privacy.sections[5]?.blocks.find((b) => b.kind === 'table')
    expect(providers?.kind === 'table' && providers.head).toEqual(['Provider', 'What it does', 'What it receives'])
    expect(providers?.kind === 'table' && providers.rows.length).toBe(6)
  })
})

describe('reading the legal text', () => {
  it('finds bold, links to the other file and email addresses', () => {
    expect(parseInline('**Know** what we keep. Email a@b.com. See our [Privacy Policy](privacy.md)')).toEqual([
      { kind: 'bold', text: 'Know' },
      { kind: 'text', text: ' what we keep. Email ' },
      { kind: 'email', text: 'a@b.com' },
      { kind: 'text', text: '. See our ' },
      { kind: 'link', text: 'Privacy Policy', href: '/legal#privacy' },
    ])
  })

  it('refuses a link to anywhere it does not know', () => {
    expect(() => parseInline('[here](javascript:alert(1))')).toThrow(/Unknown link target/)
    expect(() => parseInline('[here](http://example.com)')).toThrow(/Unknown link target/)
  })

  // Anything the page can't draw must fail here, not vanish from the site
  it.each([
    ['a smaller heading', '### Details'],
    ['a numbered list', '1. First'],
    ['a quote', '> Note'],
    ['code', '```'],
    ['an unclosed bold', 'This is **important'],
  ])('refuses %s', (_, line) => {
    const text = `# T\n\nEffective date: 1 Jan 2026\nContact: a@b.com\n\n## 1. One\n\n${line}\n`
    expect(() => parseLegal(text, 'x')).toThrow()
  })

  it('refuses a file without its effective date', () => {
    expect(() => parseLegal('# T\n\nContact: a@b.com\n\n## 1. One\n\nText\n', 'x')).toThrow(/Effective date/)
  })
})

describe('the Legal page', () => {
  it.each([
    ['/legal', privacyText],
    ['/legal#terms', termsText],
  ])('%s shows every line of its file', (path, text) => {
    renderAt(path)
    const page = squash(screen.getByRole('tabpanel').textContent ?? '')
    const missing = readableLines(text).filter((line) => !page.includes(line))
    expect(missing).toEqual([])
  })

  it('opens Privacy by default and switches tabs', async () => {
    renderAt('/legal')
    expect(screen.getByRole('tab', { name: 'Privacy' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('heading', { level: 1, name: 'Strata Privacy Policy' })).toBeInTheDocument()
    expect(document.title).toBe('Privacy Policy - Strata')
    await userEvent.click(screen.getByRole('tab', { name: 'Terms' }))
    expect(screen.getByRole('tab', { name: 'Terms' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('heading', { level: 1, name: 'Strata Terms of Service' })).toBeInTheDocument()
  })

  it('lists every section in the contents box, linked to it', () => {
    renderAt('/legal#terms')
    const contents = screen.getByRole('navigation', { name: 'Contents' })
    const links = within(contents).getAllByRole('link')
    expect(links).toHaveLength(13)
    expect(links[3]).toHaveTextContent('4. Free use and limits')
    expect(links[3]).toHaveAttribute('href', '/legal#terms-4')
    expect(document.getElementById('terms-4')).toHaveAccessibleName('4. Free use and limits')
  })

  it('opens the Terms tab from a section address', () => {
    renderAt('/legal#terms-9')
    expect(screen.getByRole('tab', { name: 'Terms' })).toHaveAttribute('aria-selected', 'true')
  })

  it("takes the Terms' link to the Privacy Policy to the Privacy tab", async () => {
    renderAt('/legal#terms')
    const intro = screen.getAllByRole('link', { name: 'Privacy Policy' })[0]
    expect(intro).toHaveAttribute('href', '/legal#privacy')
    await userEvent.click(intro!)
    expect(screen.getByRole('tab', { name: 'Privacy' })).toHaveAttribute('aria-selected', 'true')
  })

  it('makes the contact address an email link and no longer lists Microsoft', () => {
    renderAt('/legal')
    const panel = screen.getByRole('tabpanel')
    expect(within(panel).getAllByRole('link', { name: LEGAL_DOCS.privacy.contact })[0]).toHaveAttribute(
      'href',
      `mailto:${LEGAL_DOCS.privacy.contact}`,
    )
    expect(panel).not.toHaveTextContent(/Microsoft/)
    expect(within(panel).getByRole('cell', { name: 'Google, GitHub' })).toBeInTheDocument()
  })
})

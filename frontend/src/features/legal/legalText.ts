// Turns the committed legal/privacy.md and legal/terms.md into blocks the Legal page lays out, so the page always
// shows exactly the text that is on GitHub. It reads only what those files use (title, effective date, contact,
// paragraphs, bullet lists, tables, bold, links) and throws on anything else, so a new kind of line can never
// disappear from the page without a test failing.

export type Inline =
  | { kind: 'text'; text: string }
  | { kind: 'bold'; text: string }
  | { kind: 'link'; text: string; href: string }
  | { kind: 'email'; text: string }

export type Block =
  | { kind: 'paragraph'; inlines: Inline[] }
  | { kind: 'list'; items: Inline[][] }
  | { kind: 'table'; head: string[]; rows: Inline[][][] } // each row's cells, each cell's text

export interface Section {
  id: string // e.g. "privacy-3": the address of the section on the page
  heading: string // e.g. "3. Information we collect"
  blocks: Block[]
}

export interface LegalDoc {
  title: string
  effectiveDate: string
  contact: string
  intro: Block[]
  contents: string[] // the file's own Contents list, kept to check it against the headings
  sections: Section[]
}

// Links between the two files point at the other file; on the site they point at the other tab
const LOCAL_LINKS: Record<string, string> = { 'privacy.md': '/legal#privacy', 'terms.md': '/legal#terms' }

const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g

function withEmails(text: string, out: Inline[]) {
  let last = 0
  for (const match of text.matchAll(EMAIL)) {
    // A sentence that ends with an address leaves the full stop outside the link
    const address = match[0].replace(/\.$/, '')
    if (match.index > last) out.push({ kind: 'text', text: text.slice(last, match.index) })
    out.push({ kind: 'email', text: address })
    last = match.index + address.length
  }
  if (last < text.length) out.push({ kind: 'text', text: text.slice(last) })
}

// Bold (**...**), links ([text](target)) and email addresses inside one line of text
export function parseInline(text: string): Inline[] {
  const out: Inline[] = []
  const pattern = /\*\*(.+?)\*\*|\[([^\]]+)\]\(([^)]+)\)/g
  let last = 0
  for (const match of text.matchAll(pattern)) {
    withEmails(text.slice(last, match.index), out)
    if (match[1] !== undefined) {
      out.push({ kind: 'bold', text: match[1] })
    } else {
      const target = match[3] ?? ''
      const href = LOCAL_LINKS[target] ?? (/^https:\/\//.test(target) ? target : null)
      if (!href) throw new Error(`Unknown link target in the legal text: ${target}`)
      out.push({ kind: 'link', text: match[2] ?? '', href })
    }
    last = match.index + match[0].length
  }
  withEmails(text.slice(last), out)
  if (out.some((part) => part.kind === 'text' && /\*\*|\]\(/.test(part.text))) {
    throw new Error(`Unclosed bold or link in the legal text: ${text}`)
  }
  return out
}

function tableRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\||\|$/g, '')
    .split('|')
    .map((cell) => cell.trim())
}

// One run of lines between blank lines
function parseBlock(lines: string[]): Block {
  const first = lines[0] ?? ''
  if (first.startsWith('|')) {
    if (!/^\|[\s|:-]+\|$/.test(lines[1] ?? '')) throw new Error(`A table without its header line: ${first}`)
    const head = tableRow(first)
    const rows = lines.slice(2).map(tableRow)
    if (rows.some((row) => row.length !== head.length)) throw new Error(`A table row with the wrong number of cells`)
    return { kind: 'table', head, rows: rows.map((row) => row.map(parseInline)) }
  }
  if (first.startsWith('- ')) {
    const items: string[] = []
    for (const line of lines) {
      if (line.startsWith('- ')) items.push(line.slice(2))
      else if (line.startsWith('  ') && items.length) items[items.length - 1] += ' ' + line.trim()
      else throw new Error(`A line inside a list that is not part of it: ${line}`)
    }
    return { kind: 'list', items: items.map(parseInline) }
  }
  if (/^(#|>|```|\d+\.\s|\* )/.test(first) || lines.some((line) => /^(- |\|)/.test(line))) {
    throw new Error(`A kind of line the Legal page can't show yet: ${first}`)
  }
  return { kind: 'paragraph', inlines: parseInline(lines.join(' ')) }
}

function parseBlocks(lines: string[]): Block[] {
  const blocks: Block[] = []
  let run: string[] = []
  for (const line of [...lines, '']) {
    if (line.trim()) {
      run.push(line.trimEnd())
    } else if (run.length) {
      blocks.push(parseBlock(run))
      run = []
    }
  }
  return blocks
}

// `prefix` names the sections' addresses: "privacy" gives privacy-1, privacy-2...
export function parseLegal(markdown: string, prefix: string): LegalDoc {
  const lines = markdown.replace(/\r\n/g, '\n').split('\n')
  const title = lines[0]?.match(/^# (.+)$/)?.[1]
  if (!title) throw new Error('The legal text must start with a "# " title')

  // Split into the part before the first "## " heading and one part per heading
  const parts: { heading: string | null; lines: string[] }[] = [{ heading: null, lines: [] }]
  for (const line of lines.slice(1)) {
    const heading = line.match(/^## (.+)$/)?.[1]
    if (heading) parts.push({ heading, lines: [] })
    else parts[parts.length - 1]?.lines.push(line)
  }

  // The top: "Effective date: ..." and "Contact: ..." lines, then the introduction
  let effectiveDate = ''
  let contact = ''
  const introLines = (parts[0]?.lines ?? []).filter((line) => {
    const date = line.match(/^Effective date: (.+)$/)?.[1]
    const mail = line.match(/^Contact: (.+)$/)?.[1]
    if (date) effectiveDate = date.trim()
    if (mail) contact = mail.trim()
    return !date && !mail
  })
  if (!effectiveDate || !contact) throw new Error('The legal text needs "Effective date:" and "Contact:" lines')

  let contents: string[] = []
  const sections: Section[] = []
  for (const part of parts.slice(1)) {
    if (part.heading === 'Contents') {
      contents = part.lines.filter((line) => line.trim()).map((line) => line.replace(/^\d+\.\s+/, '').trim())
      continue
    }
    const number = part.heading?.match(/^(\d+)\.\s/)?.[1]
    if (!number || !part.heading) throw new Error(`Section headings must be numbered: ${part.heading}`)
    sections.push({ id: `${prefix}-${number}`, heading: part.heading, blocks: parseBlocks(part.lines) })
  }
  return { title, effectiveDate, contact, intro: parseBlocks(introLines), contents, sections }
}

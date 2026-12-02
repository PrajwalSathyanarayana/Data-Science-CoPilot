import { Link } from 'react-router'

import type { Block, Inline } from './legalText'

// Draws the legal text's blocks: paragraphs, bullet lists (a bold start stands out, as in "Account details:"),
// and tables that scroll sideways on a phone instead of squeezing.

const BODY = 'm-0 text-base leading-[1.7] text-text-2'

export function Inlines({ parts }: { parts: Inline[] }) {
  return parts.map((part, n) => {
    if (part.kind === 'bold') {
      return (
        <strong key={n} className="font-semibold text-text">
          {part.text}
        </strong>
      )
    }
    if (part.kind === 'email') {
      return (
        <a key={n} href={`mailto:${part.text}`}>
          {part.text}
        </a>
      )
    }
    if (part.kind === 'link') {
      return part.href.startsWith('/') ? (
        <Link key={n} to={part.href}>
          {part.text}
        </Link>
      ) : (
        <a key={n} href={part.href}>
          {part.text}
        </a>
      )
    }
    return part.text
  })
}

export function LegalBlock({ block }: { block: Block }) {
  if (block.kind === 'paragraph') {
    return (
      <p className={BODY}>
        <Inlines parts={block.inlines} />
      </p>
    )
  }
  if (block.kind === 'list') {
    return (
      <ul className="m-0 flex list-disc flex-col gap-2 pl-[22px]">
        {block.items.map((item, n) => (
          <li key={n} className="text-base leading-[1.65] text-text-2">
            <Inlines parts={item} />
          </li>
        ))}
      </ul>
    )
  }
  return (
    <div className="overflow-x-auto rounded-xl border border-line">
      <table className="w-full border-collapse text-[15px] leading-normal">
        <thead>
          <tr>
            {block.head.map((cell) => (
              <th
                key={cell}
                scope="col"
                className="border-b border-line bg-surface px-3.5 py-2.5 text-left font-semibold text-text"
              >
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {block.rows.map((row, r) => (
            <tr key={r} className="border-b border-line last:border-b-0">
              {row.map((cell, c) => (
                <td key={c} className="px-3.5 py-2.5 align-top text-text-2">
                  <Inlines parts={cell} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

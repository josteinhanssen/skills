// What /jot makes of the user's words: the kind from a prefix or a lone URL, a one-line title, and the rest as text.

import type { Kind } from '../types'
import type { AgendaArgs } from './agenda'

export type Jot = {
  kind: Kind
  title: string
  url?: string
  text?: string
}

const PREFIXES: [RegExp, Kind][] = [
  [/^(note|idea)\s*:\s*/i, 'note'],
  [/^link\s*:\s*/i, 'link'],
  [/^waiting( on)?\s*:\s*/i, 'waiting'],
  [/^heads[- ]?up\s*:\s*/i, 'heads-up'],
  [/^to-?do\s*:\s*/i, 'todo'],
]
const URL = /https?:\/\/\S+/
const TITLE_CHARS = 120

/** The item a jot makes, or null for words that make none. */
export function readJot(typed: string): Jot | null {
  const words = typed.trim().replace(/\s+/g, ' ')
  let rest = words
  let kind: Kind = 'todo'
  for (const [prefix, named] of PREFIXES) {
    if (prefix.test(rest)) {
      kind = named
      rest = rest.replace(prefix, '')
      break
    }
  }
  const url = rest.match(URL)?.[0]
  if (url && (kind === 'link' || rest === url)) {
    const title = rest.replace(url, '').replace(/^[\s:–-]+|[\s:–-]+$/g, '') || url.replace(/^https?:\/\//, '')
    return { kind: 'link', title: oneLine(title), url }
  }
  if (!rest || kind === 'link') return null
  const title = oneLine(rest)
  return { kind, title, ...(title !== rest ? { text: rest } : {}) }
}

/** Whether the assistant reads a jot of this kind for a due time or a reminder. */
export function mayHoldTime(kind: Kind): boolean {
  return kind === 'todo' || kind === 'waiting'
}

/** agenda.py's arguments for a jot. A to-do or waiting-on is marked jotted, for the assistant's next beat. */
export function jotArgs(jot: Jot): AgendaArgs {
  return [
    'add', jot.kind, jot.title,
    ...(jot.url ? ['--url', jot.url] : []),
    ...(jot.text ? ['--text', jot.text] : []),
    ...(mayHoldTime(jot.kind) ? ['--jotted'] : []),
  ]
}

function oneLine(words: string): string {
  if (words.length <= TITLE_CHARS) return words
  const cut = words.slice(0, TITLE_CHARS - 1)
  const space = cut.lastIndexOf(' ')
  return `${space > TITLE_CHARS / 2 ? cut.slice(0, space) : cut}…`
}

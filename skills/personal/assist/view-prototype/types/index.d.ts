// PROTOTYPE: the shape of `agenda.py view`, as far as the pane reads it.
export type SourceRef = { source: string; ref: string; link?: string }

export type Item = {
  id: string
  kind: 'todo' | 'event' | 'waiting' | 'heads-up' | 'note' | 'link'
  title: string
  origin: string
  status: string
  createdAt: string
  updatedAt: string
  sources: SourceRef[]
  due?: string
  remind?: string
  start?: string
  end?: string
  url?: string
  text?: string
  snoozedUntil?: string
}

export type Section = { name: string; items: Item[] }

export type LogEntry = { at: string; id: string; title: string; what: string }

export type View = {
  now: string
  assistant: { session: string | null; up: boolean; seenAt: string | null }
  next: Item | null
  sections: Section[]
  counts: Record<string, number>
  snoozed: Item[]
  notes: Item[]
  links: Item[]
  watch: string[]
  sources: Record<string, { ok: boolean; checkedAt: string; readUpTo?: string; error?: string; failures?: number }>
  failing: string[]
  log: LogEntry[]
}

export type Variant = 'A' | 'B' | 'C'

declare module 'claude-code' {
  interface PluginState {
    'assist-pane-prototype': {
      variant: Variant
      view: Shaped<View>
      lastPress: string | null
      focus: number
      tab: string
      source: string
      opened: Shaped<string[]>
    }
  }
}

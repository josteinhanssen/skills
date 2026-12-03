// What `agenda.py view` prints, and the values the assist view keeps in `$.state`.

export type Kind = 'todo' | 'event' | 'waiting' | 'heads-up' | 'note' | 'link'

/** Where an item was seen: a source, the source's own id for it, and a link to it there. */
export type SourceRef = { source: string; ref: string; link?: string }

/** An open item. Times are ISO 8601 in the user's timezone: a date, or a date and time with its offset. */
export type Item = {
  id: string
  kind: Kind
  title: string
  /** `user`, or the source the item first came from. */
  origin: string
  status: string
  createdAt: string
  updatedAt: string
  sources: SourceRef[]
  due?: string
  remind?: string
  /** When the reminder went out; absent while it is still to give. */
  remindedAt?: string
  start?: string
  end?: string
  url?: string
  text?: string
  snoozedUntil?: string
}

export type SectionName = 'overdue' | 'today' | 'sessions' | 'asks' | 'waiting' | 'headsUps' | 'upcoming'

export type LogEntry = { at: string; id: string; title: string; what: string }

export type SourceState = { ok: boolean; checkedAt: string; readUpTo?: string; error?: string; failures?: number }

export type View = {
  now: string
  /** The session that claimed the agenda, whether its process runs, and its last heartbeat. */
  assistant: { session: string | null; up: boolean; seenAt: string | null }
  /** The timed event in progress, or else the next one. */
  next: Item | null
  sections: { name: SectionName; items: Item[] }[]
  counts: Record<SectionName | 'snoozed', number>
  snoozed: Item[]
  notes: Item[]
  links: Item[]
  watch: string[]
  sources: Record<string, SourceState>
  failing: string[]
  /** Newest first. */
  log: LogEntry[]
}

/** The source of the item the card shows, read live when the user asks: being read, read as markdown, or why not. */
export type ItemContext =
  | { id: string; state: 'reading'; source: string }
  | { id: string; state: 'read'; source: string; markdown: string; at: string }
  | { id: string; state: 'failed'; source: string; reason: string }

/** What the last press did, for the line under the header. `undo` is the agenda.py arguments that undo it. */
export type Outcome = { text: string; isRefusal: boolean; undo: readonly string[] | null }


// --- PROTOTYPE only: what the redesigned pane needs that `agenda.py view` doesn't print yet -------------------------

/** One event of the merged calendars, for the month grid and a day's timeline. */
export type CalEvent = {
  id: string
  title: string
  /** A date for an all-day event, else a date and time with its offset. */
  start: string
  end?: string
  /** The labels of every calendar it is in. */
  calendars: string[]
  isRoutine?: boolean
  /** The open item or current work it relates to, as the judge found. */
  related?: string
}

export type Extra = {
  /** Each calendar's label and the colour its events are drawn in. */
  calendars: { label: string; color: string }[]
  events: CalEvent[]
  /** Public holidays by date, with their names. */
  holidays: Record<string, string>
  /** The user's days off, from their marks and the work calendar. */
  daysOff: string[]
  goals: { slug: string; statement: string; state: 'running' | 'waits' | 'blocked' }[]
  issues: { id: string; title: string; url: string }[]
  sessions: { name: string; repository: string; isWorking: boolean }[]
  /** Today's spend as a share of the weekly limit, and the daily cap; null where it isn't read. */
  spend: { used: number; cap: number } | null
  /** Whether goals, sessions and issues were read; `agenda.py view` doesn't give them yet. */
  hasCurrentWork: boolean
  /** Whether it is the assistant's working hours, quiet hours or a day off. */
  hours: 'working' | 'quiet' | 'day off'
}

export type DataSource = 'test' | 'yours'

/** Where a row's actions sit: on a line of their own under it, or at the end of its line. */
export type RowActions = 'under' | 'inline'

/** Where a session or goal item lives: its session's name as the sidebar shows it, and its claude.ai page if any. */
export type Homes = Record<string, { name: string; link: string | null }>

declare module 'claude-code' {
  interface PluginState {
    'assist-prototype': {
      /** Which data the pane draws: the fixture moved to today, or `agenda.py view` now. */
      source: DataSource
      /** The last `agenda.py view`, read when the source is yours. */
      yours: Shaped<View | null>
      yoursError: string | null
      /** The wall clock, written each half minute, so the clock and the now line move. */
      tick: string
      /** The day the timeline shows; null for today. */
      day: string | null
      /** Months from the current one that the grid shows. */
      month: number
      /** The item the card shows. */
      shown: string | null
      /** What the last press would have done. */
      said: Shaped<{ text: string; undo: boolean } | null>
      openedFor: string | null
      rowActions: RowActions
      /** The sessions' names and pages, read with your agenda. */
      names: Shaped<Homes>
    }
  }
}

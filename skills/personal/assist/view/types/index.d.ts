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
  /** A session's or goal's to-do: the session it is in, and the words of its title that name it. */
  home?: Home & { lead?: string }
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
  /** What the pane draws beside the agenda. */
  span: Span
  work: Work
  spend: Spend
}

/** An event in the span. `calendars` names the calendars it is in; one the user entered is in none. The sweep's
 *  judge marks a routine event, and one that relates to an open item names it (`related`), or to the current work, the
 *  part it relates to (`work`). */
export type CalendarEvent = {
  id: string
  title: string
  start: string
  end?: string
  calendars: string[]
  routine?: boolean
  related?: string
  work?: string
}

/** The span the pane's month grid can show, from the first of last month to the end of next month. */
export type Span = {
  from: string
  to: string
  /** Public holidays by date, with their names. */
  holidays: Record<string, string>
  daysOff: string[]
  hours: 'working' | 'quiet' | 'dayOff'
  events: CalendarEvent[]
}

/** A session as the sidebar names it, and its page on claude.ai while Remote Control is on. */
export type Home = { name: string; link: string | null }

/** The current work: goals that aren't done, the sessions that are busy or waiting, how many sit idle, and what
 *  couldn't be read. */
export type Work = {
  goals: { slug: string; statement: string; state: 'waits' | 'running'; session: Home | null }[]
  sessions: { name: string; repository: string; status: string; link: string | null }[]
  idle: number
  unread: ('sessions' | 'goals')[]
}

/** What the last beat found the assistant spent today, as a percent of the weekly limit, beside the daily cap. */
export type Spend = { percent: number | null; cap: number; at: string | null }

/** The Linear issues assigned to the user and in progress, read live through the connector, or why they couldn't be. */
export type Issues =
  | { at: number; issues: { id: string; title: string; url: string }[]; hasMore: boolean }
  | { at: number; error: string }

/** The source of the item the card shows, read live when the user asks: being read, read as markdown, or why not. */
export type ItemContext =
  | { id: string; state: 'reading'; source: string }
  | { id: string; state: 'read'; source: string; markdown: string; at: string }
  | { id: string; state: 'failed'; source: string; reason: string }

/** What the last press did, for the line under the header. `undo` is the agenda.py arguments that undo it. */
export type Outcome = { text: string; isRefusal: boolean; undo: readonly string[] | null }

declare module 'claude-code' {
  interface PluginState {
    'assist-view': {
      /** The last `agenda.py view`; null before the first read that worked. */
      view: Shaped<View | null>
      /** Why the last read failed, or null. */
      error: string | null
      /** The item the Now card shows, by id; the first that needs the user when absent or closed. */
      shown: string | null
      /** The last press's outcome, until the next press. */
      outcome: Shaped<Outcome | null>
      /** The session that opened the pane by itself, so it opens once, not on every read. */
      openedFor: string | null
      /** The context the card shows; drawn only while the card shows its item. */
      context: Shaped<ItemContext | null>
      /** The day the calendar shows below the month; null for today. */
      day: string | null
      /** How many months from now's the month grid shows. */
      month: number
      /** The Linear issues in progress, read while the pane is drawn. */
      issues: Shaped<Issues | null>
    }
  }
}

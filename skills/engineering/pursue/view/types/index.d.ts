// What `goal.py view` prints (VIEW_VERSION 1), and the values the goal view keeps in `$.state`.

export type ViewOption = { label: string; text: string; recommended: boolean }

export type ViewQuestion = {
  id: string
  title: string
  kind: 'decision' | 'action'
  blocks: string[]
  weight: number
  askedAt: string | null
  asked: string
  context: string
  options: ViewOption[]
  recommendation: string
  applying: string
}

export type ViewBatch = {
  slug: string
  lane: 'deliver' | 'quick' | null
  phase: string
  tickets: string[]
  prs: string | number | null
  parkedOn: string | null
  stackedOn: string | null
  readyAt: string | null
  mergedAt: string | null
  reverted: string | null
  isOpen: boolean
}

export type ViewEvent = { at: string; text: string; ago: string; time: string }

export type ViewGoal = {
  slug: string
  statement: string
  environment: string | null
  goalIssue: string | null
  phase: 'active' | 'paused' | 'blocked' | 'done'
  day: number
  updatedAt: string | null
  tickets: {
    total: number
    deliver: number
    quick: number
    delivered: number
    promoted: number
    inBatches: number
    queued: number
    dropped: number
    parked: number
  }
  checks: { text: string; status: 'open' | 'passed' | 'failed' }[]
  batches: ViewBatch[]
  inFlight: string[]
  round: { due: boolean; text: string; last: string | null }
  usage: { reading: number; cap: number; read: string } | null
  wait: { until: string; untilText: string; reason: string; cap: boolean } | null
  authority: { on: boolean; words: string | null }
  heartbeat: { kind: string; lastBeat: string }
  hook: { lastSeen: string; seen: boolean }
  questions: ViewQuestion[]
  answered: number
  events: ViewEvent[]
}

export type ViewDoc = {
  version: number
  now: string
  workspace: string
  session: string | null
  goal: ViewGoal | null
  others: { slug: string; phase: string; statement: string; updatedAt: string | null }[]
}

declare module 'claude-code' {
  interface PluginState {
    'pursue-view': {
      /** The last `goal.py view` document; null before the first read or outside a workspace with goals. */
      doc: Shaped<ViewDoc | null>
      /** Why the last read failed, or null. */
      error: string | null
      /** The open question the pane shows, by id; the first one when absent or answered. */
      shown: string | null
      /** Whether the shown question's whole context is open. */
      isExpanded: boolean
      /** Answers sent from the pane, question id to the option's label, until the question closes. */
      sent: Shaped<Record<string, string>>
      /** Question ids this session has already announced. */
      seen: Shaped<string[]>
      /** The goal whose pane this session opened by itself, so it opens once per goal, not on every read. */
      openedFor: string | null
    }
  }
}

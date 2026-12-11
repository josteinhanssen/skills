// What the card's Context shows: the item's source, read live through this session's MCP servers when the user asks.
// It is drawn in the pane only. It never goes into the agenda, and never to the model.

import type { Item } from '../types'
import { atOffset, momentWords } from './agenda'

/** The devbox's own Slack and Linear servers, by the names /mcp lists them under. Never the connectors the desktop
 * app passes in: those answer only while the user's Mac does (ADR 0010). */
export const SERVERS = { linear: 'plugin:linear:linear', slack: 'plugin:slack:slack' } as const
export type Readable = keyof typeof SERVERS

export type Call = { server: string; tool: string; args: Record<string, unknown> }
export type Reading = { source: Readable; calls: Call[] }

const DESCRIPTION_CHARS = 1_200
const COMMENT_CHARS = 400
const COMMENTS = 3
const THREAD_CHARS = 2_000
const THREAD_MESSAGES = 20

const ISSUE = /^[A-Z][A-Z0-9]*-\d+$/
const THREAD = /^([A-Z0-9]+)\/(\d+\.\d+)$/

/** Where the card can read an item's context, and the calls that read it; null when it has no such source. */
export function readingOf(item: Item): Reading | null {
  for (const { source, ref } of item.sources) {
    if (source === 'linear' && ISSUE.test(ref)) {
      return {
        source: 'linear',
        calls: [
          { server: SERVERS.linear, tool: 'get_issue', args: { id: ref, fields: ['description', 'status', 'assignee'] } },
          { server: SERVERS.linear, tool: 'list_comments', args: { issueId: ref, limit: COMMENTS, orderBy: 'createdAt' } },
        ],
      }
    }
    const thread = source === 'slack' ? THREAD.exec(ref) : null
    if (thread) {
      const args = { channel_id: thread[1], message_ts: thread[2], limit: THREAD_MESSAGES, response_format: 'concise' }
      return { source: 'slack', calls: [{ server: SERVERS.slack, tool: 'slack_read_thread', args }] }
    }
  }
  return null
}

/** The markdown the card draws from what the calls answered, in their order. `now` places the times. */
export function contextText(source: Readable, answers: readonly string[], now: string): string {
  return source === 'linear' ? linearText(answers[0] ?? '', answers[1], now) : slackText(answers[0] ?? '')
}

type Issue = { description?: string | null; status?: string | null; assignee?: string | null }
type Comment = { body?: string; createdAt?: string; author?: { name?: string } | null }

function linearText(issueAnswer: string, commentsAnswer: string | undefined, now: string): string {
  const issue = parsed<Issue>(issueAnswer)
  if (!issue) {
    return cut(issueAnswer, DESCRIPTION_CHARS)
  }
  const head = [issue.status && `**${issue.status}**`, issue.assignee ? `assigned to ${issue.assignee}` : 'unassigned']
  const description = cut(linearTags(issue.description ?? '').trim(), DESCRIPTION_CHARS) || '_No description._'
  const comments = (parsed<{ comments?: Comment[] }>(commentsAnswer ?? '')?.comments ?? []).slice(0, COMMENTS).reverse()
  const today = now.slice(0, 10)
  const said = comments.map(comment => {
    const when = comment.createdAt && now ? `, ${momentWords(atOffset(comment.createdAt, now), today)}` : ''
    const body = cut(linearTags(comment.body ?? '').trim(), COMMENT_CHARS)
    return quoted(`**${comment.author?.name ?? 'Someone'}**${when}: ${body}`)
  })
  return [head.filter(Boolean).join(' · '), description, ...(said.length ? ['**Latest comments**', ...said] : [])]
    .join('\n\n')
}

/** Linear writes a mention of an issue or a person as a tag: `<issue label="OPS-7" href="…" />`. */
function linearTags(markdown: string): string {
  return markdown
    .replace(/<\w+\b[^>]*\blabel="([^"]*)"[^>]*\bhref="([^"]*)"[^>]*\/>/g, '[$1]($2)')
    .replace(/<\w+\b[^>]*\blabel="([^"]*)"[^>]*\/>/g, '$1')
}

function slackText(answer: string): string {
  const messages = parsed<{ messages?: string }>(answer)?.messages ?? answer
  const text = messages
    .replace(/^THREAD:\s*/, '')
    .replace(/^No thread messs?ages\s*$/gm, '')
    .replace(/\[([^\]<]+?)\s*<[^>]*@[^>]*>\]/g, '**$1**')
    .replace(/<@\w+\|([^>]+)>/g, '@$1')
    .replace(/<@\w+>/g, '@someone')
    .replace(/<(https?:[^|>]+)\|([^>]+)>/g, '[$2]($1)')
    .replace(/<(https?:[^>]+)>/g, '$1')
    .trim()
  return cut(text, THREAD_CHARS) || '_The thread is empty._'
}

function parsed<T>(answer: string): T | null {
  try {
    const value: unknown = JSON.parse(answer)
    return value && typeof value === 'object' ? (value as T) : null
  } catch {
    return null
  }
}

function quoted(text: string): string {
  return text.split('\n').map(line => `> ${line}`).join('\n')
}

function cut(text: string, chars: number): string {
  return text.length <= chars ? text : `${text.slice(0, chars - 1).trimEnd()}…`
}

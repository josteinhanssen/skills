import { expect, test } from 'claude-code/testing'

import type { Item } from '../types'
import { atOffset, capped, countdown, itemWhen, leadOf, momentsInWords, nextWords, snoozes } from './agenda'
import { contextText, readingOf } from './context'
import { readJot } from './jot'
import { VIEW } from './view.fixture'

function untils(now: string): Record<string, string> {
  return Object.fromEntries(snoozes(now).map(choice => [choice.key, choice.until]))
}

function event(start: string, end: string): Item {
  return { ...VIEW.sections[1]!.items[1]!, start, end }
}

test('a snooze offers 13:00 only in the morning, and Monday only when it isn\'t tomorrow', async () => {
  // Wednesday morning.
  expect(untils('2026-12-02T10:40:00+01:00')).toEqual({
    hour: '2026-12-02T11:40',
    afternoon: '2026-12-02T13:00',
    tomorrow: '2026-12-03T08:00',
    monday: '2026-12-07T08:00',
  })
  // Friday afternoon.
  expect(untils('2026-12-04T15:00:00+01:00')).toEqual({
    hour: '2026-12-04T16:00',
    tomorrow: '2026-12-05T08:00',
    monday: '2026-12-07T08:00',
  })
  // Sunday, when Monday is tomorrow.
  expect(untils('2026-12-06T10:00:00+01:00')).toEqual({
    hour: '2026-12-06T11:00',
    afternoon: '2026-12-06T13:00',
    tomorrow: '2026-12-07T08:00',
  })
})

test('an hour on from late evening is past midnight, and from New Year\'s Eve in the new year', async () => {
  expect(untils('2026-12-02T23:30:00+01:00').hour).toBe('2026-12-03T00:30')
  expect(untils('2026-12-31T23:45:00+01:00').hour).toBe('2027-01-01T00:45')
})

test('the next event counts down only when it is later today', async () => {
  const now = '2026-12-04T17:00:00+01:00'
  const monday = { ...VIEW, now, next: event('2026-12-07T09:00:00+01:00', '2026-12-07T10:00:00+01:00') }
  expect(nextWords(monday)).toBe('Design review: report builder Mon 09:00')
  const soon = { ...VIEW, now, next: event('2026-12-04T18:05:00+01:00', '2026-12-04T19:00:00+01:00') }
  expect(nextWords(soon)).toBe('Design review: report builder 18:05, in 1 h 5 min')
  const running = { ...VIEW, now, next: event('2026-12-04T16:30:00+01:00', '2026-12-04T17:30:00+01:00') }
  expect(nextWords(running)).toBe('Design review: report builder until 17:30')
  expect(countdown(180)).toBe('in 3 h')
})

test('an item\'s time reads from today', async () => {
  const today = '2026-12-02'
  expect(itemWhen(event('2026-12-03T10:00:00+01:00', '2026-12-03T10:30:00+01:00'), today)).toBe('tomorrow 10:00–10:30')
  expect(itemWhen({ ...VIEW.sections[0]!.items[0]!, due: '2026-12-21' }, today)).toBe('due 21 Dec')
})

test('a jot\'s kind comes from its prefix or a lone URL', async () => {
  expect(readJot('Heads up: the freeze moved')).toMatchObject({ kind: 'heads-up', title: 'the freeze moved' })
  expect(readJot('idea: count down to meetings')).toMatchObject({ kind: 'note', title: 'count down to meetings' })
  expect(readJot('todo: review https://example.com/pr/7')).toMatchObject({
    kind: 'todo',
    title: 'review https://example.com/pr/7',
  })
  expect(readJot('link: https://example.com/docs – the docs')).toMatchObject({
    kind: 'link',
    title: 'the docs',
    url: 'https://example.com/docs',
  })
  expect(readJot('')).toBeNull()
})

test('a moment in UTC reads at the agenda\'s offset', async () => {
  expect(atOffset('2026-12-03T07:27:38.562Z', '2026-12-03T10:40:00+01:00')).toBe('2026-12-03T08:27:38+01:00')
  expect(atOffset('2026-12-31T23:30:00Z', '2027-01-01T00:10:00+01:00')).toBe('2027-01-01T00:30:00+01:00')
})

test('Context reads only an issue identifier or a Slack message, and keeps what it can\'t parse', async () => {
  const item = VIEW.sections[0]!.items[0]!
  expect(readingOf({ ...item, sources: [{ source: 'linear', ref: 'not an issue' }] })).toBeNull()
  expect(readingOf({ ...item, sources: [{ source: 'slack', ref: 'C01' }] })).toBeNull()
  expect(readingOf({ ...item, sources: [{ source: 'goal', ref: 'orion-ready/Q2' }] })).toBeNull()
  expect(contextText('linear', ['Issue OPS-1 not found'], '2026-12-02T10:40:00+01:00')).toBe('Issue OPS-1 not found')
  expect(contextText('linear', [JSON.stringify({ status: 'Todo', assignee: null })], '')).toBe('**Todo** · unassigned\n\n_No description._')
  expect(contextText('slack', ['THREAD: [Ola <o@example.com>]\n> <https://example.com/doc|the doc>'], '')).toBe('**Ola**\n> [the doc](https://example.com/doc)')
})

test('a log line says its times in words, and a long label is cut to fit', async () => {
  const today = '2026-12-02'
  expect(momentsInWords('snoozed until 2026-12-03T08:00:00+01:00', today)).toBe('snoozed until tomorrow 08:00')
  expect(momentsInWords('due moved to 2026-12-02T15:00', today)).toBe('due moved to 15:00')
  expect(capped('Polaris readiness', 24)).toBe('Polaris readiness')
  expect(capped('A session with a very long name indeed', 12)).toBe('A session w…')
})

test('a session\'s to-do names its session by the words it starts with', async () => {
  const item = VIEW.sections[0]!.items[0]!
  const home = { name: 'Orion readiness', link: null }
  const titled = (title: string, source: string) => ({ ...item, title, sources: [{ source, ref: 'x' }] })
  expect(leadOf(titled('Goal orion-ready: PDF or JSON?', 'goal'), home)).toBe('Goal orion-ready')
  expect(leadOf(titled('Orion readiness waits for you (input needed)', 'session'), home)).toBe('Orion readiness')
  expect(leadOf(titled('unnamed waits for you (input needed)', 'session'), home)).toBe('unnamed')
})

// PROTOTYPE smoke check: the pane draws at three widths on desktop and in the terminal, and presses reach it.
import { expect, test } from 'claude-code/testing'

const pane = (bodyColumns: number) => ({
  plugin: 'assist-prototype',
  component: 'Pane',
  requestId: 'assist-prototype',
  props: {
    title: 'Assist (prototype)',
    isFocused: false,
    bodyColumns,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 60 },
    view: {},
  },
} as const)

test('the pane draws wide, medium and narrow, and takes presses', async $ => {
  for (const surface of ['desktop', 'terminal'] as const) {
    for (const columns of [190, 120, 60]) {
      const ui = await $.ui.mount({ ...pane(columns), surface })
      await ui.drawn()
      expect(await ui.find({ type: 'Text', text: /PROTOTYPE/ })).toBeDefined()
      expect(await ui.find({ type: 'Text', text: /NEEDS YOU/ })).toBeDefined()
      expect(await ui.find({ type: 'Text', text: /CURRENT WORK/ })).toBeDefined()
      expect(await ui.find({ type: 'Text', text: /Staging database restarts/ })).toBeDefined()
      await ui.press({ key: 'row-close-906' })
      expect(await ui.find({ type: 'Text', text: /Dismissed: Erik: can you look/ })).toBeDefined()
      await ui.press({ key: 'card-close' })
      expect(await ui.find({ type: 'Text', text: /Dismissed|Seen|Deleted/ })).toBeDefined()
      if (columns === 190) {
        expect(await ui.find({ type: 'Text', text: /December|January/ })).toBeDefined()
        await ui.press({ key: 'month-next' })
        await ui.press({ key: 'month-now' })
      }
      await ui.unmount()
    }
  }
})

test('a goal to-do links the words that name it to its session', async $ => {
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ ...pane(190), surface })
    await ui.drawn()
    await ui.press({ key: 'card-close' })
    expect(await ui.find({ type: 'Link', text: 'Goal orion-ready' })).toBeDefined()
    await ui.unmount()
  }
})

test('a day with a to-do due and no time lists it', async $ => {
  // The test data's quarterly access review is due six days from today, with no time.
  const today = new Date(Date.now() + 3_600_000).toISOString().slice(0, 10)
  const due = new Date(Date.parse(today) + 6 * 86_400_000).toISOString().slice(0, 10)
  const ui = await $.ui.mount({ ...pane(190), surface: 'desktop' })
  await ui.drawn()
  expect(await ui.find({ type: 'Text', text: /○ Quarterly access review/ })).toBeUndefined()
  if (due.slice(0, 7) !== today.slice(0, 7)) await ui.press({ key: 'month-next' })
  await ui.press({ key: `day-${due}` })
  expect(await ui.find({ type: 'Text', text: /○ Quarterly access review/ })).toBeDefined()
  await ui.unmount()
})

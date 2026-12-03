// PROTOTYPE smoke check: each variant draws, and a press reaches the bar.
import { expect, test } from 'claude-code/testing'

const PANE = {
  plugin: 'assist-pane-prototype',
  component: 'Pane',
  requestId: 'assist-pane-prototype',
  props: {
    title: 'Assist (prototype)',
    isFocused: false,
    bodyColumns: 60,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 40 },
    view: {},
  },
} as const

test('the three variants draw and take presses', async $ => {
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    await ui.press({ key: 'reset' })
    await ui.press({ key: 'variant-A' })

    await ui.drawn()
    expect((await ui.find({ type: 'Text', text: /PROTOTYPE/ }))?.text).toContain('fixture')
    expect(await ui.find({ type: 'Text', text: /Renew the TLS certificate/ })).toBeDefined()
    await ui.press({ key: 'a-done-1' })
    expect(await ui.find({ type: 'Text', text: 'would run agenda.py done 1' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /^Renew the TLS certificate/ })).toBeUndefined()

    await ui.press({ key: 'variant-B' })
    await ui.drawn()
    expect(await ui.find({ type: 'Text', text: /1 of 5/ })).toBeDefined()
    await ui.press({ key: 'b-next' })
    expect(await ui.find({ type: 'Text', text: /2 of 5/ })).toBeDefined()
    await ui.press({ key: 'b-group-waiting' })
    expect(await ui.find({ type: 'Text', text: /Ola: review of the allowlist PR/ })).toBeDefined()

    await ui.press({ key: 'variant-C' })
    await ui.drawn()
    await ui.press({ key: 'c-tab-today' })
    await ui.select({ key: 'c-source-today', value: 'slack' })
    expect(await ui.findAll({ type: 'Text', text: /Reply to Kari/ })).toHaveLength(1)
    expect(await ui.find({ type: 'Text', text: /OPS-142/ })).toBeUndefined()
    await ui.select({ key: 'c-snooze-12', value: '2026-12-03T08:00' })
    expect(await ui.find({ type: 'Text', text: 'would run agenda.py snooze 12 2026-12-03T08:00' })).toBeDefined()

    await ui.unmount()
  }
})

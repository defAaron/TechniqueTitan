import { afterEach, expect, it, vi } from 'vitest'
import type { WorkerResponse } from './coachModelProtocol'

const plan = { hand: 'right', criterion: 'thumb_position', severity: 'warning', direction: 'too_high',
  score: 65, tip_kind: 'live' }
const template = { problem: 'Your thumb reaches wide.', fix: 'Bring your thumb closer.' }

class TestWorker {
  onmessage: ((event: { data: WorkerResponse }) => void) | null = null
  terminate = vi.fn()
  postMessage = vi.fn()

  reply(data: WorkerResponse) { this.onmessage?.({ data }) }
}
let instance: TestWorker | undefined

async function setup(webgpu: boolean) {
  vi.resetModules()
  vi.stubEnv('VITE_COACH_MODEL_REPO', 'fixture')
  vi.stubEnv('VITE_COACH_MODEL_REVISION', 'fixture-revision')
  vi.stubGlobal('navigator', webgpu ? { gpu: {} } : {})
  vi.stubGlobal('Worker', vi.fn(function () {
    instance = new TestWorker()
    return instance
  }))
  instance = undefined
  return import('./coachModel')
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

it('shows templates for an unsupported device without starting a download', async () => {
  const coach = await setup(false)
  coach.setCoachModelEnabled(true)
  expect(instance).toBeUndefined()
  expect((await coach.rewordTip(plan, template)).renderer).toBe('template')
})

it('retains templates after the model fetch fails', async () => {
  const coach = await setup(true)
  coach.setCoachModelEnabled(true)
  instance!.reply({ type: 'load-failed' })
  expect(instance!.terminate).toHaveBeenCalledOnce()
  expect((await coach.rewordTip(plan, template)).renderer).toBe('template')
})

it('ignores replies after timeout or disabling the worker', async () => {
  const coach = await setup(true)
  vi.useFakeTimers()
  coach.setCoachModelEnabled(true)
  instance!.reply({ type: 'ready' })
  const pending = coach.rewordTip(plan, template, 20)
  const id = instance!.postMessage.mock.lastCall![0].id
  await vi.advanceTimersByTimeAsync(21)
  instance!.reply({ type: 'result', id, ok: true, ...template })
  expect((await pending).renderer).toBe('template')
  const second = coach.rewordTip(plan, template)
  coach.setCoachModelEnabled(false)
  expect((await second).renderer).toBe('template')
  expect(coach.coachModelDiagnostics()).toMatchObject({ generated: 0, fallbacks: 2 })
})

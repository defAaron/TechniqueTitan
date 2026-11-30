// @vitest-environment happy-dom
import { act, createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, expect, it, vi } from 'vitest'
import { LivePractice } from './LivePractice'
import { detectHandsVideo } from '../lib/mediapipe'
import { scoreLandmarks, type HandResult } from '../lib/api'
import { setCoachModelEnabled } from '../lib/coachModel'
import type { WorkerRequest, WorkerResponse } from '../lib/coachModelProtocol'

vi.hoisted(() => {
  vi.stubEnv('VITE_COACH_MODEL_REPO', 'test-model')
  vi.stubEnv('VITE_COACH_MODEL_REVISION', 'test-revision')
})

vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: null, isAdmin: false }) }))
vi.mock('../lib/mediapipe', () => ({ detectHandsVideo: vi.fn(), drawHandOverlays: vi.fn(), severityHex: vi.fn() }))
vi.mock('../lib/api', async original => ({
  ...await original<typeof import('../lib/api')>(), scoreLandmarks: vi.fn(), reduceProgressSession: vi.fn(),
}))

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

it.each(['wrong hand', 'unsupported trend', 'reversed action', 'tracking loss', 'stop and restart'])(
  'preserves the current approved action for %s', async scenario => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  let nextFrame: FrameRequestCallback
  let now = 1000
  vi.stubGlobal('requestAnimationFrame', (fn: FrameRequestCallback) => { nextFrame = fn; return 1 })
  vi.stubGlobal('cancelAnimationFrame', vi.fn())
  vi.spyOn(performance, 'now').mockImplementation(() => now)
  vi.spyOn(Date, 'now').mockImplementation(() => now)
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined)
  vi.stubGlobal('navigator', { gpu: {}, mediaDevices: { getUserMedia: async () => Object.assign(new MediaStream(), { getTracks: () => [] }) } })
  const tip = { criterion: 'thumb_position', direction: 'too_high', severity: 'warning', priority: 1,
    problem: 'Your thumb reaches wide.', fix: 'Bring your thumb closer.' }
  const height = { ...tip, criterion: 'wrist_height', priority: 0, fix: 'Raise the wrist.' }
  const hand = { label: 'Right', handedness: 'Right', confidence: 0.95,
    scores: { wrist_height: 65, thumb_position: 65 }, severities: { wrist_height: 'warning', thumb_position: 'warning' },
    criterion_metrics: { thumb_index_angle: 80, wrist_height_delta: 1.25, thumb_lateral_offset: 2 },
    composite_score: 65, composite_severity: 'warning', landmarks: [],
    coaching: { primary: height, tips: [height, tip], encouragement: null } } satisfies HandResult
  vi.mocked(detectHandsVideo).mockResolvedValue([{} as never])
  vi.mocked(scoreLandmarks).mockResolvedValue({ hands: [hand], message: null, overlay_png_base64: null })
  const plan = { ...tip, score: 65, tip_kind: 'live', hand: 'right',
    wording: { version: 2, hand: 'right', observation: tip.problem, observations: [tip.problem],
      action: tip.fix, action_id: 'thumb_position/too_high', history_status: 'insufficient', trend_delta: null } }
  vi.stubGlobal('fetch', vi.fn(async (_url, opts) => {
    const body = JSON.parse(opts.body)
    expect(body.metrics.thumb_lateral_offset).toBeUndefined()
    expect(body.scores.wrist_height).toBeNull()
    return new Response(JSON.stringify({ plan, problem: tip.problem, fix: tip.fix, plan_key: 'right-thumb' }))
  }))
  let reply!: (data: WorkerResponse) => void
  let request: Extract<WorkerRequest, { type: 'generate' }> | undefined
  class ReplayWorker {
    onmessage?: (event: { data: WorkerResponse }) => void
    constructor() { reply = data => this.onmessage?.({ data }) }
    postMessage(message: WorkerRequest) {
      if (message.type === 'load') reply({ type: 'ready' })
      if (message.type === 'generate') request = message
    }
    terminate() {}
  }
  vi.stubGlobal('Worker', ReplayWorker)
  setCoachModelEnabled(true)
  const host = document.createElement('div')
  document.body.append(host)
  const root = createRoot(host)
  async function frame(at: number) {
    now = at
    await act(async () => { nextFrame(at) })
  }
  try {
    await act(async () => root.render(createElement(LivePractice)))
    Object.defineProperty(host.querySelector('video'), 'readyState', { value: 4 })
    await act(async () => host.querySelector('button')!.click())
    expect(host.textContent).toContain('Loading hand tracking')
    await frame(1250)
    expect(host.textContent).not.toContain(tip.fix)
    await frame(2450)
    expect(host.textContent).toContain(tip.fix)
    expect(host.textContent).not.toContain(height.fix)
    expect(request?.plan.wording?.action).toBe(tip.fix)
    const pendingId = request!.id
    const candidate = { problem: tip.problem, fix: tip.fix }
    if (scenario === 'tracking loss') {
      vi.mocked(detectHandsVideo).mockResolvedValue([])
      await frame(2700)
    } else if (scenario === 'stop and restart') {
      await act(async () => host.querySelector('button')!.click())
      expect(host.querySelector('[role=status]')?.textContent).toBe('Camera idle')
      await act(async () => host.querySelector('button')!.click())
    } else if (scenario === 'wrong hand') {
      candidate.problem = 'Your left thumb reaches wide.'
    } else if (scenario === 'unsupported trend') {
      candidate.problem = 'Your thumb has improved since last time.'
    } else {
      candidate.fix = 'Stretch your thumb farther out.'
    }
    await act(async () => reply({ type: 'result', ok: true, id: pendingId, ...candidate }))
    if (scenario === 'tracking loss' || scenario === 'stop and restart') {
      expect(host.textContent).not.toContain(tip.fix)
    } else {
      expect(host.textContent).toContain(tip.fix)
      expect(host.textContent).toContain(tip.problem)
      expect(host.textContent).not.toContain(candidate.fix === tip.fix ? candidate.problem : candidate.fix)
    }
  } finally {
    await act(async () => root.unmount())
    setCoachModelEnabled(false)
    host.remove()
  }
})

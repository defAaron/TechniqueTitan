import { describe, expect, it } from 'vitest'
import type { CoachingTip, HandResult } from './api'
import {
  FIND_STABLE_MS,
  HOLD_MS,
  MAX_FRAME_GAP_MS,
  createDemoState,
  severityFromScore,
  stepDemo,
  summarizeDemo,
  type DemoState,
} from './demoExercise'

function tip(criterion: string, problem = 'p'): CoachingTip {
  return { criterion, severity: 'warning', direction: 'too_low', problem, fix: 'f', priority: 0 }
}

function hand(
  label: string,
  scores: Partial<Record<string, number>> = {},
  primary: CoachingTip | null = null,
): HandResult {
  const full = {
    wrist_height: 90,
    finger_curvature: 90,
    thumb_position: 90,
    wrist_lateral: 90,
    hand_arch: 90,
    ...scores,
  }
  const values = Object.values(full)
  return {
    label,
    handedness: label,
    confidence: 0.9,
    scores: full,
    severities: {},
    composite_score: values.reduce((a, b) => a + b, 0) / values.length,
    composite_severity: 'good',
    criterion_metrics: { wrist_height_delta: 0.1 },
    coaching: { primary, tips: primary ? [primary] : [], encouragement: null },
    landmarks: [],
  }
}

function run(state: DemoState, frames: Array<[number, HandResult[]]>): DemoState {
  return frames.reduce((s, [t, hands]) => stepDemo(s, t, hands), state)
}

describe('stepDemo', () => {
  it('starts the hold only after the hand stays visible', () => {
    let s = createDemoState()
    s = stepDemo(s, 0, [hand('Left')])
    expect(s.phase).toBe('find')
    s = stepDemo(s, FIND_STABLE_MS - 1, [hand('Left')])
    expect(s.phase).toBe('find')
    s = stepDemo(s, FIND_STABLE_MS, [hand('Left')])
    expect(s.phase).toBe('hold')
  })

  it('resets the find timer when the hand disappears', () => {
    const s = run(createDemoState(), [
      [0, [hand('Left')]],
      [500, []],
      [900, [hand('Left')]],
      [1500, [hand('Left')]],
    ])
    expect(s.phase).toBe('find')
    expect(s.findSinceMs).toBe(900)
  })

  it('pauses the hold without a hand and caps long frame gaps', () => {
    let s = run(createDemoState(), [
      [0, [hand('Left')]],
      [FIND_STABLE_MS, [hand('Left')]],
    ])
    expect(s.holdElapsedMs).toBe(0)
    s = stepDemo(s, FIND_STABLE_MS + 250, [hand('Left')])
    expect(s.holdElapsedMs).toBe(250)
    s = stepDemo(s, FIND_STABLE_MS + 500, [])
    s = stepDemo(s, FIND_STABLE_MS + 5000, [hand('Left')])
    expect(s.holdElapsedMs).toBe(250)
    s = stepDemo(s, FIND_STABLE_MS + 9000, [hand('Left')])
    expect(s.holdElapsedMs).toBe(250 + MAX_FRAME_GAP_MS)
  })

  it('finishes after HOLD_MS of visible frames and then ignores input', () => {
    let s = run(createDemoState(), [
      [0, [hand('Left')]],
      [FIND_STABLE_MS, [hand('Left')]],
    ])
    for (let t = FIND_STABLE_MS + 250; s.phase === 'hold'; t += 250) {
      s = stepDemo(s, t, [hand('Left'), hand('Right')])
    }
    expect(s.phase).toBe('done')
    expect(s.holdElapsedMs).toBeGreaterThanOrEqual(HOLD_MS)
    expect(s.samples).toHaveLength((HOLD_MS / 250) * 2)
    expect(stepDemo(s, 1e9, [hand('Left')])).toBe(s)
  })
})

describe('summarizeDemo', () => {
  it('averages per hand and focuses the weaker hand', () => {
    const samples = run(createDemoState(), [
      [0, [hand('Left')]],
      [FIND_STABLE_MS, [hand('Left')]],
      [1250, [hand('Left', { thumb_position: 40 }), hand('Right', { hand_arch: 70 })]],
      [1500, [hand('Left', { thumb_position: 60 }), hand('Right', { hand_arch: 70 })]],
    ]).samples
    const summary = summarizeDemo(samples)
    expect(summary.hands.map((h) => h.hand)).toEqual(['Left', 'Right'])
    const left = summary.hands[0]
    expect(left.frames).toBe(2)
    expect(left.scores.thumb_position).toBe(50)
    expect(left.severities.thumb_position).toBe('warning')
    expect(left.weakest).toBe('thumb_position')
    expect(left.metrics.wrist_height_delta).toBeCloseTo(0.1)
    expect(summary.focusHand).toBe('Left')
  })

  it('picks the most frequent primary tip with its latest wording', () => {
    const s = run(createDemoState(), [
      [0, [hand('Left')]],
      [FIND_STABLE_MS, [hand('Left')]],
      [1250, [hand('Left', {}, tip('hand_arch', 'old'))]],
      [1500, [hand('Left', {}, tip('thumb_position'))]],
      [1750, [hand('Left', {}, tip('hand_arch', 'new'))]],
    ])
    expect(summarizeDemo(s.samples).hands[0].fallbackTip?.problem).toBe('new')
  })

  it('handles an empty run', () => {
    expect(summarizeDemo([])).toEqual({ hands: [], focusHand: null })
  })
})

describe('severityFromScore', () => {
  it('uses the smoother bands', () => {
    expect(severityFromScore(80)).toBe('good')
    expect(severityFromScore(79.9)).toBe('warning')
    expect(severityFromScore(49)).toBe('critical')
    expect(severityFromScore(null)).toBe('unknown')
  })
})

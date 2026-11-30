import { describe, expect, it } from 'vitest'
import traces from '../../../data/coach/live_replay_v1.json'
import { createLivePolicy, observedIssues, issueKey } from './liveIntervention'
import type { HandResult } from './api'

describe('live policy replay', () => {
  it.each(traces)('$id', scenario => {
    const policy = createLivePolicy()
    for (const frame of scenario.frames) {
      const hands = frame.observed.map(o => ({
        label: o.hand, handedness: o.hand, confidence: o.confidence, scores: { [o.criterion]: o.severity === 'critical' ? 30 : 65 },
        coaching: { tips: [{ ...o, priority: 0 }] },
      })) as unknown as HandResult[]
      const winner = policy(observedIssues(hands, scenario.side_view), frame.at)
      expect(winner ? issueKey(winner) : null).toBe(frame.expected)
    }
  })
})

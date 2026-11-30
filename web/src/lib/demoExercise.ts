/**
 * Guided first-run demo exercise: find a hand, hold a relaxed five-finger
 * shape for a few seconds, then summarize. Pure logic so it can be tested
 * without a camera; `pages/DemoExercise.tsx` feeds it scored frames.
 */

import type { CoachingTip, HandResult } from './api'
import { COACH_CRITERIA, COACH_METRICS } from './coachPlan'

export type DemoPhase = 'find' | 'hold' | 'done'

/** A hand must stay visible this long before the hold starts. */
export const FIND_STABLE_MS = 1000
/** Hand-visible time needed to finish the hold. */
export const HOLD_MS = 10_000
/** Longest gap between frames that still counts toward the hold. */
export const MAX_FRAME_GAP_MS = 600

/** Same bands as `scoreSmooth.ts` defaults. */
const GOOD_MIN = 80
const WARNING_MIN = 50

export interface DemoSample {
  hand: string
  confidence: number
  composite: number | null
  scores: Record<string, number | null>
  metrics: Record<string, number | null>
  primary: CoachingTip | null
}

export interface DemoState {
  phase: DemoPhase
  findSinceMs: number | null
  holdElapsedMs: number
  lastHoldFrameMs: number | null
  samples: DemoSample[]
}

export function createDemoState(): DemoState {
  return {
    phase: 'find',
    findSinceMs: null,
    holdElapsedMs: 0,
    lastHoldFrameMs: null,
    samples: [],
  }
}

function toSample(hand: HandResult): DemoSample {
  return {
    hand: hand.label,
    confidence: hand.confidence,
    composite: hand.composite_score,
    scores: { ...hand.scores },
    metrics: { ...hand.criterion_metrics },
    primary: hand.coaching?.primary ?? null,
  }
}

/**
 * Advance the exercise by one scored frame. The hold timer only runs while
 * a hand is visible; losing the hand pauses it rather than resetting it.
 */
export function stepDemo(state: DemoState, tMs: number, hands: HandResult[]): DemoState {
  const visible = hands.length > 0

  if (state.phase === 'find') {
    if (!visible) return { ...state, findSinceMs: null }
    const since = state.findSinceMs ?? tMs
    if (tMs - since >= FIND_STABLE_MS) {
      return { ...state, phase: 'hold', findSinceMs: since, lastHoldFrameMs: tMs }
    }
    return { ...state, findSinceMs: since }
  }

  if (state.phase === 'hold') {
    if (!visible) return { ...state, lastHoldFrameMs: null }
    const gap = state.lastHoldFrameMs == null ? 0 : tMs - state.lastHoldFrameMs
    const holdElapsedMs = state.holdElapsedMs + Math.min(Math.max(gap, 0), MAX_FRAME_GAP_MS)
    const samples = [...state.samples, ...hands.map(toSample)]
    return {
      ...state,
      phase: holdElapsedMs >= HOLD_MS ? 'done' : 'hold',
      holdElapsedMs,
      lastHoldFrameMs: tMs,
      samples,
    }
  }

  return state
}

export function severityFromScore(score: number | null): string {
  if (score == null || !Number.isFinite(score)) return 'unknown'
  if (score >= GOOD_MIN) return 'good'
  if (score >= WARNING_MIN) return 'warning'
  return 'critical'
}

function mean(values: Array<number | null | undefined>): number | null {
  const finite = values.filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
  if (!finite.length) return null
  return finite.reduce((a, b) => a + b, 0) / finite.length
}

export interface DemoHandSummary {
  hand: string
  frames: number
  confidence: number
  composite: number | null
  scores: Record<string, number | null>
  severities: Record<string, string>
  metrics: Record<string, number | null>
  strongest: string | null
  weakest: string | null
  /** Most frequent per-frame primary tip, latest wording. Fallback when the coach plan call fails. */
  fallbackTip: CoachingTip | null
}

export interface DemoSummary {
  hands: DemoHandSummary[]
  /** Hand with the lower mean composite; the one the coaching tip is about. */
  focusHand: string | null
}

function summarizeHand(hand: string, samples: DemoSample[]): DemoHandSummary {
  const scores: Record<string, number | null> = {}
  const severities: Record<string, string> = {}
  for (const name of COACH_CRITERIA) {
    scores[name] = mean(samples.map((s) => s.scores[name]))
    severities[name] = severityFromScore(scores[name])
  }
  const metrics: Record<string, number | null> = {}
  for (const key of Object.values(COACH_METRICS)) {
    metrics[key] = mean(samples.map((s) => s.metrics[key]))
  }

  const ranked = COACH_CRITERIA.filter((name) => scores[name] != null).sort(
    (a, b) => (scores[b] as number) - (scores[a] as number),
  )

  const counts = new Map<string, number>()
  const latest = new Map<string, CoachingTip>()
  for (const s of samples) {
    if (!s.primary) continue
    counts.set(s.primary.criterion, (counts.get(s.primary.criterion) ?? 0) + 1)
    latest.set(s.primary.criterion, s.primary)
  }
  let fallbackTip: CoachingTip | null = null
  let best = 0
  for (const [criterion, count] of counts) {
    if (count > best) {
      best = count
      fallbackTip = latest.get(criterion) ?? null
    }
  }

  return {
    hand,
    frames: samples.length,
    confidence: mean(samples.map((s) => s.confidence)) ?? 0,
    composite: mean(samples.map((s) => s.composite)),
    scores,
    severities,
    metrics,
    strongest: ranked[0] ?? null,
    weakest: ranked.length > 1 ? ranked[ranked.length - 1] : null,
    fallbackTip,
  }
}

export function summarizeDemo(samples: DemoSample[]): DemoSummary {
  const byHand = new Map<string, DemoSample[]>()
  for (const s of samples) {
    const list = byHand.get(s.hand) ?? []
    list.push(s)
    byHand.set(s.hand, list)
  }
  const hands = [...byHand.entries()]
    .map(([hand, list]) => summarizeHand(hand, list))
    .sort((a, b) => a.hand.localeCompare(b.hand))

  const focus = [...hands].sort((a, b) => (a.composite ?? 101) - (b.composite ?? 101))[0]
  return { hands, focusHand: focus?.hand ?? null }
}

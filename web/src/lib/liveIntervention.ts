import type { CoachingTip, HandResult } from './api'

export interface Observation {
  hand: string
  tip: CoachingTip
  score: number
}

export function observedIssues(hands: HandResult[], sideView: boolean): Observation[] {
  const observations: Observation[] = []
  // The scorer resolves a duplicate MediaPipe hand label by screen position.
  // That label is sufficient for the score cards, but cannot ground a hand-specific cue.
  if (hands.length > 1 && new Set(hands.map(h => h.handedness)).size < hands.length) return observations
  for (const hand of hands) {
    if (!['left', 'right'].includes(hand.label.toLowerCase()) || !(hand.confidence >= 0.6)) continue
    for (const tip of hand.coaching.tips) {
      if (tip.direction === 'generic' || (tip.criterion === 'wrist_height' && !sideView)) continue
      const score = hand.scores[tip.criterion]
      if (score == null || !Number.isFinite(score)) continue
      observations.push({ hand: hand.label, tip, score })
    }
  }
  return observations
}

export function issueKey({ hand, tip }: Observation) {
  return [hand, tip.criterion, tip.direction].join('|')
}

/** Only uninterrupted observations can establish a correction. */
export function createLivePolicy() {
  let since = new Map<string, number>()
  const cooldownUntil = new Map<string, number>()
  let active = ''
  let lastFrame = -Infinity
  return (observations: Observation[], now: number, focus?: string) => {
    if (now - lastFrame > 1500) {
      if (active) cooldownUntil.set(active, lastFrame + 8000)
      since.clear()
      active = ''
    }
    lastFrame = now
    since = new Map(observations.map(o => [issueKey(o), since.get(issueKey(o)) ?? now]))
    const ready = observations.filter(o => {
      const key = issueKey(o)
      return now - since.get(key)! >= 1200 && (active === key || now >= (cooldownUntil.get(key) ?? 0))
    })
    ready.sort((a, b) => Number(b.tip.severity === 'critical') - Number(a.tip.severity === 'critical')
      || Number(b.tip.criterion === focus) - Number(a.tip.criterion === focus)
      || a.tip.priority - b.tip.priority || a.score - b.score || issueKey(a).localeCompare(issueKey(b)))
    const winner = ready[0]
    const next = winner ? issueKey(winner) : ''
    if (active && active !== next) cooldownUntil.set(active, now + 8000)
    active = next
    return winner
  }
}

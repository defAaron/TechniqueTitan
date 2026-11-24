import { useCallback, useEffect, useRef, useState } from 'react'
import { ScorePanel } from '../components/analyze'
import { AddToProgressButton } from '../components/progress'
import {
  analyzeFrame,
  formatApiError,
  reduceProgressSession,
  scoreLandmarks,
  type AnalyzeResponse,
  type Coaching,
  type HandResult,
  type ProgressTick,
  type SessionDraftOut,
} from '../lib/api'
import {
  detectHandsVideo,
  drawHandOverlays,
  severityHex,
} from '../lib/mediapipe'
import {
  COACH_METRICS,
  buildCoachPlanRequestBody,
  fetchCoachPlan,
  applyCoachPlanToCoaching,
  normalizeApiHand,
  withPrimaryWording,
} from '../lib/coachPlan'
import { rewordTip } from '../lib/coachModel'
import { createScoreSmoother } from '../lib/scoreSmooth'
import { CoachWordingToggle } from '../components/coach'
import { useAuth } from '../lib/auth'

import { createLivePolicy, observedIssues, issueKey, type Observation } from '../lib/liveIntervention'
import { buildCoachPlanHistoryFromSessions, loadCoachFocusRow } from '../lib/coachFocus'
import { listPracticeSessions, type PracticeSessionListRow } from '../lib/progress'

const EMPTY_COACHING: Coaching = { primary: null, tips: [], encouragement: null }
const SCORING_IDEALS: Record<string, [number, number]> = {
  wrist_height: [-0.0711, 0.966],
  finger_curvature: [117.5, 161.9],
  thumb_position: [18.15, 47.41],
  wrist_lateral: [-10.0, 10.0],
  hand_arch: [0.0324, 0.1616],
}

const SEVERITY_RANK: Record<string, number> = {
  critical: 3,
  warning: 2,
  good: 1,
  unknown: 0,
}

type Mode = 'landmarks' | 'frames'

export function LivePractice() {
  const { isAdmin, user } = useAuth()
  const videoRef = useRef<HTMLVideoElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const rafRef = useRef<number>(0)
  const lastSendRef = useRef(0)
  const inFlightRef = useRef(false)
  const backoffUntilRef = useRef(0)

  const [running, setRunning] = useState(false)
  const [adminMode, setAdminMode] = useState<Mode>('landmarks')
  const scoringMode: Mode = isAdmin ? adminMode : 'landmarks'
  const [error, setError] = useState<string | null>(null)
  const [status, setStatus] = useState('Camera idle')
  const [hands, setHands] = useState<HandResult[]>([])

  const lastResultsRef = useRef<AnalyzeResponse | null>(null)
  const scoreSmootherRef = useRef(createScoreSmoother())
  const policy = useRef(createLivePolicy())
  const activeKey = useRef('')
  const requestId = useRef(0)
  const epoch = useRef(0)
  const wording = useRef<Coaching>(EMPTY_COACHING)
  const [sideView, setSideView] = useState(false)
  const history = useRef<PracticeSessionListRow[]>([])
  const focus = useRef<string | undefined>(undefined)
  useEffect(() => {
    let live = true
    history.current = []
    focus.current = undefined
    if (user) {
      void listPracticeSessions(40).then(rows => {
        if (live) history.current = rows.filter(row => row.source === 'live')
      }).catch(() => {})
      void loadCoachFocusRow(user.id).then(lock => {
        if (live && lock && lock.locked_until > new Date().toISOString().slice(0, 10)) focus.current = lock.criterion
      }).catch(() => {})
    }
    return () => { live = false }
  }, [user])

  const sessionStartRef = useRef(0)
  const ticksRef = useRef<ProgressTick[]>([])
  const framesSeenRef = useRef(0)
  const [progressDraft, setProgressDraft] = useState<SessionDraftOut | null>(null)
  const [finalizing, setFinalizing] = useState(false)

  const finalizeSession = useCallback(async () => {
    if (!ticksRef.current.length) {
      setProgressDraft(null)
      return
    }
    setFinalizing(true)
    try {
      const draft = await reduceProgressSession({
        source: 'live',
        duration_s: Math.max(0, (Date.now() - sessionStartRef.current) / 1000),
        frames_seen: framesSeenRef.current,
        ticks: ticksRef.current,
      })
      setProgressDraft(draft)
    } catch {
      setProgressDraft(null)
    } finally {
      setFinalizing(false)
    }
  }, [])

  const stopCamera = useCallback(() => {
    epoch.current++
    requestId.current++
    setHands([])
    cancelAnimationFrame(rafRef.current)
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    if (videoRef.current) videoRef.current.srcObject = null
    lastResultsRef.current = null
    setRunning(false)
    setStatus('Camera idle')
    void finalizeSession()
  }, [finalizeSession])

  useEffect(() => () => stopCamera(), [stopCamera])

  const paintFrame = useCallback((results: AnalyzeResponse | null) => {
    const video = videoRef.current
    const canvas = canvasRef.current
    if (!video || !canvas) return
    const w = video.videoWidth || 640
    const h = video.videoHeight || 480
    if (canvas.width !== w) canvas.width = w
    if (canvas.height !== h) canvas.height = h
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.drawImage(video, 0, 0, w, h)
    if (results?.hands.length) {
      drawHandOverlays(
        ctx,
        results.hands.map((hand) => ({
          landmarks: hand.landmarks,
          color: severityHex(hand.composite_severity),
          marker: hand.label.slice(0, 1).toUpperCase(),
        })),
        w,
        h,
      )
    }
  }, [])

  const smoothHands = useCallback((handsIn: HandResult[], tMs: number): HandResult[] => {
    return handsIn.map((hand) => {
      const smoothed = scoreSmootherRef.current.update({
        hand: hand.label,
        tMs,
        scores: hand.scores,
        metrics: Object.fromEntries(Object.entries(COACH_METRICS).map(([c, k]) => [c, hand.criterion_metrics[k]])),
        ideals: SCORING_IDEALS,
      })

      const scores = { ...hand.scores }
      const severities = { ...hand.severities }

      for (const [key, out] of Object.entries(smoothed.criteria)) {
        if (out.score != null) scores[key] = out.score
        severities[key] = out.severity
      }

      let composite_severity = hand.composite_severity
      let worstRank = -1
      for (const sev of Object.values(severities)) {
        const rank = SEVERITY_RANK[String(sev)] ?? 0
        if (rank > worstRank) {
          worstRank = rank
          composite_severity = sev
        }
      }

      return {
        ...hand,
        scores,
        severities,
        composite_severity,
        coaching: EMPTY_COACHING,
      }
    })
  }, [])

  const applyCoachPlanToDisplay = useCallback((handLabel: string, coaching: Coaching) => {
    const display = lastResultsRef.current
    if (!display) return
    const hand = display.hands.find((h) => h.label === handLabel)
    if (!hand) return
    wording.current = coaching
    const updatedHands = display.hands.map((h) =>
      h.label === handLabel ? { ...h, coaching } : h,
    )
    const nextDisplay = { ...display, hands: updatedHands }
    lastResultsRef.current = nextDisplay
    setHands([...updatedHands].sort((a, b) => a.label.localeCompare(b.label)))
  }, [])

  const requestWording = useCallback((issue: Observation, hand: HandResult, id: number) => {
    const label = normalizeApiHand(issue.hand)
    if (!label) return
    const { tip } = issue
    const body = buildCoachPlanRequestBody({
      hand: label, scores: { [tip.criterion]: issue.score },
      severities: { [tip.criterion]: tip.severity }, metrics: hand.criterion_metrics,
    })
    const scoringVersion = lastResultsRef.current?.scoring_version
    const comparable = history.current.filter(row => scoringVersion && scoringVersion !== 'unknown'
      && row.scoring_version === scoringVersion)
    body.history = buildCoachPlanHistoryFromSessions(comparable).map(entry => ({
      ...entry, hands: entry.hands.filter(h => h.hand === label),
    })).filter(entry => entry.hands.length)
    void fetchCoachPlan(body).then(async outcome => {
      if (id !== requestId.current || !outcome.ok) return
      const response = outcome.response
      const plan = response.plan
      if (!plan || !response.problem || !response.fix || plan.criterion !== tip.criterion ||
          plan.direction !== tip.direction || plan.hand !== label) return
      const { coaching } = applyCoachPlanToCoaching(EMPTY_COACHING, response, null)
      applyCoachPlanToDisplay(issue.hand, coaching)
      if (plan.wording?.version !== 2) return
      const result = await rewordTip(plan, { problem: response.problem, fix: response.fix })
      if (result.renderer === 'model' && id === requestId.current)
        applyCoachPlanToDisplay(issue.hand, withPrimaryWording(coaching, result))
    })
  }, [applyCoachPlanToDisplay])

  const applyResults = useCallback(
    (res: AnalyzeResponse) => {
      const tMs = sessionStartRef.current
        ? Math.max(0, Date.now() - sessionStartRef.current)
        : 0
      const smoothedHands = smoothHands(res.hands, tMs)
      const issue = policy.current(observedIssues(res.hands, sideView), tMs, focus.current)
      const key = issue ? issueKey(issue) + '|' + issue.tip.severity : ''
      const changed = key !== activeKey.current
      if (changed) {
        requestId.current++
        activeKey.current = key
        wording.current = issue ? { primary: issue.tip, tips: [issue.tip], encouragement: null } : EMPTY_COACHING
      }
      const hand = smoothedHands.find(h => h.label === issue?.hand)
      if (hand) hand.coaching = wording.current

      const display: AnalyzeResponse = { ...res, hands: smoothedHands }
      lastResultsRef.current = display
      setHands([...smoothedHands].sort((a, b) => a.label.localeCompare(b.label)))
      paintFrame(display)
      if (display.message && !display.hands.length) setStatus(display.message)
      else setStatus(display.hands.length ? `${display.hands.length} hand(s)` : 'No hand')
      if (changed && issue && hand) requestWording(issue, hand, requestId.current)
      if (display.hands.length && sessionStartRef.current) {
        framesSeenRef.current += 1
        const rawByLabel = new Map(res.hands.map((hand) => [hand.label, hand]))
        for (const hand of display.hands) {
          const raw = rawByLabel.get(hand.label) ?? hand
          ticksRef.current.push({
            t_ms: tMs,
            hand: raw.label,
            confidence: raw.confidence,
            composite_score: raw.composite_score,
            scores: raw.scores,
            severities: raw.severities,
            coaching: hand.coaching,
          })
        }
      }
    },
    [sideView, requestWording, paintFrame, smoothHands],
  )

  const tick = useCallback(async () => {
    const generation = epoch.current
    const video = videoRef.current
    if (!video || video.readyState < 2) {
      rafRef.current = requestAnimationFrame(() => void tick())
      return
    }

    paintFrame(lastResultsRef.current)

    const now = performance.now()
    if (now < backoffUntilRef.current) {
      rafRef.current = requestAnimationFrame(() => void tick())
      return
    }

    // Landmarks ~4 Hz; frames ~2 Hz — matches API per-path budgets.
    const interval = scoringMode === 'landmarks' ? 250 : 500
    if (!inFlightRef.current && now - lastSendRef.current >= interval) {
      lastSendRef.current = now
      inFlightRef.current = true
      try {
        if (scoringMode === 'landmarks') {
          const detected = await detectHandsVideo(video, now)
          if (detected.length) {
            const res = await scoreLandmarks(detected, {
              imageWidth: video.videoWidth,
              imageHeight: video.videoHeight,
            })
            if (generation !== epoch.current) return
            setError(null)
            applyResults(res)
          } else {
            if (generation !== epoch.current) return
            applyResults({ hands: [], message: 'Show your whole hand and wrist.', overlay_png_base64: null })
          }
        } else {
          const canvas = document.createElement('canvas')
          canvas.width = video.videoWidth
          canvas.height = video.videoHeight
          const ctx = canvas.getContext('2d')
          if (ctx) {
            ctx.drawImage(video, 0, 0)
            const blob = await new Promise<Blob | null>((resolve) =>
              canvas.toBlob(resolve, 'image/jpeg', 0.7),
            )
            if (blob) {
              const res = await analyzeFrame(blob, false)
              if (generation !== epoch.current) return
              setError(null)
              applyResults(res)
            }
          }
        }
      } catch (err) {
        if (generation !== epoch.current) return
        applyResults({ hands: [], message: 'Waiting for scoring', overlay_png_base64: null })
        const message = formatApiError(err, 'Live analysis failed')
        if (message.toLowerCase().includes('rate limit')) {
          // Pause briefly instead of spamming the API / sticky red error.
          backoffUntilRef.current = performance.now() + 2000
          setStatus('Rate limited — pausing briefly…')
        } else {
          setError(message)
        }
      } finally {
        if (generation === epoch.current) inFlightRef.current = false
      }
    }

    rafRef.current = requestAnimationFrame(() => void tick())
  }, [applyResults, scoringMode, paintFrame])

  async function startCamera() {
    setError(null)
    setHands([])
    setProgressDraft(null)
    ticksRef.current = []
    framesSeenRef.current = 0
    sessionStartRef.current = Date.now()
    scoreSmootherRef.current = createScoreSmoother()
    const generation = ++epoch.current
    requestId.current++
    policy.current = createLivePolicy()
    activeKey.current = ''
    wording.current = EMPTY_COACHING
    inFlightRef.current = false
    backoffUntilRef.current = 0
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      })
      if (generation !== epoch.current) { stream.getTracks().forEach(track => track.stop()); return }
      streamRef.current = stream
      const video = videoRef.current
      if (!video) return
      video.srcObject = stream
      await video.play()
      if (generation !== epoch.current) return
      setRunning(true)
      setStatus(
        scoringMode === 'landmarks'
          ? 'Loading hand tracking… first frame may take a moment'
          : 'Streaming frames to API (admin fallback)…',
      )
      rafRef.current = requestAnimationFrame(() => void tick())
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Could not open camera. Check browser permissions.',
      )
      stopCamera()
    }
  }

  const leftHand = hands.find((h) => h.label.toLowerCase() === 'left')
  const rightHand = hands.find((h) => h.label.toLowerCase() === 'right')

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <header>
          <h1 className="font-cinematic text-3xl font-normal tracking-tight text-white sm:text-4xl">
            Live practice
          </h1>
        </header>
        <p className="max-w-md font-body text-sm font-light text-white/40">
          Real-time feedback from your camera. Hand tracking runs in your browser; landmarks are sent for scoring in landmark mode. Show your entire hand and wrist.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-4">
        {isAdmin ? (
          <div
            className="flex border border-white/15 text-sm"
            role="group"
            aria-label="Live scoring mode (admin)"
          >
            {(
              [
                ['landmarks', 'Landmarks'],
                ['frames', 'Frame upload (fallback)'],
              ] as const
            ).map(([value, label]) => (
              <button
                key={value}
                type="button"
                disabled={running}
                onClick={() => setAdminMode(value)}
                className={[
                  'px-4 py-2.5 font-body uppercase tracking-[0.18em] transition-colors duration-300',
                  adminMode === value
                    ? 'bg-white text-black'
                    : 'text-white/50 hover:text-white',
                ].join(' ')}
              >
                {label}
              </button>
            ))}
          </div>
        ) : null}
        {!running ? (
          <button
            type="button"
            onClick={() => void startCamera()}
            className="border border-white/30 px-8 py-2.5 font-body text-sm uppercase tracking-[0.3em] text-white/80 transition-all duration-500 hover:border-white hover:text-white"
          >
            Start camera
          </button>
        ) : (
          <button
            type="button"
            onClick={stopCamera}
            className="border border-critical/50 bg-critical/10 px-8 py-2.5 font-body text-sm uppercase tracking-[0.3em] text-critical transition-colors hover:bg-critical/20"
          >
            Stop
          </button>
        )}
        <label className="font-body text-sm"><input type="checkbox" disabled={running} checked={sideView}
          onChange={event => setSideView(event.target.checked)} /> Side view shows wrist and knuckle height</label>
        <span role="status" className="font-body text-sm text-white/60">{status}</span>
        <CoachWordingToggle className="sm:ml-auto" />
      </div>

      {!running && (progressDraft || finalizing) && (
        <div className="space-y-2">
          {finalizing && (
            <p className="font-body text-sm text-white/50">Building session summary…</p>
          )}
          <AddToProgressButton draft={progressDraft} />
        </div>
      )}

      {error && (
        <p className="border border-critical/40 bg-critical/10 px-4 py-3 text-base text-critical">
          {error}
        </p>
      )}

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <div className="relative aspect-video min-h-56 overflow-hidden border border-white/10 bg-black">
          <video ref={videoRef} playsInline muted className="hidden" />
          <canvas ref={canvasRef} className="absolute inset-0 h-full w-full object-contain" />
          {!running && (
            <div className="absolute inset-0 flex items-center justify-center font-body text-base text-white/40">
              Camera preview will appear here
            </div>
          )}
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <HandSlot label="Left" hand={leftHand} running={running} />
          <HandSlot label="Right" hand={rightHand} running={running} />
        </div>
      </div>
    </div>
  )
}

function HandSlot({
  label,
  hand,
  running,
}: {
  label: string
  hand: HandResult | undefined
  running: boolean
}) {
  if (hand) return <ScorePanel hand={hand} dense />

  return (
    <div className="flex h-full min-h-48 items-center justify-center border border-white/10 bg-zinc-950 px-4 py-6 text-center">
      <p className="font-body text-sm text-white/40">
        {running ? `Waiting for ${label.toLowerCase()} hand…` : `${label} hand`}
      </p>
    </div>
  )
}

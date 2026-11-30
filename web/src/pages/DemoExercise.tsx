import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { CoachingTips, ScorePanel } from '../components/analyze'
import {
  CRITERION_LABELS,
  formatApiError,
  scoreLandmarks,
  severityColor,
  type Coaching,
  type HandResult,
} from '../lib/api'
import {
  buildCoachPlanRequestBody,
  fetchCoachPlan,
  normalizeApiHand,
} from '../lib/coachPlan'
import {
  HOLD_MS,
  createDemoState,
  stepDemo,
  summarizeDemo,
  type DemoHandSummary,
  type DemoPhase,
  type DemoSummary,
} from '../lib/demoExercise'
import { detectHandsVideo, drawHandOverlays, severityHex } from '../lib/mediapipe'
import { useAuth } from '../lib/auth'

type Stage = 'intro' | DemoPhase

const EMPTY_COACHING: Coaching = { primary: null, tips: [], encouragement: null }
/** Same landmark cadence as Live practice (~4 Hz) to stay inside the API budget. */
const SEND_INTERVAL_MS = 250

const STEPS: Array<{ stage: Stage; title: string; body: string }> = [
  {
    stage: 'find',
    title: 'Show your hand',
    body: 'Rest one or both hands on the keys (a tabletop works too). Keep the whole hand and wrist in frame.',
  },
  {
    stage: 'hold',
    title: 'Hold a five-finger position',
    body: 'Place each finger on its own key, curve them gently, and keep the wrist level. Stay still for a few seconds.',
  },
  {
    stage: 'done',
    title: 'Your snapshot',
    body: 'See the given feedback based on your hand posture. Stronger and higher accuracy feedback can be received if you create an account.',
  },
]

function toDisplayHand(summary: DemoHandSummary, coaching: Coaching): HandResult {
  return {
    label: summary.hand,
    handedness: summary.hand,
    confidence: summary.confidence,
    scores: summary.scores,
    severities: summary.severities,
    composite_score: summary.composite,
    composite_severity:
      Object.values(summary.severities).find((s) => s === 'critical') ??
      Object.values(summary.severities).find((s) => s === 'warning') ??
      'good',
    criterion_metrics: summary.metrics,
    coaching,
    landmarks: [],
  }
}

/** Placeholder bar widths so the real per-check scores never reach the DOM. */
const LOCKED_BAR_WIDTHS = ['72%', '48%', '86%', '60%', '38%']

/**
 * Signed-out results: the overall score is shown, the five per-check scores
 * are greyed out behind a sign-up link.
 */
function LockedScorePanel({ hand, signupPath }: { hand: HandResult; signupPath: string }) {
  return (
    <section className="animate-fade-up border border-white/10 bg-zinc-950 p-5">
      <header className="mb-4 flex items-baseline justify-between gap-2">
        <h3 className="font-cinematic text-xl font-normal tracking-tight text-white">
          {hand.label} hand
        </h3>
        <span className="font-body text-sm uppercase tracking-widest text-white/40">Overall</span>
      </header>
      <p
        className="mb-5 font-cinematic text-4xl font-normal tracking-tight"
        style={{ color: severityColor(hand.composite_severity) }}
      >
        {hand.composite_score != null ? Math.round(hand.composite_score) : '—'}
        <span className="ml-1 font-body text-base font-light text-white/40">/ 100</span>
      </p>
      <div className="relative">
        <ul aria-hidden="true" className="select-none space-y-3 opacity-40 blur-[3px]">
          {Object.values(CRITERION_LABELS).map((label, i) => (
            <li key={label} className="grid grid-cols-[1fr_2.5rem] items-center gap-2 text-base">
              <span className="truncate text-white/50">{label.replace(' deviation', '')}</span>
              <span className="text-right text-white/60">••</span>
              <div className="col-span-2 h-px bg-white/10">
                <div className="h-full bg-white/50" style={{ width: LOCKED_BAR_WIDTHS[i] }} />
              </div>
            </li>
          ))}
        </ul>
        <div className="absolute inset-0 flex items-center justify-center">
          <Link
            to={signupPath}
            className="border border-white/30 bg-black/70 px-5 py-2.5 text-center font-body text-sm uppercase tracking-[0.2em] text-white/80 transition-colors duration-300 hover:border-white hover:text-white"
          >
            Sign up to see all five checks
          </Link>
        </div>
      </div>
    </section>
  )
}

function fallbackCoaching(summary: DemoHandSummary): Coaching {
  const tip = summary.fallbackTip
  if (tip) return { primary: tip, tips: [tip], encouragement: null }
  return {
    primary: null,
    tips: [],
    encouragement: 'Solid hold. Nothing stood out enough to fix first.',
  }
}

async function coachingFor(summary: DemoHandSummary): Promise<Coaching> {
  const label = normalizeApiHand(summary.hand)
  if (!label) return fallbackCoaching(summary)
  const outcome = await fetchCoachPlan(
    buildCoachPlanRequestBody({
      hand: label,
      scores: summary.scores,
      severities: summary.severities,
      metrics: summary.metrics,
    }),
  )
  if (!outcome.ok) return fallbackCoaching(summary)
  const { plan, problem, fix, encouragement } = outcome.response
  if (plan && problem && fix) {
    const tip = {
      criterion: plan.criterion,
      severity: plan.severity,
      direction: plan.direction,
      problem,
      fix,
      priority: 0,
    }
    return { primary: tip, tips: [tip], encouragement: null }
  }
  if (encouragement) return { primary: null, tips: [], encouragement }
  return fallbackCoaching(summary)
}

export function DemoExercise() {
  const { user } = useAuth()
  const videoRef = useRef<HTMLVideoElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const rafRef = useRef(0)
  const epoch = useRef(0)
  const lastSendRef = useRef(0)
  const inFlightRef = useRef(false)
  const backoffUntilRef = useRef(0)
  const startRef = useRef(0)
  const demoRef = useRef(createDemoState())
  const lastHandsRef = useRef<HandResult[]>([])

  const [stage, setStage] = useState<Stage>('intro')
  const [holdMs, setHoldMs] = useState(0)
  const [handVisible, setHandVisible] = useState(false)
  const [status, setStatus] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [summary, setSummary] = useState<DemoSummary | null>(null)
  const [coaching, setCoaching] = useState<Coaching | null>(null)

  const stopCamera = useCallback(() => {
    epoch.current++
    cancelAnimationFrame(rafRef.current)
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    if (videoRef.current) videoRef.current.srcObject = null
    lastHandsRef.current = []
    inFlightRef.current = false
  }, [])

  useEffect(() => () => stopCamera(), [stopCamera])

  const paint = useCallback(() => {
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
    const hands = lastHandsRef.current
    if (hands.length) {
      drawHandOverlays(
        ctx,
        hands.map((hand) => ({
          landmarks: hand.landmarks,
          color: severityHex(hand.composite_severity),
          marker: hand.label.slice(0, 1).toUpperCase(),
        })),
        w,
        h,
      )
    }
  }, [])

  const finish = useCallback(() => {
    stopCamera()
    const result = summarizeDemo(demoRef.current.samples)
    setSummary(result)
    setStage('done')
    const focus = result.hands.find((h) => h.hand === result.focusHand)
    if (!focus) return
    const generation = epoch.current
    void coachingFor(focus).then((c) => {
      if (generation === epoch.current) setCoaching(c)
    })
  }, [stopCamera])

  const applyFrame = useCallback(
    (hands: HandResult[]) => {
      lastHandsRef.current = hands
      setHandVisible(hands.length > 0)
      const next = stepDemo(demoRef.current, Date.now() - startRef.current, hands)
      demoRef.current = next
      setHoldMs(next.holdElapsedMs)
      if (next.phase === 'done') finish()
      else setStage(next.phase)
    },
    [finish],
  )

  const tick = useCallback(async () => {
    const generation = epoch.current
    const video = videoRef.current
    if (!video || video.readyState < 2) {
      rafRef.current = requestAnimationFrame(() => void tick())
      return
    }
    paint()
    const now = performance.now()
    if (now >= backoffUntilRef.current && !inFlightRef.current && now - lastSendRef.current >= SEND_INTERVAL_MS) {
      lastSendRef.current = now
      inFlightRef.current = true
      try {
        const detected = await detectHandsVideo(video, now)
        if (generation !== epoch.current) return
        if (!detected.length) {
          setStatus(null)
          applyFrame([])
        } else {
          const res = await scoreLandmarks(detected, {
            imageWidth: video.videoWidth,
            imageHeight: video.videoHeight,
          })
          if (generation !== epoch.current) return
          setStatus(null)
          setError(null)
          applyFrame(res.hands)
        }
      } catch (err) {
        if (generation !== epoch.current) return
        const message = formatApiError(err, 'Scoring failed')
        if (message.toLowerCase().includes('rate limit')) {
          backoffUntilRef.current = performance.now() + 2000
          setStatus('Rate limited — pausing briefly…')
        } else {
          setError(message)
        }
      } finally {
        if (generation === epoch.current) inFlightRef.current = false
      }
      if (generation !== epoch.current) return
    }
    rafRef.current = requestAnimationFrame(() => void tick())
  }, [applyFrame, paint])

  async function start() {
    stopCamera()
    const generation = epoch.current
    demoRef.current = createDemoState()
    startRef.current = Date.now()
    lastSendRef.current = 0
    backoffUntilRef.current = 0
    setSummary(null)
    setCoaching(null)
    setHoldMs(0)
    setHandVisible(false)
    setError(null)
    setStage('find')
    setStatus('Starting camera…')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      })
      if (generation !== epoch.current) {
        stream.getTracks().forEach((t) => t.stop())
        return
      }
      streamRef.current = stream
      const video = videoRef.current
      if (!video) return
      video.srcObject = stream
      await video.play()
      if (generation !== epoch.current) return
      setStatus('Loading hand tracking… the first frame can take a moment')
      rafRef.current = requestAnimationFrame(() => void tick())
    } catch (err) {
      stopCamera()
      setStage('intro')
      setStatus(null)
      setError(
        err instanceof Error && err.name === 'NotAllowedError'
          ? 'Camera access was blocked. Allow the camera for this site and try again.'
          : formatApiError(err, 'Could not open the camera.'),
      )
    }
  }

  function cancel() {
    stopCamera()
    setStage('intro')
    setStatus(null)
  }

  const activeIndex = STEPS.findIndex((s) => s.stage === stage)
  const remainingS = Math.max(0, Math.ceil((HOLD_MS - holdMs) / 1000))
  const focusSummary = summary?.hands.find((h) => h.hand === summary.focusHand)
  const nextPath = '/live'

  return (
    <div className="space-y-8">
      <header>
        <h1 className="font-cinematic text-3xl font-normal tracking-tight text-white sm:text-4xl">
          Try it in 30 seconds
        </h1>
      </header>

      <ol className="grid gap-3 sm:grid-cols-3" aria-label="Demo steps">
        {STEPS.map((step, i) => {
          const state = i < activeIndex ? 'done' : i === activeIndex ? 'active' : 'todo'
          return (
            <li
              key={step.stage}
              aria-current={state === 'active' ? 'step' : undefined}
              className={[
                'group border px-4 py-4 transition-colors duration-300',
                state === 'active'
                  ? 'border-white/60 bg-white/5 hover:bg-white/[0.08]'
                  : 'border-white/10 hover:border-white/25 hover:bg-white/[0.03]',
              ].join(' ')}
            >
              <p className="font-body text-sm uppercase tracking-widest text-white/40 transition-colors duration-300 group-hover:text-white/60">
                {state === 'done' ? '✓' : `0${i + 1}`}
              </p>
              <p
                className={`mt-1 font-cinematic text-lg transition-colors duration-300 ${
                  state === 'todo' ? 'text-white/40 group-hover:text-white/75' : 'text-white'
                }`}
              >
                {step.title}
              </p>
              <p className="mt-1 font-body text-sm font-light text-white/50 transition-colors duration-300 group-hover:text-white/75">
                {step.body}
              </p>
            </li>
          )
        })}
      </ol>

      {error && (
        <p role="alert" className="border border-critical/40 bg-critical/10 px-4 py-3 text-base text-critical">
          {error}
        </p>
      )}

      {stage === 'intro' && (
        <div className="flex flex-wrap items-center gap-4">
          <button
            type="button"
            onClick={() => void start()}
            className="border border-white/30 px-8 py-3 font-body text-sm uppercase tracking-[0.3em] text-white/80 transition-all duration-500 hover:border-white hover:text-white"
          >
            Start demo
          </button>
          <p className="font-body text-sm text-white/40">
            Your browser will ask for camera access.
          </p>
        </div>
      )}

      <div className={stage === 'find' || stage === 'hold' ? 'space-y-4' : 'hidden'}>
        <div className="relative aspect-video max-h-[60vh] w-full overflow-hidden border border-white/10 bg-black">
          <video ref={videoRef} playsInline muted className="hidden" />
          <canvas ref={canvasRef} className="absolute inset-0 h-full w-full object-contain" />
          <div className="pointer-events-none absolute inset-x-0 top-0 flex justify-center p-4">
            <p
              role="status"
              aria-live="polite"
              className="bg-black/70 px-4 py-2 text-center font-body text-base text-white"
            >
              {status ??
                (stage === 'find'
                  ? handVisible
                    ? 'Got it — hold still…'
                    : 'Show your whole hand and wrist'
                  : handVisible
                    ? `Hold steady · ${remainingS}s`
                    : 'Paused — bring your hand back into frame')}
            </p>
          </div>
          {stage === 'hold' && (
            <div className="absolute inset-x-0 bottom-0 h-1.5 bg-white/10">
              <div
                className="h-full bg-white transition-[width] duration-300"
                style={{ width: `${Math.min(100, (holdMs / HOLD_MS) * 100)}%` }}
              />
            </div>
          )}
        </div>
        <button
          type="button"
          onClick={cancel}
          className="font-body text-sm uppercase tracking-[0.3em] text-white/50 transition-colors hover:text-white"
        >
          Cancel
        </button>
      </div>

      {stage === 'done' && summary && (
        <div className="space-y-8">
          {summary.hands.length === 0 ? (
            <p className="font-body text-base text-white/60">
              No hand was scored during the hold. Try again with your whole hand and wrist in frame.
            </p>
          ) : (
            <>
              {user && focusSummary && (
                <p className="max-w-2xl font-body text-base font-light text-white/60">
                  {focusSummary.strongest && (
                    <>
                      Strongest check:{' '}
                      <span className="text-white">{CRITERION_LABELS[focusSummary.strongest]}</span>.{' '}
                    </>
                  )}
                  {focusSummary.weakest && (
                    <>
                      Most room to grow:{' '}
                      <span className="text-white">{CRITERION_LABELS[focusSummary.weakest]}</span>.
                    </>
                  )}
                </p>
              )}
              <div className="grid gap-6 lg:grid-cols-2">
                {summary.hands.map((h) => {
                  const isFocus = h.hand === summary.focusHand
                  const display = toDisplayHand(h, isFocus ? coaching ?? EMPTY_COACHING : EMPTY_COACHING)
                  return (
                    <div key={h.hand} className="space-y-4">
                      {user ? (
                        <ScorePanel hand={display} compact />
                      ) : (
                        <LockedScorePanel hand={display} signupPath={`/signup?next=${encodeURIComponent(nextPath)}`} />
                      )}
                      {isFocus &&
                        (coaching ? (
                          <CoachingTips hand={display} />
                        ) : (
                          <p className="animate-pulse-soft font-body text-sm text-white/50">
                            Picking one thing to work on…
                          </p>
                        ))}
                    </div>
                  )
                })}
              </div>
              <p className="font-body text-sm text-white/40">
                A single short hold is a rough read. Practice sessions track how these checks move
                over time.
              </p>
            </>
          )}

          <div className="flex flex-wrap items-center gap-4 border-t border-white/10 pt-8">
            {user ? (
              <Link
                to={nextPath}
                className="border border-white/30 px-8 py-3 font-body text-sm uppercase tracking-[0.3em] text-white/80 transition-all duration-500 hover:border-white hover:text-white"
              >
                Open live practice
              </Link>
            ) : (
              <Link
                to={`/signup?next=${encodeURIComponent(nextPath)}`}
                className="border border-white/30 px-8 py-3 font-body text-sm uppercase tracking-[0.3em] text-white/80 transition-all duration-500 hover:border-white hover:text-white"
              >
                Sign up to save progress
              </Link>
            )}
            <button
              type="button"
              onClick={() => void start()}
              className="font-body text-sm uppercase tracking-[0.3em] text-white/50 transition-colors hover:text-white"
            >
              Run it again
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

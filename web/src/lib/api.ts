/** API client + shared types for Technique Titan. */

export const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? ''

function isNetworkError(err: unknown): boolean {
  if (!(err instanceof TypeError)) return false
  const message = err.message.toLowerCase()
  return (
    message === 'load failed' ||
    message === 'failed to fetch' ||
    message.includes('networkerror') ||
    message.includes('network request failed')
  )
}

export function formatApiError(err: unknown, fallback: string): string {
  if (isNetworkError(err)) {
    return API_BASE
      ? 'Cannot reach the analysis API. It may be waking up (Render free tier) — check /v1/health, then retry.'
      : 'Cannot reach the analysis API. Start it locally on port 8000, then retry.'
  }
  if (err instanceof Error && err.message) return err.message
  return fallback
}

async function apiFetch(input: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, init)
  } catch (err) {
    throw new Error(formatApiError(err, 'Request failed'))
  }
}

export async function pingApi(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/v1/health`, { method: 'GET' })
    if (!res.ok) return false
    const body = (await res.json()) as { status?: string }
    return body.status === 'ok'
  } catch {
    return false
  }
}

export const CRITERION_LABELS: Record<string, string> = {
  wrist_height: 'Wrist height',
  finger_curvature: 'Finger curvature',
  thumb_position: 'Thumb position',
  wrist_lateral: 'Wrist lateral deviation',
  hand_arch: 'Overall hand arch',
}

export type Severity = 'good' | 'warning' | 'critical' | 'unknown'

export interface CoachingTip {
  criterion: string
  severity: string
  direction: string
  problem: string
  fix: string
  priority: number
}

export interface Coaching {
  tips: CoachingTip[]
  primary: CoachingTip | null
  encouragement: string | null
}

export interface HandResult {
  label: string
  handedness: string
  confidence: number
  scores: Record<string, number | null>
  severities: Record<string, Severity | string>
  composite_score: number | null
  composite_severity: Severity | string
  criterion_metrics: Record<string, number | null>
  coaching: Coaching
  landmarks: number[][]
}

export interface HandSummary {
  hand: string
  frames_kept: number
  mean_composite: number | null
  p10_composite: number | null
  mean_scores: Record<string, number | null>
  frac_warning: Record<string, number>
  frac_critical: Record<string, number>
  primary_issue: string | null
  tip_problem: string | null
  tip_fix: string | null
}

export interface SessionSample {
  t_ms: number
  hand: string
  confidence: number
  composite: number | null
  scores: Record<string, number | null>
  severities: Record<string, string>
}

export interface SessionDraftOut {
  source: string
  duration_s: number
  frames_seen: number
  frames_kept: number
  scoring_version: string
  hands: HandSummary[]
  samples: SessionSample[]
}

export interface AnalyzeCoachPlan {
  plan: {
    hand: string
    criterion: string
    severity: string
    direction: string
    renderer: string
    score?: number | null
    tip_kind?: string | null
    metric_value?: number | null
    ideal?: number[] | null
  } | null
  problem: string | null
  fix: string | null
  encouragement: string | null
  plan_key: string | null
  lock: unknown | null
}

export interface AnalyzeResponse {
  scoring_version?: string | null
  hands: HandResult[]
  overlay_png_base64: string | null
  message: string | null
  progress_draft?: SessionDraftOut | null
  coach_plan?: AnalyzeCoachPlan | null
}

export interface VideoFrameScore {
  frame_index: number
  hands: HandResult[]
}

export interface VideoAnalyzeResponse {
  frames: VideoFrameScore[]
  timeline: Record<string, Array<number | null>>
  fps?: number
  message: string | null
  progress_draft?: SessionDraftOut | null
  coach_plan?: AnalyzeCoachPlan | null
}

export interface ProgressTick {
  t_ms: number
  hand: string
  confidence: number
  composite_score: number | null
  scores: Record<string, number | null>
  severities: Record<string, Severity | string>
  coaching?: Coaching
}

export async function reduceProgressSession(payload: {
  source: 'live' | 'photo' | 'video'
  duration_s: number
  frames_seen: number
  ticks: ProgressTick[]
}): Promise<SessionDraftOut> {
  const res = await apiFetch(`${API_BASE}/v1/progress/reduce`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) throw new Error(await parseError(res))
  return res.json()
}

export interface LandmarkHand {
  landmarks: number[][]
  world_landmarks?: number[][] | null
  handedness: 'Left' | 'Right'
  confidence: number
}

async function parseError(res: Response): Promise<string> {
  try {
    const body = await res.json()
    if (typeof body?.detail === 'string') return body.detail
    if (Array.isArray(body?.detail)) {
      return body.detail.map((d: { msg?: string }) => d.msg ?? JSON.stringify(d)).join('; ')
    }
  } catch {
    /* ignore */
  }
  return `Request failed (${res.status})`
}

export async function analyzeImage(
  file: File,
  includeOverlay = true,
): Promise<AnalyzeResponse> {
  const form = new FormData()
  form.append('file', file)
  form.append('include_overlay', String(includeOverlay))
  const res = await apiFetch(`${API_BASE}/v1/analyze/image`, {
    method: 'POST',
    body: form,
  })
  if (!res.ok) throw new Error(await parseError(res))
  return res.json()
}

export async function analyzeFrame(
  blob: Blob,
  includeOverlay = true,
): Promise<AnalyzeResponse> {
  const form = new FormData()
  form.append('file', blob, 'frame.jpg')
  form.append('include_overlay', String(includeOverlay))
  const res = await apiFetch(`${API_BASE}/v1/analyze/frame`, {
    method: 'POST',
    body: form,
  })
  if (!res.ok) throw new Error(await parseError(res))
  return res.json()
}

export async function analyzeVideo(
  file: File,
  stride = 5,
  maxFrames = 120,
): Promise<VideoAnalyzeResponse> {
  const form = new FormData()
  form.append('file', file)
  form.append('stride', String(stride))
  form.append('max_frames', String(maxFrames))
  const res = await apiFetch(`${API_BASE}/v1/analyze/video`, {
    method: 'POST',
    body: form,
  })
  if (!res.ok) throw new Error(await parseError(res))
  return res.json()
}

export async function scoreLandmarks(
  hands: LandmarkHand[],
  opts?: { includeOverlay?: boolean; imageWidth?: number; imageHeight?: number },
): Promise<AnalyzeResponse> {
  const res = await apiFetch(`${API_BASE}/v1/score/landmarks`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      hands,
      include_overlay: opts?.includeOverlay ?? false,
      image_width: opts?.imageWidth ?? 640,
      image_height: opts?.imageHeight ?? 480,
    }),
  })
  if (!res.ok) throw new Error(await parseError(res))
  return res.json()
}

export function overlayDataUrl(base64: string | null | undefined): string | null {
  if (!base64) return null
  return `data:image/png;base64,${base64}`
}

export function severityColor(severity: string): string {
  switch (severity) {
    case 'good':
      return 'var(--color-good)'
    case 'warning':
      return 'var(--color-warn)'
    case 'critical':
      return 'var(--color-critical)'
    default:
      return 'var(--color-muted)'
  }
}

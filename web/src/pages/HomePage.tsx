import { useEffect } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { CinematicFooter } from '../components/layout'
import { CinematicHero } from '../components/marketing'
import { CRITERION_LABELS } from '../lib/api'
import { useAuth } from '../lib/auth'

const PIANIST_IMG = '/landing/pianist.jpg'
const PHOTO_MODE_VIDEO = '/landing/photo-mode.mp4'
const VIDEO_MODE_VIDEO = '/landing/video-mode.mp4'

const criteria = [
  {
    n: '01',
    key: 'wrist_height',
    body: 'Where your wrist sits relative to the knuckle line.',
  },
  {
    n: '02',
    key: 'finger_curvature',
    body: 'How much curve each long finger holds on the key.',
  },
  {
    n: '03',
    key: 'thumb_position',
    body: 'How far the thumb sits from the rest of the hand.',
  },
  {
    n: '04',
    key: 'wrist_lateral',
    body: 'Sideways bend of the wrist against the forearm.',
  },
  {
    n: '05',
    key: 'hand_arch',
    body: 'The height of the arch across your knuckle bridge.',
  },
] as const

type Mode = {
  to: string
  title: string
  meta: string
  width: number
  height: number
} & (
  | { video: string; img?: never; alt?: never }
  | { img: string; alt: string; video?: never }
)

const modes: Mode[] = [
  {
    to: '/photo',
    title: 'Photo review',
    meta: 'Still frame · seconds',
    video: PHOTO_MODE_VIDEO,
    width: 3304,
    height: 2160,
  },
  {
    to: '/video',
    title: 'Video timeline',
    meta: 'Practice clip · over time',
    video: VIDEO_MODE_VIDEO,
    width: 3482,
    height: 2160,
  },
  {
    to: '/live',
    title: 'Live practice',
    meta: 'Browser camera · real-time',
    img: PIANIST_IMG,
    alt: 'Grand piano on a concert stage',
    width: 2400,
    height: 1600,
  },
]

function ModeMedia({ mode }: { mode: Mode }) {
  if (mode.video) {
    return (
      <video
        src={mode.video}
        width={mode.width}
        height={mode.height}
        autoPlay
        muted
        loop
        playsInline
        className="h-full w-full object-cover object-center"
      />
    )
  }

  return (
    <img
      src={mode.img}
      alt={mode.alt}
      width={mode.width}
      height={mode.height}
      className="h-full w-full object-cover object-center grayscale transition-transform duration-700 group-hover:scale-105 group-hover:grayscale-0"
    />
  )
}

export function HomePage() {
  const { user } = useAuth()
  const { hash } = useLocation()

  useEffect(() => {
    if (hash === '#about') {
      const frame = requestAnimationFrame(() => {
        document.getElementById('about')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      })
      return () => cancelAnimationFrame(frame)
    }
    window.scrollTo(0, 0)
  }, [hash])

  return (
    <div className="bg-zinc-950">
      <CinematicHero />

      <section
        id="criteria"
        className="mx-auto max-w-6xl bg-zinc-950 px-6 pb-24 pt-32 text-white sm:px-10"
      >
        <div className="mb-24 grid grid-cols-1 items-start gap-10 lg:grid-cols-12 lg:gap-6">
          <div className="hidden pt-2 lg:col-span-1 lg:block">
            <span className="landing-vert font-body text-sm uppercase tracking-widest text-white/30">
              01
            </span>
          </div>
          <div className="lg:col-span-5">
            <p className="mb-6 font-body text-sm uppercase tracking-[0.4em] text-white/40">
              Scoring
            </p>
            <h2
              className="mb-8 font-cinematic font-normal leading-tight text-white"
              style={{ fontSize: 'clamp(2rem, 4vw, 3.5rem)' }}
            >
              Five
              <br />
              <em className="italic text-white/60">Criteria</em>
            </h2>
            <p className="max-w-sm font-body text-base font-light leading-relaxed text-white/50">
              An ordinary camera, 21 hand landmarks, and the same five checks a teacher
              watches for — scored good, warning, or critical on every frame.
            </p>
          </div>
          <div className="lg:col-span-6">
            <div>
              {criteria.map((item) => (
                <Link
                  key={item.key}
                  to="/signup"
                  className="group flex cursor-pointer items-center gap-6 border-b border-transparent px-0 py-5 transition-colors duration-300 hover:border-white/25"
                >
                  <span className="w-12 flex-shrink-0 font-body text-sm text-white/30 transition-colors group-hover:text-white/50">
                    {item.n}
                  </span>
                  <div className="flex-1">
                    <p className="font-cinematic text-lg text-white transition-colors group-hover:text-white">
                      {CRITERION_LABELS[item.key]}
                    </p>
                    <p className="mt-0.5 font-body text-sm text-white/40 transition-colors group-hover:text-white/55">
                      {item.body}
                    </p>
                  </div>
                  <span className="text-sm text-white/20 transition-colors group-hover:text-white/70">
                    →
                  </span>
                </Link>
              ))}
            </div>
          </div>
        </div>

        <div className="mb-24 flex items-center gap-8">
          <div className="h-px flex-1 bg-white/10" />
          <blockquote
            className="max-w-md text-center font-cinematic text-white/50 italic"
            style={{ fontSize: '1.25rem', lineHeight: 1.7 }}
          >
            Technique drifts in the hours nobody is watching.
          </blockquote>
          <div className="h-px flex-1 bg-white/10" />
        </div>
      </section>

      <section id="start" className="border-t border-white/10 bg-zinc-950 px-6 py-24 sm:px-10">
        <div className="mx-auto max-w-4xl">
          <h2
            className="mb-16 font-cinematic font-normal leading-tight text-white sm:mb-20"
            style={{ fontSize: 'clamp(2rem, 4vw, 3rem)' }}
          >
            See how it works
          </h2>
          <p className="-mt-10 mb-16 font-body text-base font-light text-white/50 sm:-mt-12 sm:mb-20">
            New here?{' '}
            <Link to="/demo" className="text-white underline-offset-4 hover:underline">
              Try the guided demo exercise
            </Link>{' '}
            — no account needed.
          </p>
          <div className="flex flex-col gap-20 sm:gap-24">
          {modes.map((mode) => (
            <article key={mode.to} className="group flex flex-col gap-5">
              <div
                className="w-full overflow-hidden rounded-lg bg-zinc-900"
                style={{
                  aspectRatio: '16 / 10',
                  minHeight: 'clamp(14rem, 52vw, 22rem)',
                }}
              >
                <ModeMedia mode={mode} />
              </div>
              <Link
                to={
                  user
                    ? mode.to
                    : `/signup?next=${encodeURIComponent(mode.to)}`
                }
                className="block"
              >
                <p className="mb-1 font-cinematic text-lg text-white">{mode.title}</p>
                <p className="font-body text-sm text-white/40">{mode.meta}</p>
              </Link>
            </article>
          ))}
          </div>
        </div>
      </section>

      <section
        id="about"
        className="scroll-mt-28 border-t border-white/10 bg-zinc-950 px-6 py-24 sm:px-10"
      >
        <div className="mx-auto grid max-w-6xl gap-10 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <p className="mb-6 font-body text-sm uppercase tracking-[0.4em] text-white/40">
              About
            </p>
            <h2
              className="font-cinematic font-normal leading-tight text-white"
              style={{ fontSize: 'clamp(2rem, 4vw, 3.5rem)' }}
            >
              Between
              <br />
              <em className="italic text-white/60">lessons</em>
            </h2>
          </div>
          <div className="max-w-xl lg:col-span-7">
            <div className="space-y-4 font-body text-base font-light leading-relaxed text-white/50">
              <p>
                Technique Titan started from a gap every serious pianist knows: most practice
                hours are alone, and posture only gets corrected once a week — if there is a
                teacher at all.
              </p>
              <p>
                A wrist that stays level, fingers that hold a natural curve, a thumb that rests
                on its side. Those habits decide speed, tone, and comfort, and they drift
                quietly. This is a second pair of eyes: an ordinary camera, five posture
                checks, and the one coaching note that matters right now.
              </p>
            </div>
            <Link
              to="/about"
              className="mt-8 inline-block font-body text-sm uppercase tracking-widest text-white/60 transition-colors hover:text-white"
            >
              Read the full story
            </Link>
          </div>
        </div>
      </section>

      <CinematicFooter onLanding />
    </div>
  )
}

import { useEffect, useState } from 'react'

// The opening animation: the logo's five bands sweep in, then the network, the wordmark and the tagline.
// It plays once per visit (per browser tab), lasts about 2 seconds, and any click or key skips it. People who
// have asked their device for less motion never see it.

const SEEN_KEY = 'strata-intro-seen'
const DURATION_MS = 2300

function shouldPlay(): boolean {
  try {
    if (sessionStorage.getItem(SEEN_KEY)) return false
  } catch {
    return false
  }
  return !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
}

const BANDS = [
  {
    d: 'M 45 76 C 115 106, 215 20, 330 66 L 330 100 C 215 56, 115 142, 45 108 Z',
    stops: ['#10B981', '#34D399', '#059669'],
  },
  {
    d: 'M 45 116 C 115 146, 215 60, 330 106 L 330 140 C 215 96, 115 182, 45 148 Z',
    stops: ['#0F766E', '#14B8A6', '#115E59'],
  },
  {
    d: 'M 45 156 C 115 186, 215 100, 330 146 L 330 180 C 215 136, 115 222, 45 188 Z',
    stops: ['#1D4ED8', '#0EA5E9', '#2563EB'],
  },
  {
    d: 'M 45 196 C 115 226, 215 140, 330 186 L 330 220 C 215 176, 115 262, 45 228 Z',
    stops: ['#4338CA', '#6366F1', '#4F46E5'],
  },
  {
    d: 'M 45 236 C 115 266, 215 180, 330 226 L 330 260 C 215 216, 115 302, 45 268 Z',
    stops: ['#7E22CE', '#C084FC', '#9333EA'],
  },
]
const LINES = [
  [158, 112, 222, 95],
  [222, 95, 262, 128],
  [262, 128, 196, 152],
  [196, 152, 124, 198],
  [124, 198, 178, 214],
  [178, 214, 245, 192],
  [178, 214, 218, 246],
]
const NODES = [
  [158, 112, 3.2, '#A7F3D0'],
  [222, 95, 3.8, '#FFFFFF'],
  [262, 128, 4.2, '#7DD3FC'],
  [196, 152, 3.4, '#E0F2FE'],
  [124, 198, 4, '#C4B5FD'],
  [178, 214, 3.4, '#FFFFFF'],
  [245, 192, 3.6, '#DDD6FE'],
  [218, 246, 4, '#F0ABFC'],
] as const

export function Intro() {
  const [playing, setPlaying] = useState(shouldPlay)

  useEffect(() => {
    if (!playing) return
    try {
      sessionStorage.setItem(SEEN_KEY, '1')
    } catch {
      // storage refused: it may play again on the next visit, which is harmless
    }
    const finish = () => setPlaying(false)
    const timer = window.setTimeout(finish, DURATION_MS)
    window.addEventListener('keydown', finish, { once: true })
    return () => {
      window.clearTimeout(timer)
      window.removeEventListener('keydown', finish)
    }
  }, [playing])

  if (!playing) return null
  return (
    <button
      type="button"
      onClick={() => setPlaying(false)}
      aria-label="Opening animation. Select to skip."
      className="intro fixed inset-0 z-50 flex cursor-pointer flex-wrap items-center justify-center gap-10 border-0 p-6 text-[#F3F4F6]"
      style={{ background: '#0E1013' }}
    >
      <svg width="230" height="202" viewBox="36 14 318 280" fill="none" aria-hidden="true">
        <defs>
          {BANDS.map((b, i) => (
            <linearGradient
              key={i}
              id={`intro-band-${i}`}
              x1="45"
              y1={70 + i * 40}
              x2="330"
              y2={95 + i * 40}
              gradientUnits="userSpaceOnUse"
            >
              <stop offset="0%" stopColor={b.stops[0]} />
              <stop offset="55%" stopColor={b.stops[1]} />
              <stop offset="100%" stopColor={b.stops[2]} />
            </linearGradient>
          ))}
        </defs>
        {BANDS.map((b, i) => (
          <path
            key={i}
            className="intro-band"
            style={{ animationDelay: `${0.05 + i * 0.09}s` }}
            d={b.d}
            fill={`url(#intro-band-${i})`}
          />
        ))}
        <g className="intro-mesh" stroke="#E0F2FE" strokeOpacity="0.45" strokeWidth="1.2">
          {LINES.map(([x1, y1, x2, y2], i) => (
            <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} />
          ))}
        </g>
        <g className="intro-mesh">
          {NODES.map(([cx, cy, r, fill], i) => (
            <circle key={i} cx={cx} cy={cy} r={r} fill={fill} />
          ))}
        </g>
      </svg>
      <span className="flex flex-col items-start gap-2.5 text-left">
        <span className="block overflow-hidden">
          <span className="intro-word block text-[84px] leading-none font-semibold tracking-[-2px]">Strata</span>
        </span>
        <span className="intro-tag block text-sm text-[#CBD5E1] uppercase">AI-powered data science assistant</span>
      </span>
      <span className="absolute inset-x-0 bottom-7 text-center text-[13px] text-[#8B94A3]">
        Select anywhere to skip
      </span>
    </button>
  )
}

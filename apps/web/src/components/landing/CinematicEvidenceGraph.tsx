import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { useEffect, useRef, useState } from 'react'

gsap.registerPlugin(ScrollTrigger)

interface CinematicEvidenceGraphProps {
  supportingCount: number
  onStageChange?: (stage: number) => void
}

function clamp01(value: number): number {
  return Math.max(0, Math.min(1, value))
}

export function CinematicEvidenceGraph({
  supportingCount,
  onStageChange,
}: CinematicEvidenceGraphProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [progress, setProgress] = useState(() =>
    typeof window !== 'undefined' &&
    window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
      ? 1
      : 0,
  )

  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      setProgress(1)
      onStageChange?.(4)
      return
    }

    const ctx = gsap.context(() => {
      ScrollTrigger.create({
        trigger: el,
        start: 'top 82%',
        end: 'center 42%',
        scrub: true,
        onUpdate: (self) => {
          setProgress(self.progress)
          const stage =
            self.progress >= 0.72
              ? 4
              : self.progress >= 0.52
                ? 3
                : self.progress >= 0.3
                  ? 2
                  : self.progress >= 0.08
                    ? 1
                    : 0
          onStageChange?.(stage)
        },
      })
    }, el)

    return () => ctx.revert()
  }, [onStageChange])

  // Reversible stage factors derived strictly from section-local scroll progress
  const s1 = clamp01((progress - 0.04) / 0.22) // p1, p2 + occurrence links
  const s2 = clamp01((progress - 0.24) / 0.2) // shared contact node
  const s3 = clamp01((progress - 0.42) / 0.2) // p3 + birth_date node
  const s4 = clamp01((progress - 0.62) / 0.2) // links to finding + glow
  const s5 = clamp01((progress - 0.78) / 0.18) // unrelated separation tray

  const revealedPosts = Math.min(
    supportingCount,
    (s1 > 0.2 ? 2 : 0) + (s3 > 0.2 ? 1 : 0),
  )

  const dash = (len: number, f: number) => ({
    strokeDasharray: len,
    strokeDashoffset: len * (1 - f),
  })

  return (
    <div
      ref={containerRef}
      data-testid="cinematic-evidence-graph"
      className="orbit-grid-bg overflow-hidden rounded-2xl border border-[#FFF5ED]/12 bg-[#141114]/92 p-4 backdrop-blur-md sm:p-6"
    >
      <svg
        viewBox="0 0 640 280"
        className="h-auto w-full"
        role="img"
        aria-label="Progressive evidence graph connecting Mira's contact clues in posts 1 and 2 with her birth date in post 3"
      >
        <defs>
          <filter id="coralGlow" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="5" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        {/* Stage 1: p1 & p2 -> shared contact */}
        <path
          d="M 150 66 C 230 66, 225 110, 295 110"
          fill="none"
          stroke="#FF845E"
          strokeWidth="2"
          style={dash(180, s1)}
        />
        <path
          d="M 150 140 C 230 140, 225 110, 295 110"
          fill="none"
          stroke="#FF845E"
          strokeWidth="2"
          style={dash(180, s1)}
        />

        {/* Traveling light pulses along contact paths */}
        {s1 > 0.15 && s1 < 0.99 && (
          <>
            <circle cx={150 + 145 * s1} cy={66 + 44 * s1} r="3.5" fill="#FFD3BC" />
            <circle cx={150 + 145 * s1} cy={140 - 30 * s1} r="3.5" fill="#FFD3BC" />
          </>
        )}

        {/* Stage 3: p3 -> birth_date */}
        <path
          d="M 150 214 C 230 214, 225 186, 295 186"
          fill="none"
          stroke="#FFAD8E"
          strokeWidth="2"
          style={dash(180, s3)}
        />

        {/* Stage 4: compatible clues -> finding */}
        <path
          d="M 445 110 C 480 110, 480 148, 515 148"
          fill="none"
          stroke="#FF766F"
          strokeWidth="2.2"
          style={dash(110, s4)}
        />
        <path
          d="M 445 186 C 480 186, 480 148, 515 148"
          fill="none"
          stroke="#FF766F"
          strokeWidth="2.2"
          style={dash(110, s4)}
        />

        {/* Posts 1 & 2 */}
        <g style={{ opacity: 0.2 + 0.8 * s1, transition: 'opacity 120ms linear' }}>
          <rect x="20" y="42" width="130" height="48" rx="10" fill="#191719" stroke="#FF845E" strokeOpacity={0.35 + 0.45 * s1} />
          <text x="36" y="64" fill="#FFF5ED" fontSize="12" fontFamily="DM Mono, monospace">Post 1</text>
          <text x="36" y="80" fill="#C7BAB5" fontSize="11" fontFamily="Manrope, sans-serif">Contact card</text>

          <rect x="20" y="116" width="130" height="48" rx="10" fill="#191719" stroke="#FF845E" strokeOpacity={0.35 + 0.45 * s1} />
          <text x="36" y="138" fill="#FFF5ED" fontSize="12" fontFamily="DM Mono, monospace">Post 2</text>
          <text x="36" y="154" fill="#C7BAB5" fontSize="11" fontFamily="Manrope, sans-serif">Club poster</text>
        </g>

        {/* Post 3 */}
        <g style={{ opacity: 0.15 + 0.85 * s3, transition: 'opacity 120ms linear' }}>
          <rect x="20" y="190" width="130" height="48" rx="10" fill="#191719" stroke="#FFAD8E" strokeOpacity={0.3 + 0.5 * s3} />
          <text x="36" y="212" fill="#FFF5ED" fontSize="12" fontFamily="DM Mono, monospace">Post 3</text>
          <text x="36" y="228" fill="#C7BAB5" fontSize="11" fontFamily="Manrope, sans-serif">Birthday caption</text>
        </g>

        {/* Shared contact clue (single node backed by 2 occurrences) */}
        <g style={{ opacity: 0.12 + 0.88 * s2, transition: 'opacity 120ms linear' }}>
          <rect
            x="295"
            y="86"
            width="150"
            height="48"
            rx="24"
            fill="#211D1E"
            stroke="#FF845E"
            strokeWidth={1.2 + s2 * 0.8}
          />
          <text x="370" y="108" textAnchor="middle" fill="#FFD3BC" fontSize="11" fontFamily="DM Mono, monospace">contact (2 posts)</text>
          <text x="370" y="123" textAnchor="middle" fill="#C7BAB5" fontSize="11" fontFamily="Manrope, sans-serif">mira@example.invalid</text>
        </g>

        {/* Birth date clue */}
        <g style={{ opacity: 0.12 + 0.88 * s3, transition: 'opacity 120ms linear' }}>
          <rect
            x="295"
            y="162"
            width="150"
            height="48"
            rx="24"
            fill="#211D1E"
            stroke="#FFAD8E"
            strokeWidth={1.2 + s3 * 0.5}
          />
          <text x="370" y="184" textAnchor="middle" fill="#FFD3BC" fontSize="11" fontFamily="DM Mono, monospace">birth_date</text>
          <text x="370" y="199" textAnchor="middle" fill="#C7BAB5" fontSize="11" fontFamily="Manrope, sans-serif">2001-05-16 (self)</text>
        </g>

        {/* Finding node */}
        <g
          style={{ opacity: 0.1 + 0.9 * s4, transition: 'opacity 160ms linear' }}
          filter={s4 > 0.7 ? 'url(#coralGlow)' : undefined}
        >
          <rect
            x="515"
            y="114"
            width="110"
            height="68"
            rx="12"
            fill="#2B191B"
            stroke="#FF766F"
            strokeWidth={1 + s4 * 0.8}
          />
          <text x="570" y="143" textAnchor="middle" fill="#FF9B96" fontSize="10" fontFamily="DM Mono, monospace">SEV 4 / 5</text>
          <text x="570" y="162" textAnchor="middle" fill="#FFF5ED" fontSize="12" fontWeight="600" fontFamily="Syne, sans-serif">Impersonation</text>
        </g>
      </svg>

      {/* Stage 5: Unrelated evidence separation tray */}
      <div
        data-testid="unrelated-tray"
        style={{
          opacity: 0.25 + 0.75 * s5,
          transform: `translateY(${(1 - s5) * 10}px)`,
        }}
        className="mt-4 flex flex-col gap-3 border-t border-[#FFF5ED]/10 pt-4 sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="grid flex-1 gap-2.5 sm:grid-cols-2">
          <div className="rounded-xl border border-dashed border-[#FFF5ED]/14 bg-[#191719]/65 px-3.5 py-2.5">
            <p className="font-mono-tech text-[10px] uppercase tracking-[0.06em] text-[#C7BAB5]">
              Post 4 &middot; Different subject
            </p>
            <p className="mt-0.5 text-[11px] text-[#A99C98]">
              Not part of this finding.
            </p>
          </div>
          <div className="rounded-xl border border-dashed border-[#FFF5ED]/14 bg-[#191719]/65 px-3.5 py-2.5">
            <p className="font-mono-tech text-[10px] uppercase tracking-[0.06em] text-[#C7BAB5]">
              Post 5 &middot; No validated clues
            </p>
            <p className="mt-0.5 text-[11px] text-[#A99C98]">
              Not part of this finding.
            </p>
          </div>
        </div>
        <div className="shrink-0 font-mono-tech text-[11px] text-[#FFAD8E] sm:text-right">
          <span data-testid="supporting-count">{revealedPosts}</span> / {supportingCount} supporting posts revealed
        </div>
      </div>
    </div>
  )
}

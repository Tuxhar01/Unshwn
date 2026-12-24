import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { useEffect, useRef } from 'react'

gsap.registerPlugin(ScrollTrigger)

const STAGES = [
  {
    index: '01',
    title: 'MULTIMODAL EXTRACTION',
    role: 'Untrusted proposals only',
    detail:
      'In private development, a vision model proposes candidate clues from cleaned images, local OCR and captions. It never assigns IDs, severity or verdicts.',
  },
  {
    index: '02',
    title: 'EVIDENCE VALIDATION',
    role: 'Source-grounded Python checks',
    detail:
      'Every clue must match a verified OCR bounding box or exact Unicode caption span. Unverified claims, ambiguous dates and broken references fail closed.',
  },
  {
    index: '03',
    title: 'CONTEXTUAL REASONING',
    role: 'Deterministic rule engine',
    detail:
      'Compatible subjects, times and places combine across posts to surface cumulative risks. Missing required context produces questions instead of guesses.',
  },
  {
    index: '04',
    title: 'MINIMUM-COST INTERVENTION',
    role: 'Content-loss optimizer',
    detail:
      'Evaluates compatible blur, crop, caption-edit and post-removal subsets to find the lowest-cost plan that breaks every severity 4–5 support path.',
  },
  {
    index: '05',
    title: 'CONTENT RE-ANALYSIS',
    role: 'Independent verification',
    detail:
      'Real edits are applied to copies and re-extracted from scratch. Only a completed second pass without residual paths can verify a fix.',
  },
]

export function TechnologySection() {
  const sectionRef = useRef<HTMLElement>(null)

  useEffect(() => {
    const root = sectionRef.current
    if (!root) return
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return

    const ctx = gsap.context(() => {
      gsap.fromTo(
        '[data-tech-line]',
        { scaleY: 0 },
        {
          scaleY: 1,
          ease: 'none',
          transformOrigin: 'top center',
          scrollTrigger: {
            trigger: '[data-tech-list]',
            start: 'top 78%',
            end: 'bottom 60%',
            scrub: true,
          },
        },
      )

      gsap.utils.toArray<HTMLElement>('[data-tech-stage]').forEach((stage) => {
        gsap.fromTo(
          stage,
          { opacity: 0.32, x: 18 },
          {
            opacity: 1,
            x: 0,
            ease: 'power2.out',
            scrollTrigger: {
              trigger: stage,
              start: 'top 84%',
              end: 'top 56%',
              scrub: true,
            },
          },
        )
      })
    }, root)

    return () => ctx.revert()
  }, [])

  return (
    <section
      ref={sectionRef}
      id="technology"
      className="relative border-t border-[#FFF5ED]/10 bg-[#0B090B] py-24 sm:py-32"
    >
      <div className="mx-auto max-w-[1280px] px-5 sm:px-8 lg:px-12">
        <div className="grid gap-12 lg:grid-cols-12 lg:gap-16">
          <div className="lg:sticky lg:top-28 lg:col-span-5 lg:self-start">
            <p className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#FFAD8E]">
              Architecture
            </p>
            <h2 className="orbit-section-title mt-4 text-[#FFF5ED]">
              AI proposes.
              <br />
              <span className="text-[#C7BAB5]">Rules decide.</span>
            </h2>
            <p className="mt-6 max-w-md text-[16px] leading-[1.65] text-[#C7BAB5]">
              Unshwn separates probabilistic clue extraction from deterministic
              privacy decisions. Every finding stays traceable to an exact quote
              or image region.
            </p>
            <div className="mt-8 border-l border-[#FF845E]/40 pl-4 text-sm leading-relaxed text-[#A99C98]">
              The public demo uses saved fictional evidence and live
              deterministic analysis. No personal uploads or live AI model calls
              are enabled.
            </div>
          </div>

          <div data-tech-list className="relative pl-6 lg:col-span-7">
            <div
              aria-hidden="true"
              className="absolute bottom-6 left-[7px] top-6 w-px bg-[#FFF5ED]/10"
            />
            <div
              data-tech-line
              aria-hidden="true"
              className="absolute bottom-6 left-[7px] top-6 w-[2px] bg-gradient-to-b from-[#FFAD8E] via-[#FF845E] to-[#B64D30]"
            />

            <ol className="divide-y divide-[#FFF5ED]/10 border-y border-[#FFF5ED]/10">
              {STAGES.map((stage) => (
                <li
                  key={stage.title}
                  data-tech-stage
                  className="relative py-7"
                >
                  <span
                    aria-hidden="true"
                    className="absolute -left-[22px] top-[34px] h-2.5 w-2.5 rounded-full border border-[#FF845E] bg-[#100E10]"
                  />
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-baseline sm:justify-between">
                    <div className="flex items-baseline gap-4">
                      <span className="font-mono-tech text-xs text-[#FF845E]">
                        {stage.index}
                      </span>
                      <h3 className="font-mono-tech text-sm font-medium tracking-[0.06em] text-[#FFF5ED]">
                        {stage.title}
                      </h3>
                    </div>
                    <span className="font-mono-tech text-[11px] uppercase tracking-[0.08em] text-[#A99C98]">
                      {stage.role}
                    </span>
                  </div>
                  <p className="mt-2.5 max-w-xl pl-8 text-sm leading-relaxed text-[#C7BAB5]">
                    {stage.detail}
                  </p>
                </li>
              ))}
            </ol>
          </div>
        </div>
      </div>
    </section>
  )
}

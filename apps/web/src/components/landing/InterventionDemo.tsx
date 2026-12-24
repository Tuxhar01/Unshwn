import type { FixPlan } from '@unshwn/contracts'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { useEffect, useRef, useState } from 'react'
import { getPostImageUrl, type DemoManifest } from '../../lib/demoAssets'
import { boxToPercentStyle } from '../../lib/evidence'
import { StatusPill } from '../ui/Primitives'

gsap.registerPlugin(ScrollTrigger)

interface InterventionDemoProps {
  fixPlan: FixPlan | null
  manifest: DemoManifest | null
}

type Stage = 0 | 1 | 2

export function InterventionDemo({ fixPlan, manifest }: InterventionDemoProps) {
  const rootRef = useRef<HTMLDivElement>(null)
  const [stage, setStage] = useState<Stage>(() =>
    typeof window !== 'undefined' &&
    window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
      ? 2
      : 0,
  )
  const [manualOverride, setManualOverride] = useState(false)

  useEffect(() => {
    const el = rootRef.current
    if (!el || manualOverride) return
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      setStage(2)
      return
    }

    const ctx = gsap.context(() => {
      ScrollTrigger.create({
        trigger: el,
        start: 'top 76%',
        end: 'bottom 58%',
        scrub: true,
        onUpdate: (self) => {
          const next: Stage =
            self.progress >= 0.62 ? 2 : self.progress >= 0.28 ? 1 : 0
          setStage(next)
        },
      })
    }, el)

    return () => ctx.revert()
  }, [manualOverride])

  const actions = (fixPlan?.actions ?? []).slice(0, 2)
  const appliedCount = Math.min(stage, actions.length)
  const currentCost = actions
    .slice(0, appliedCount)
    .reduce((sum, a) => sum + a.cost, 0)
  const p1Broken = stage >= 1
  const p2Broken = stage >= 2

  const pickStage = (next: Stage) => {
    setManualOverride(true)
    setStage(next)
  }

  return (
    <div ref={rootRef} className="space-y-5">
      {/* Compact keyboard-accessible stage selector */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          role="group"
          aria-label="Preview intervention stage"
          className="inline-flex rounded-full border border-[#FFF5ED]/12 bg-[#191719] p-1"
        >
          {(
            [
              [0, 'Original'],
              [1, 'First blur'],
              [2, 'Both blurs'],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              type="button"
              aria-pressed={stage === value}
              onClick={() => pickStage(value)}
              className={`rounded-full px-3 py-1 font-mono-tech text-[11px] transition-colors cursor-pointer ${
                stage === value
                  ? 'bg-[#FF845E] text-[#100E10] font-medium'
                  : 'text-[#C7BAB5] hover:text-[#FFF5ED]'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-3 font-mono-tech text-xs">
          <span className="text-[#C7BAB5]" data-testid="intervention-actions">
            Actions: <strong className="text-[#FFF5ED]">{appliedCount}</strong>
          </span>
          <span className="text-[#C7BAB5]" data-testid="intervention-cost">
            Cost: <strong className="text-[#FFAD8E]">{currentCost}</strong>
          </span>
        </div>
      </div>

      {/* Preview cards */}
      <div className="grid gap-5 sm:grid-cols-2">
        {actions.map((action, idx) => {
          const imgUrl = manifest ? getPostImageUrl(manifest, action.post_id) : null
          const boxStyle = action.box ? boxToPercentStyle(action.box) : null
          const active = idx < stage
          return (
            <div
              key={action.id}
              className={`overflow-hidden rounded-2xl border bg-[#191719] transition-colors duration-300 ${
                active ? 'border-[#FF845E]/55' : 'border-[#FFF5ED]/12'
              }`}
            >
              <div className="relative overflow-hidden bg-[#0B090B]">
                {imgUrl && (
                  <img
                    src={imgUrl}
                    alt={`Simulated preview for ${action.post_id}`}
                    className="block h-auto w-full object-contain"
                    loading="lazy"
                  />
                )}
                {boxStyle && (
                  <div
                    style={{
                      ...boxStyle,
                      opacity: active ? 1 : 0,
                      backdropFilter: active ? 'blur(18px)' : 'blur(0px)',
                    }}
                    className="pointer-events-none absolute rounded-sm border border-[#FF845E]/90 bg-[#100E10]/70 transition-[opacity,backdrop-filter] duration-300"
                    aria-hidden="true"
                  />
                )}
                <span className="absolute right-2.5 top-2.5 rounded-full border border-[#E9B779]/40 bg-[#100E10]/85 px-2.5 py-0.5 font-mono-tech text-[10px] uppercase tracking-[0.06em] text-[#E9B779]">
                  {active ? 'Simulated blur' : 'Original'}
                </span>
              </div>
              <div className="flex items-center justify-between px-4 py-3 text-xs">
                <span className="font-mono-tech uppercase text-[#FFF5ED]">
                  {action.kind} &middot; {action.post_id}
                </span>
                <span className="font-mono-tech text-[#A99C98]">
                  cost {action.cost}
                </span>
              </div>
            </div>
          )
        })}
        {!fixPlan && (
          <div className="col-span-2 rounded-2xl border border-[#FFF5ED]/10 bg-[#191719] p-8 text-sm text-[#A99C98]">
            Start the local API to preview the live server-generated fix plan.
          </div>
        )}
      </div>

      {/* Synchronized support-path state */}
      <div className="rounded-xl border border-[#FFF5ED]/10 bg-[#141114] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2 font-mono-tech text-[11px]">
            <span
              className={`rounded-full border px-2.5 py-0.5 ${
                p1Broken
                  ? 'border-[#FFF5ED]/12 text-[#A99C98] line-through'
                  : 'border-[#FF845E]/50 text-[#FFD3BC]'
              }`}
            >
              p1 → contact
            </span>
            <span
              className={`rounded-full border px-2.5 py-0.5 ${
                p2Broken
                  ? 'border-[#FFF5ED]/12 text-[#A99C98] line-through'
                  : 'border-[#FF845E]/50 text-[#FFD3BC]'
              }`}
            >
              p2 → contact
            </span>
            <span className="rounded-full border border-[#FFF5ED]/14 px-2.5 py-0.5 text-[#C7BAB5]">
              p3 → birth_date
            </span>
          </div>

          <StatusPill tone={stage >= 2 ? 'positive' : 'risk'}>
            {stage === 0
              ? 'Finding active'
              : stage === 1
                ? 'Still active · 1 occurrence left'
                : 'Support paths broken (simulated)'}
          </StatusPill>
        </div>
        <p className="mt-2.5 text-xs text-[#A99C98]">
          {stage === 0 &&
            'Both contact occurrences support the same identity finding.'}
          {stage === 1 &&
            'One contact occurrence remains on the Campus Club poster (p2), so the finding stays active.'}
          {stage === 2 &&
            `Exact minimum · ${appliedCount} actions · Relative cost ${currentCost}. Not independently verified.`}
        </p>
      </div>
    </div>
  )
}

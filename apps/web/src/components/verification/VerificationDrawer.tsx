import { CheckCircle2, Info } from 'lucide-react'
import type { HistoricalVerificationBundle } from '../../lib/demoAssets'
import { sliceCaptionSpan } from '../../lib/evidence'
import { NoticeBanner, StatusPill } from '../ui/Primitives'

interface VerificationViewProps {
  bundle: HistoricalVerificationBundle | null
  error: string | null
}

export function VerificationView({ bundle, error }: VerificationViewProps) {
  if (error) {
    return (
      <NoticeBanner tone="risk" title="Historical verification unavailable">
        {error}
      </NoticeBanner>
    )
  }

  if (!bundle) {
    return (
      <p className="text-sm text-[#A99C98]">
        Loading validated historical verification record…
      </p>
    )
  }

  const { verification } = bundle
  const action = verification.fix.actions[0]
  const beforePost = action
    ? verification.before.posts.find((p) => p.id === action.post_id)
    : undefined
  const afterPost = action
    ? verification.after.posts.find((p) => p.id === action.post_id)
    : undefined
  const captionSlices =
    beforePost && action?.span
      ? sliceCaptionSpan(beforePost.caption, action.span)
      : null

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill tone="positive">
          <CheckCircle2 className="h-3 w-3" />
          {bundle.label}
        </StatusPill>
        <StatusPill tone="neutral">Provider: {bundle.provider}</StatusPill>
        <StatusPill tone="neutral">Date: {bundle.analysis_date}</StatusPill>
      </div>

      <NoticeBanner tone="neutral" title="Different intervention from current simulation">
        <p>{bundle.binding_note}</p>
        <p className="mt-1.5 text-[#A99C98]">
          The current optimizer recommends blurring <code>p1</code> and{' '}
          <code>p2</code> (cost 2, simulated). This immutable historical Gemini
          run verified a <strong>caption edit on p3 (cost 3)</strong>. They are
          never merged.
        </p>
      </NoticeBanner>

      {/* Before / After findings */}
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-xl border border-[#FF766F]/30 bg-[#FF766F]/8 p-4">
          <p className="font-mono-tech text-[10px] uppercase tracking-[0.08em] text-[#FF9B96]">
            Before edit (saved pass 1)
          </p>
          <p className="mt-1.5 font-display text-lg font-semibold text-[#FFF5ED]">
            {verification.before.exposure_level}
          </p>
          <p className="mt-1 text-xs text-[#C7BAB5]">
            {verification.before.inferences.length} finding(s):{' '}
            {verification.before.inferences
              .map((i) => i.category.replaceAll('_', ' '))
              .join(', ')}
          </p>
        </div>
        <div className="rounded-xl border border-[#9FCAB1]/30 bg-[#9FCAB1]/8 p-4">
          <p className="font-mono-tech text-[10px] uppercase tracking-[0.08em] text-[#9FCAB1]">
            After fresh re-analysis (saved pass 2)
          </p>
          <p className="mt-1.5 font-display text-lg font-semibold text-[#FFF5ED]">
            {verification.after.exposure_level === 'no_rules_triggered'
              ? 'No rules triggered'
              : verification.after.exposure_level}
          </p>
          <p className="mt-1 text-xs text-[#C7BAB5]">
            {verification.fix.inferences_removed.length} removed &middot;{' '}
            {verification.after.inferences.length} remaining
          </p>
        </div>
      </div>

      {/* Exact caption diff */}
      {action && beforePost && afterPost && (
        <div className="space-y-3 rounded-xl border border-[#FFF5ED]/10 bg-[#191719] p-4">
          <div className="flex items-center justify-between font-mono-tech text-[11px] uppercase tracking-[0.06em] text-[#A99C98]">
            <span>
              {action.kind.replaceAll('_', ' ')} &middot; {action.post_id}
            </span>
            <span>cost {action.cost}</span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <p className="mb-1.5 font-mono-tech text-[10px] uppercase text-[#A99C98]">
                Original caption
              </p>
              <p className="rounded-lg border border-[#FFF5ED]/8 bg-[#0B090B] p-3 text-xs leading-relaxed text-[#C7BAB5]">
                {captionSlices ? (
                  <>
                    {captionSlices.before}
                    <del className="rounded bg-[#FF766F]/20 px-0.5 text-[#FFB3AF]">
                      {captionSlices.match}
                    </del>
                    {captionSlices.after}
                  </>
                ) : (
                  beforePost.caption
                )}
              </p>
            </div>
            <div>
              <p className="mb-1.5 font-mono-tech text-[10px] uppercase text-[#9FCAB1]">
                Edited caption
              </p>
              <p className="rounded-lg border border-[#9FCAB1]/20 bg-[#0B090B] p-3 text-xs leading-relaxed text-[#FFF5ED]">
                {afterPost.caption}
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Provenance & limits */}
      <div className="space-y-2 rounded-xl border border-[#FFF5ED]/10 bg-[#141114] p-4 text-xs text-[#A99C98]">
        <p className="inline-flex items-center gap-1.5 font-mono-tech text-[11px] uppercase tracking-[0.06em] text-[#C7BAB5]">
          <Info className="h-3.5 w-3.5 text-[#FFAD8E]" />
          Provenance &amp; recorded limits
        </p>
        <p className="break-all font-mono-tech text-[10px]">
          Receipt: {bundle.receipt}
        </p>
        <p>{bundle.model_note}</p>
        <p>
          Mode: <code>{bundle.mode}</code> &middot; Request trace recorded:{' '}
          <code>{String(bundle.request_trace_recorded)}</code> &middot; This is
          an immutable saved replay, not a live model call.
        </p>
      </div>
    </div>
  )
}

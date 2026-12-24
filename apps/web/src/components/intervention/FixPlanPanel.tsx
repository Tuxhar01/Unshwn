import type { FixPlan, RecomputeResult } from '@unshwn/contracts'
import { CheckCircle2, Loader2, RotateCcw, ShieldAlert } from 'lucide-react'
import type { VerifyInvestigationResponse } from '../../lib/api'
import { getPostImageUrl, type DemoManifest } from '../../lib/demoAssets'
import { boxToPercentStyle } from '../../lib/evidence'
import { Button, NoticeBanner, StatusPill } from '../ui/Primitives'

interface FixPlanPanelProps {
  plan: FixPlan
  before: RecomputeResult
  manifest: DemoManifest | null
  onReset: () => void
  onVerifyFix?: () => void
  verifying?: boolean
  verification?: VerifyInvestigationResponse | null
  verifyError?: string | null
}

export function FixPlanPanel({
  plan,
  before,
  manifest,
  onReset,
  onVerifyFix,
  verifying = false,
  verification = null,
  verifyError = null,
}: FixPlanPanelProps) {
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill tone="warning">Simulated &middot; verified: false</StatusPill>
        <StatusPill tone="neutral">
          {plan.approximate ? 'Approximate' : 'Exact minimum'}
        </StatusPill>
        <StatusPill tone="copper">Total cost {plan.total_cost}</StatusPill>
      </div>

      <NoticeBanner
        tone="warning"
        title="Simulation only — not verified"
      >
        Cost represents relative content loss (blur 1, crop 2, caption edit 3,
        remove post 10). Preview overlays below illustrate target regions
        without exporting or re-extracting edited pixels.
      </NoticeBanner>

      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-xl border border-[#FFF5ED]/10 bg-[#191719] p-3.5">
          <p className="font-mono-tech text-[10px] uppercase tracking-[0.08em] text-[#A99C98]">
            Before
          </p>
          <p className="mt-1 font-display text-lg font-semibold text-[#FF9B96]">
            {before.exposure_level === 'no_rules_triggered'
              ? 'No rules triggered'
              : before.exposure_level ?? 'Incomplete'}
          </p>
          <p className="mt-1 text-xs text-[#C7BAB5]">
            {before.inferences.length} active{' '}
            {before.inferences.length === 1 ? 'finding' : 'findings'}
          </p>
        </div>
        <div className="rounded-xl border border-[#9FCAB1]/30 bg-[#9FCAB1]/8 p-3.5">
          <p className="font-mono-tech text-[10px] uppercase tracking-[0.08em] text-[#9FCAB1]">
            Simulated after
          </p>
          <p className="mt-1 font-display text-lg font-semibold text-[#FFF5ED]">
            {plan.after.exposure_level === 'no_rules_triggered'
              ? 'No rules triggered'
              : plan.after.exposure_level ?? 'Incomplete'}
          </p>
          <p className="mt-1 text-xs text-[#C7BAB5]">
            {plan.inferences_removed.length} removed &middot;{' '}
            {plan.unresolved_inference_ids.length} unresolved
          </p>
        </div>
      </div>

      <div className="space-y-3">
        <p className="font-mono-tech text-[11px] uppercase tracking-[0.08em] text-[#A99C98]">
          Recommended actions ({plan.actions.length})
        </p>
        {plan.actions.map((action) => {
          const modifiedImg =
            verification?.modified_images_base64?.[action.post_id] ?? null
          const imgUrl = manifest ? getPostImageUrl(manifest, action.post_id) : null
          const boxStyle = action.box ? boxToPercentStyle(action.box) : null
          return (
            <div
              key={action.id}
              className="overflow-hidden rounded-xl border border-[#FFF5ED]/10 bg-[#191719]"
            >
              <div className="flex items-center justify-between border-b border-[#FFF5ED]/8 px-4 py-2.5 text-xs">
                <span className="font-mono-tech uppercase text-[#FFD3BC]">
                  {action.kind.replaceAll('_', ' ')} &middot; {action.post_id}
                </span>
                <span className="font-mono-tech text-[#A99C98]">
                  cost {action.cost}
                  {modifiedImg ? ' · edited pixels' : ''}
                </span>
              </div>
              {modifiedImg ? (
                <div className="relative bg-[#0B090B]">
                  <img
                    src={modifiedImg}
                    alt={`Modified ${action.kind} output for ${action.post_id}`}
                    className="block h-auto w-full"
                  />
                </div>
              ) : (
                imgUrl &&
                boxStyle && (
                  <div className="relative bg-[#0B090B]">
                    <img
                      src={imgUrl}
                      alt={`Simulated ${action.kind} preview for ${action.post_id}`}
                      className="block h-auto w-full"
                    />
                    <div
                      style={boxStyle}
                      className="pointer-events-none absolute rounded-sm border border-[#FF845E]/90 bg-[#100E10]/72 backdrop-blur-lg"
                    />
                  </div>
                )
              )}
              <p className="px-4 py-3 text-xs leading-relaxed text-[#C7BAB5]">
                {plan.explanations[action.id]}
              </p>
            </div>
          )
        })}
      </div>

      {onVerifyFix && plan.actions.length > 0 && (
        <div className="space-y-3 border-t border-[#FFF5ED]/10 pt-4">
          <Button
            onClick={onVerifyFix}
            disabled={verifying}
            className="w-full"
          >
            {verifying ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Re-extracting modified posts…
              </>
            ) : (
              'Verify fix (fresh re-analysis)'
            )}
          </Button>
          {verifyError && (
            <NoticeBanner tone="risk" title="Verification request failed">
              {verifyError}
            </NoticeBanner>
          )}
          {verification && (
            <div className="space-y-2.5 rounded-xl border border-[#FFF5ED]/12 bg-[#141114] p-3.5 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <StatusPill
                  tone={
                    verification.status === 'verified'
                      ? 'positive'
                      : verification.status === 'partially_effective'
                        ? 'warning'
                        : 'risk'
                  }
                >
                  {verification.status === 'verified' ? (
                    <CheckCircle2 className="h-3 w-3" />
                  ) : (
                    <ShieldAlert className="h-3 w-3" />
                  )}
                  {verification.status.replaceAll('_', ' ')}
                </StatusPill>
                <span className="font-mono-tech text-[10px] text-[#A99C98]">
                  {verification.provider}/{verification.model} &middot;{' '}
                  {verification.request_count} req &middot;{' '}
                  {verification.duration_ms} ms
                </span>
              </div>
              <p className="text-[#C7BAB5]">
                Before: <strong>{verification.before_exposure ?? 'n/a'}</strong>{' '}
                &rarr; After:{' '}
                <strong>{verification.after_exposure ?? 'inconclusive'}</strong>{' '}
                &middot; Removed:{' '}
                <strong>{verification.removed_finding_ids.length}</strong>{' '}
                &middot; Remaining:{' '}
                <strong>{verification.remaining_finding_ids.length}</strong>{' '}
                &middot; New:{' '}
                <strong>{verification.new_finding_ids.length}</strong>
              </p>
              {verification.error && (
                <p className="text-[#FF9B96]">
                  Safe error: <code>{verification.error}</code>
                </p>
              )}
              {verification.after_findings &&
                verification.after_findings.length > 0 && (
                  <div className="space-y-1 border-t border-[#FFF5ED]/8 pt-2">
                    <p className="font-mono-tech text-[10px] uppercase tracking-[0.06em] text-[#A99C98]">
                      Post-edit findings ({verification.after_findings.length})
                    </p>
                    <ul className="space-y-0.5 text-[#FFD3BC]">
                      {verification.after_findings.map((f) => (
                        <li key={f.id}>
                          {f.category.replaceAll('_', ' ')} (sev {f.severity}
                          , {f.evidence_level})
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              {verification.after_clues &&
                verification.after_clues.length > 0 && (
                  <div className="space-y-1 border-t border-[#FFF5ED]/8 pt-2">
                    <p className="font-mono-tech text-[10px] uppercase tracking-[0.06em] text-[#A99C98]">
                      Post-edit accepted clues ({verification.after_clues.length})
                    </p>
                    <ul className="space-y-0.5 text-[#C7BAB5]">
                      {verification.after_clues.map((c, idx) => (
                        <li key={`${c.type}-${c.value}-${idx}`}>
                          <span className="font-mono-tech text-[#FFF5ED]">
                            {c.value}
                          </span>{' '}
                          ({c.type}, {c.subject}, {c.post_ids.join('/')})
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
            </div>
          )}
        </div>
      )}

      <Button variant="secondary" onClick={onReset} className="w-full">
        <RotateCcw className="h-3.5 w-3.5" />
        Return to original scenario
      </Button>
    </div>
  )
}

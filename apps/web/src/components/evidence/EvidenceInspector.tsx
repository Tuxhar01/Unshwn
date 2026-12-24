import type { RecomputeResult } from '@unshwn/contracts'
import {
  AlertTriangle,
  Eye,
  EyeOff,
  Maximize2,
  RotateCcw,
  Sparkles,
} from 'lucide-react'
import { useState } from 'react'
import { getPostImageUrl, type DemoManifest } from '../../lib/demoAssets'
import {
  boxToPercentStyle,
  sliceCaptionSpan,
  type GraphNode,
} from '../../lib/evidence'
import type { ScenarioSelection } from '../../lib/scenario'
import { Drawer } from '../ui/Overlay'
import { Button, StatusPill } from '../ui/Primitives'

interface EvidenceInspectorProps {
  result: RecomputeResult
  manifest: DemoManifest | null
  selection: ScenarioSelection
  selectedNode: GraphNode | null
  onToggleClue: (clueId: string) => void
  onToggleOccurrence: (occurrenceId: string) => void
  onTogglePost: (postId: string) => void
  onRequestFix: () => void
  fixing: boolean
}

function exposureTone(level: RecomputeResult['exposure_level']) {
  if (level === 'high') return 'risk'
  if (level === 'medium') return 'warning'
  if (level === 'low') return 'copper'
  if (level === 'no_rules_triggered') return 'positive'
  return 'neutral'
}

function exposureLabel(level: RecomputeResult['exposure_level']) {
  if (level === 'no_rules_triggered') return 'No rules triggered'
  if (level === null) return 'Incomplete'
  return `${level} exposure`
}

export function EvidenceInspector({
  result,
  manifest,
  selection,
  selectedNode,
  onToggleClue,
  onToggleOccurrence,
  onTogglePost,
  onRequestFix,
  fixing,
}: EvidenceInspectorProps) {
  const [enlarged, setEnlarged] = useState<{
    url: string
    alt: string
    boxStyle: ReturnType<typeof boxToPercentStyle> | null
  } | null>(null)

  const renderOverview = () => (
    <div className="space-y-5">
      <div>
        <StatusPill tone={exposureTone(result.exposure_level)}>
          {exposureLabel(result.exposure_level)}
        </StatusPill>
        <h3 className="mt-3 font-display text-xl font-bold text-[#FFF5ED]">
          {result.inferences.length > 0
            ? `${result.inferences.length} active finding${result.inferences.length === 1 ? '' : 's'}`
            : 'No rules triggered'}
        </h3>
        <p className="mt-2 text-xs leading-relaxed text-[#C7BAB5]">
          {result.inferences.length > 0
            ? 'Select a node in the graph or a post on the left to inspect its exact source region or caption quote.'
            : 'No active rules fired for the current selection. This only describes the rules tested—it is not a guarantee of safety.'}
        </p>
      </div>

      {result.inferences.map((finding) => (
        <div
          key={finding.id}
          className="rounded-xl border border-[#FF766F]/30 bg-[#FF766F]/8 p-3.5"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono-tech text-[11px] uppercase tracking-[0.06em] text-[#FF9B96]">
              Severity {finding.severity}/5
            </span>
            <span className="font-mono-tech text-[10px] uppercase text-[#C7BAB5]">
              {finding.evidence_level}
            </span>
          </div>
          <p className="mt-1.5 text-sm font-medium text-[#FFF5ED]">
            {finding.statement}
          </p>
        </div>
      ))}

      {result.questions.length > 0 && (
        <div className="space-y-2 rounded-xl border border-[#E9B779]/25 bg-[#E9B779]/6 p-3.5">
          <p className="inline-flex items-center gap-1.5 font-mono-tech text-[11px] uppercase tracking-[0.06em] text-[#E9B779]">
            <AlertTriangle className="h-3.5 w-3.5" />
            Missing context
          </p>
          <ul className="space-y-1.5 text-xs text-[#C7BAB5]">
            {result.questions.map((q) => (
              <li key={q}>&bull; {q}</li>
            ))}
          </ul>
        </div>
      )}

      <Button onClick={onRequestFix} disabled={fixing} className="w-full">
        <Sparkles className="h-4 w-4" />
        {fixing ? 'Computing plan…' : 'Find minimal fix'}
      </Button>
    </div>
  )

  const renderClue = (clueId: string) => {
    const clue = result.clues.find((c) => c.id === clueId)
    if (!clue) return renderOverview()
    const isDismissed = selection.dismissed_clue_ids.includes(clue.id)

    return (
      <div className="space-y-5">
        <div>
          <StatusPill tone={isDismissed ? 'neutral' : 'copper'}>
            {isDismissed ? 'Dismissed' : clue.type}
          </StatusPill>
          <h3 className="mt-3 break-words font-mono-tech text-base font-medium text-[#FFF5ED]">
            {clue.normalized_value}
          </h3>
          <dl className="mt-3 grid grid-cols-2 gap-2 font-mono-tech text-[11px] text-[#A99C98]">
            <div>
              <dt className="uppercase">Subject</dt>
              <dd className="text-[#C7BAB5]">{clue.subject}</dd>
            </div>
            <div>
              <dt className="uppercase">Time</dt>
              <dd className="text-[#C7BAB5]">{clue.time_context}</dd>
            </div>
          </dl>
        </div>

        <Button
          variant={isDismissed ? 'secondary' : 'danger'}
          size="sm"
          onClick={() => onToggleClue(clue.id)}
          className="w-full"
        >
          {isDismissed ? (
            <>
              <RotateCcw className="h-3.5 w-3.5" /> Restore clue
            </>
          ) : (
            <>
              <EyeOff className="h-3.5 w-3.5" /> Dismiss clue (what-if)
            </>
          )}
        </Button>

        <div className="space-y-3 border-t border-[#FFF5ED]/10 pt-4">
          <p className="font-mono-tech text-[11px] uppercase tracking-[0.06em] text-[#A99C98]">
            {clue.occurrences.length} traceable{' '}
            {clue.occurrences.length === 1 ? 'occurrence' : 'occurrences'}
          </p>

          {clue.occurrences.map((occ) => {
            const post = result.posts.find((p) => p.id === occ.post_id)
            const imgUrl = manifest ? getPostImageUrl(manifest, occ.post_id) : null
            const boxStyle = occ.box ? boxToPercentStyle(occ.box) : null
            const slices =
              post && occ.span ? sliceCaptionSpan(post.caption, occ.span) : null
            const removed = selection.removed_occurrence_ids.includes(occ.id)

            return (
              <div
                key={occ.id}
                className="space-y-2.5 rounded-xl border border-[#FFF5ED]/10 bg-[#191719] p-3"
              >
                <div className="flex items-center justify-between font-mono-tech text-[11px] text-[#A99C98]">
                  <span>
                    Post {post?.order ?? occ.post_id} &middot; {occ.source}
                  </span>
                  <button
                    type="button"
                    onClick={() => onToggleOccurrence(occ.id)}
                    className="inline-flex items-center gap-1 text-[#FFAD8E] hover:text-[#FFD3BC] cursor-pointer"
                  >
                    {removed ? (
                      <>
                        <Eye className="h-3 w-3" /> Restore
                      </>
                    ) : (
                      <>
                        <EyeOff className="h-3 w-3" /> Remove
                      </>
                    )}
                  </button>
                </div>

                {imgUrl && boxStyle && (
                  <div className="relative overflow-hidden rounded-lg border border-[#FFF5ED]/10 bg-[#0B090B]">
                    <img
                      src={imgUrl}
                      alt={`Evidence in ${occ.post_id}: ${occ.evidence_text}`}
                      className="block h-auto w-full"
                    />
                    <div
                      style={boxStyle}
                      className="pointer-events-none absolute rounded-[3px] border-2 border-[#FF845E] bg-[#FF845E]/18"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        setEnlarged({
                          url: imgUrl,
                          alt: `Enlarged evidence in ${occ.post_id}`,
                          boxStyle,
                        })
                      }
                      aria-label="Enlarge evidence image"
                      className="absolute right-2 top-2 inline-flex h-7 w-7 items-center justify-center rounded-full bg-[#100E10]/85 text-[#FFF5ED] hover:bg-[#FF845E] hover:text-[#100E10] cursor-pointer"
                    >
                      <Maximize2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )}

                {slices && (
                  <p className="rounded-lg border border-[#FFF5ED]/8 bg-[#0B090B] p-2.5 text-xs leading-relaxed text-[#C7BAB5]">
                    {slices.before}
                    <mark className="rounded bg-[#FF845E]/28 px-0.5 text-[#FFF5ED] ring-1 ring-[#FF845E]/55">
                      {slices.match}
                    </mark>
                    {slices.after}
                  </p>
                )}
              </div>
            )
          })}
        </div>
      </div>
    )
  }

  const renderPost = (postId: string) => {
    const post = result.posts.find((p) => p.id === postId)
    if (!post) return renderOverview()
    const imgUrl = manifest ? getPostImageUrl(manifest, post.id) : null
    const relatedClues = result.clues.filter((c) =>
      c.occurrences.some((o) => o.post_id === post.id),
    )

    return (
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <StatusPill tone="neutral">Post {post.order}</StatusPill>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => onTogglePost(post.id)}
          >
            <EyeOff className="h-3.5 w-3.5" />
            Exclude post
          </Button>
        </div>

        {imgUrl && (
          <div className="overflow-hidden rounded-xl border border-[#FFF5ED]/10 bg-[#0B090B]">
            <img
              src={imgUrl}
              alt={`Fictional post ${post.order}`}
              className="block h-auto w-full"
            />
          </div>
        )}

        <p className="text-sm leading-relaxed text-[#FFF5ED]">{post.caption}</p>

        <div className="border-t border-[#FFF5ED]/10 pt-3">
          <p className="font-mono-tech text-[11px] uppercase tracking-[0.06em] text-[#A99C98]">
            {relatedClues.length} linked{' '}
            {relatedClues.length === 1 ? 'clue' : 'clues'}
          </p>
          {relatedClues.length === 0 ? (
            <p className="mt-2 text-xs text-[#A99C98]">
              No validated clues extracted from this post.
            </p>
          ) : (
            <ul className="mt-2 space-y-2">
              {relatedClues.map((c) => (
                <li
                  key={c.id}
                  className="rounded-lg border border-[#FFF5ED]/10 bg-[#191719] px-3 py-2 text-xs"
                >
                  <span className="font-mono-tech text-[10px] uppercase text-[#FFAD8E]">
                    {c.type}
                  </span>
                  <p className="mt-0.5 text-[#FFF5ED]">{c.normalized_value}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    )
  }

  const renderInference = (inferenceId: string) => {
    const finding = result.inferences.find((i) => i.id === inferenceId)
    if (!finding) return renderOverview()
    const paths = result.paths.filter((p) => p.inference_id === finding.id)

    return (
      <div className="space-y-4">
        <StatusPill tone="risk">
          Severity {finding.severity}/5 &middot; {finding.evidence_level}
        </StatusPill>
        <h3 className="font-display text-lg font-bold text-[#FFF5ED]">
          {finding.category.replaceAll('_', ' ')}
        </h3>
        <p className="text-sm leading-relaxed text-[#C7BAB5]">
          {finding.statement}
        </p>

        <div className="space-y-2 border-t border-[#FFF5ED]/10 pt-3">
          <p className="font-mono-tech text-[11px] uppercase tracking-[0.06em] text-[#A99C98]">
            {paths.length} support {paths.length === 1 ? 'path' : 'paths'}
          </p>
          {paths.map((path, i) => (
            <div
              key={`${path.inference_id}-${i}`}
              className="rounded-xl border border-[#FFF5ED]/10 bg-[#191719] p-3 font-mono-tech text-[11px] text-[#C7BAB5]"
            >
              <p className="text-[#FFD3BC]">
                {path.scope.replaceAll('_', ' ')} &middot; Posts{' '}
                {path.post_ids.join(', ')}
              </p>
              <p className="mt-1 text-[#A99C98]">
                Clues: {path.clue_ids.join(' + ')}
              </p>
            </div>
          ))}
        </div>

        <Button onClick={onRequestFix} disabled={fixing} className="w-full">
          <Sparkles className="h-4 w-4" />
          {fixing ? 'Computing plan…' : 'Find minimal fix'}
        </Button>
      </div>
    )
  }

  return (
    <>
      <div className="h-full overflow-y-auto rounded-2xl border border-[#FFF5ED]/10 bg-[#141114] p-5">
        <div className="mb-4 flex items-center justify-between border-b border-[#FFF5ED]/8 pb-3">
          <p className="font-mono-tech text-[11px] uppercase tracking-[0.12em] text-[#A99C98]">
            Inspector
          </p>
          {selectedNode && (
            <span className="font-mono-tech text-[10px] uppercase text-[#FFAD8E]">
              {selectedNode.kind}
            </span>
          )}
        </div>

        {!selectedNode
          ? renderOverview()
          : selectedNode.kind === 'clue'
            ? renderClue(selectedNode.sourceId)
            : selectedNode.kind === 'post'
              ? renderPost(selectedNode.sourceId)
              : selectedNode.kind === 'inference'
                ? renderInference(selectedNode.sourceId)
                : renderOverview()}
      </div>

      <Drawer
        open={enlarged !== null}
        title="Source evidence inspection"
        subtitle="Normalized bounding box drawn on original upright image coordinates."
        onClose={() => setEnlarged(null)}
        wide
      >
        {enlarged && (
          <div className="relative overflow-hidden rounded-xl border border-[#FFF5ED]/12 bg-[#0B090B]">
            <img src={enlarged.url} alt={enlarged.alt} className="block h-auto w-full" />
            {enlarged.boxStyle && (
              <div
                style={enlarged.boxStyle}
                className="pointer-events-none absolute rounded border-2 border-[#FF845E] bg-[#FF845E]/18"
              />
            )}
          </div>
        )}
      </Drawer>
    </>
  )
}

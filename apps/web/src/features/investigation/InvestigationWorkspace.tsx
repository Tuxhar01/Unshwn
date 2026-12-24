import type { FixPlan, RecomputeResult } from '@unshwn/contracts'
import {
  ArrowLeft,
  Cpu,
  Eye,
  EyeOff,
  History,
  RotateCcw,
  Sparkles,
  Upload,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { EvidenceInspector } from '../../components/evidence/EvidenceInspector'
import { EvidenceGraphView } from '../../components/graph/EvidenceGraphView'
import { FixPlanPanel } from '../../components/intervention/FixPlanPanel'
import { BrandMark } from '../../components/ui/BrandMark'
import { Drawer } from '../../components/ui/Overlay'
import {
  Button,
  NoticeBanner,
  StatusPill,
} from '../../components/ui/Primitives'
import { LiveAnalysisDrawer } from '../../components/verification/LiveAnalysisDrawer'
import { NewInvestigationDrawer } from '../../components/verification/NewInvestigationDrawer'
import { VerificationView } from '../../components/verification/VerificationDrawer'
import {
  ApiError,
  loadDemoManifest,
  loadHistoricalVerification,
  recomputeDemo,
  requestFixPlan,
  verifyUserInvestigation,
  type LiveAnalysisResponse,
  type UserInvestigationResponse,
  type UserPostUploadPayload,
  type VerifyInvestigationResponse,
} from '../../lib/api'
import {
  DEMO_SCENARIOS,
  getPostImageUrl,
  type DemoFixtureId,
  type DemoManifest,
  type HistoricalVerificationBundle,
} from '../../lib/demoAssets'
import type { GraphNode } from '../../lib/evidence'
import {
  INITIAL_SELECTION,
  RequestCoordinator,
  classifyAnalysisStatus,
  resetSelection,
  toPublicDemoInput,
  toggleDismissedClue,
  toggleExcludedPost,
  toggleRemovedOccurrence,
  type ScenarioSelection,
} from '../../lib/scenario'

type MobileTab = 'posts' | 'graph' | 'inspector'

export function InvestigationWorkspace() {
  const coordinatorRef = useRef(new RequestCoordinator())
  const [fixtureId, setFixtureId] = useState<DemoFixtureId>('mira')
  const [manifest, setManifest] = useState<DemoManifest | null>(null)
  const [selection, setSelection] = useState<ScenarioSelection>(INITIAL_SELECTION)
  const [prefixLimit, setPrefixLimit] = useState<number | null>(null)
  const [result, setResult] = useState<RecomputeResult | null>(null)
  const [fullPosts, setFullPosts] = useState<RecomputeResult['posts']>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null)
  const [fixPlan, setFixPlan] = useState<FixPlan | null>(null)
  const [fixDrawerOpen, setFixDrawerOpen] = useState(false)
  const [fixing, setFixing] = useState(false)

  const [replay, setReplay] = useState<HistoricalVerificationBundle | null>(null)
  const [replayError, setReplayError] = useState<string | null>(null)
  const [replayOpen, setReplayOpen] = useState(false)
  const [liveOpen, setLiveOpen] = useState(false)
  const [liveActive, setLiveActive] = useState(false)
  const [investigateOpen, setInvestigateOpen] = useState(false)
  const [userUploadActive, setUserUploadActive] = useState(false)
  const [userUploads, setUserUploads] = useState<UserPostUploadPayload[]>([])
  const [userMode, setUserMode] = useState<'per-post' | 'batch'>('per-post')
  const [verifying, setVerifying] = useState(false)
  const [verifyResult, setVerifyResult] =
    useState<VerifyInvestigationResponse | null>(null)
  const [verifyError, setVerifyError] = useState<string | null>(null)

  const [mobileTab, setMobileTab] = useState<MobileTab>('graph')

  const activeScenario = useMemo(
    () => DEMO_SCENARIOS.find((s) => s.id === fixtureId) ?? DEMO_SCENARIOS[0],
    [fixtureId],
  )

  useEffect(() => {
    const controller = new AbortController()
    setManifest(null)
    setReplay(null)
    setReplayError(null)
    loadDemoManifest(`/demo/${fixtureId}/manifest.json`, {
      signal: controller.signal,
    })
      .then((m) => {
        setManifest(m)
        if (!m.verification_url) return
        return loadHistoricalVerification(m.verification_url, {
          signal: controller.signal,
        })
          .then(setReplay)
          .catch((err) => {
            if (err instanceof ApiError && err.kind === 'aborted') return
            setReplayError(
              'Could not load the validated historical replay bundle.',
            )
          })
      })
      .catch(() => {
        // Explicit manifest fallback stays safe.
      })
    return () => controller.abort()
  }, [fixtureId])

  const effectiveSelection = useMemo<ScenarioSelection>(() => {
    if (prefixLimit === null || fullPosts.length === 0) return selection
    const hiddenByPrefix = fullPosts
      .filter((p) => p.order > prefixLimit)
      .map((p) => p.id)
    const excluded = Array.from(
      new Set([...selection.excluded_post_ids, ...hiddenByPrefix]),
    ).sort()
    return { ...selection, excluded_post_ids: excluded }
  }, [selection, prefixLimit, fullPosts])

  const loadScenario = useCallback(
    async (nextFixture: DemoFixtureId, nextSelection: ScenarioSelection) => {
      const { id, signal } = coordinatorRef.current.next()
      setLoading(true)
      setError(null)
      try {
        const data = await recomputeDemo(
          toPublicDemoInput(nextFixture, nextSelection),
          { signal },
        )
        if (!coordinatorRef.current.isLatest(id)) return
        setResult(data)
        if (
          nextSelection.excluded_post_ids.length === 0 &&
          nextSelection.dismissed_clue_ids.length === 0 &&
          nextSelection.removed_occurrence_ids.length === 0
        ) {
          setFullPosts(data.posts)
        }
        setLoading(false)
      } catch (err) {
        if (!coordinatorRef.current.isLatest(id)) return
        if (err instanceof ApiError && err.kind === 'aborted') return
        setError(
          err instanceof Error
            ? err.message
            : 'Unable to recompute the fictional scenario.',
        )
        setLoading(false)
      }
    },
    [],
  )

  useEffect(() => {
    if (liveActive) return
    loadScenario(fixtureId, effectiveSelection)
    return () => coordinatorRef.current.cancel()
  }, [liveActive, fixtureId, effectiveSelection, loadScenario])

  const invalidateFix = () => {
    setFixPlan(null)
    setFixDrawerOpen(false)
    setVerifyResult(null)
    setVerifyError(null)
  }

  const onApplyLiveResult = (res: LiveAnalysisResponse) => {
    if (!res.analysis) return
    coordinatorRef.current.cancel()
    setLiveOpen(false)
    setLiveActive(true)
    setUserUploadActive(false)
    setUserUploads([])
    setVerifyResult(null)
    setVerifyError(null)
    setSelectedNode(null)
    setPrefixLimit(null)
    setSelection(resetSelection())
    setFullPosts(res.posts)
    setResult(res.analysis)
    setFixPlan(res.fix_plan)
    setManifest({
      fixture_id: 'mira',
      verification_url: null,
      posts: res.posts.map((p) => ({
        post_id: p.id,
        order: p.order,
        image_ref: p.image_ref,
        url: `/demo/unseen-campus/posts/${p.image_ref}`,
        sha256: '',
      })),
    })
  }

  const onApplyUserInvestigation = (
    res: UserInvestigationResponse,
    previewUrlsByPostId: Record<string, string>,
    uploads: UserPostUploadPayload[],
  ) => {
    if (!res.analysis) return
    coordinatorRef.current.cancel()
    setInvestigateOpen(false)
    setLiveActive(true)
    setUserUploadActive(true)
    setUserUploads(uploads)
    setUserMode(res.mode)
    setVerifyResult(null)
    setVerifyError(null)
    setSelectedNode(null)
    setPrefixLimit(null)
    setSelection(resetSelection())
    setFullPosts(res.posts)
    setResult(res.analysis)
    setFixPlan(res.fix_plan)
    setManifest({
      fixture_id: 'mira',
      verification_url: null,
      posts: res.posts.map((p) => ({
        post_id: p.id,
        order: p.order,
        image_ref: p.image_ref,
        url: previewUrlsByPostId[p.id] ?? '',
        sha256: '',
      })),
    })
  }

  const onVerifyFix = async () => {
    if (!userUploadActive || !result || !fixPlan || !userUploads.length) return
    setVerifying(true)
    setVerifyError(null)
    try {
      const res = await verifyUserInvestigation({
        posts: userUploads,
        before: result,
        actions: fixPlan.actions,
        confirm_authorized: true,
        consent_third_party_ai: true,
        mode: userMode,
      })
      setVerifyResult(res)
    } catch (err) {
      setVerifyError(
        err instanceof Error
          ? err.message
          : 'Verification failed without claiming success.',
      )
    } finally {
      setVerifying(false)
    }
  }

  const onSwitchScenario = (nextId: DemoFixtureId) => {
    if (nextId === fixtureId && !liveActive) return
    coordinatorRef.current.cancel()
    invalidateFix()
    setLiveActive(false)
    setUserUploadActive(false)
    setUserUploads([])
    setReplayOpen(false)
    setSelectedNode(null)
    setPrefixLimit(null)
    setFullPosts([])
    setResult(null)
    setSelection(resetSelection())
    setFixtureId(nextId)
  }

  const onTogglePost = (postId: string) => {
    invalidateFix()
    setPrefixLimit(null)
    setSelection((prev) => toggleExcludedPost(prev, postId))
  }

  const onToggleClue = (clueId: string) => {
    invalidateFix()
    setSelection((prev) => toggleDismissedClue(prev, clueId))
  }

  const onToggleOccurrence = (occurrenceId: string) => {
    invalidateFix()
    setSelection((prev) => toggleRemovedOccurrence(prev, occurrenceId))
  }

  const onReset = () => {
    invalidateFix()
    setPrefixLimit(null)
    setSelectedNode(null)
    setSelection(resetSelection())
  }

  const onRequestFix = async () => {
    if (userUploadActive && fixPlan) {
      setFixDrawerOpen(true)
      return
    }
    setFixing(true)
    setError(null)
    try {
      const plan = await requestFixPlan(
        toPublicDemoInput(fixtureId, effectiveSelection),
      )
      setFixPlan(plan)
      setFixDrawerOpen(true)
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Unable to compute a fix plan.',
      )
    } finally {
      setFixing(false)
    }
  }

  const onSelectNode = (node: GraphNode | null) => {
    setSelectedNode(node)
    if (node) setMobileTab('inspector')
  }

  const orderedPosts = fullPosts.length > 0 ? fullPosts : result?.posts ?? []
  const primaryTip = result?.tipping_points[0] ?? null
  const isModified =
    prefixLimit !== null ||
    selection.excluded_post_ids.length > 0 ||
    selection.dismissed_clue_ids.length > 0 ||
    selection.removed_occurrence_ids.length > 0
  const status = result ? classifyAnalysisStatus(result) : null

  return (
    <div className="flex min-h-screen flex-col bg-[#100E10] text-[#FFF5ED] lg:h-[100dvh] lg:overflow-hidden">
      {/* Compact persistent header */}
      <header className="shrink-0 border-b border-[#FFF5ED]/10 bg-[#100E10]/94 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-[1680px] items-center justify-between gap-3 px-4 sm:px-5">
          <div className="flex items-center gap-3 sm:gap-4">
            <Link
              to="/"
              className="inline-flex items-center gap-2 text-[#C7BAB5] transition-colors hover:text-[#FFF5ED]"
              aria-label="Back to landing page"
            >
              <ArrowLeft className="h-4 w-4" />
              <BrandMark />
            </Link>
            <div className="hidden items-center gap-2 border-l border-[#FFF5ED]/12 pl-4 sm:flex">
              <div
                role="group"
                aria-label="Select fictional scenario"
                className="inline-flex rounded-full border border-[#FFF5ED]/12 bg-[#191719] p-0.5"
              >
                {DEMO_SCENARIOS.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    aria-pressed={fixtureId === item.id}
                    title={item.subtitle}
                    onClick={() => onSwitchScenario(item.id)}
                    className={`rounded-full px-2.5 py-1 font-mono-tech text-[11px] transition-colors cursor-pointer ${
                      fixtureId === item.id
                        ? 'bg-[#FF845E] text-[#100E10] font-medium'
                        : 'text-[#C7BAB5] hover:text-[#FFF5ED]'
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
              <StatusPill tone={liveActive ? 'copper' : 'neutral'}>
                {userUploadActive
                  ? 'User investigation'
                  : liveActive
                    ? 'Live AI result'
                    : 'Fictional scenario'}
              </StatusPill>
              {status === 'simulated' && (
                <StatusPill tone="warning">Simulated</StatusPill>
              )}
              {status === 'saved_baseline' && !liveActive && (
                <StatusPill tone="copper">Saved evidence</StatusPill>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setInvestigateOpen(true)}
            >
              <Upload className="h-3.5 w-3.5 text-[#FFAD8E]" />
              <span className="hidden xl:inline">New investigation</span>
              <span className="xl:hidden hidden md:inline">New</span>
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setLiveOpen(true)}
            >
              <Cpu className="h-3.5 w-3.5 text-[#FFAD8E]" />
              <span className="hidden md:inline">Live AI</span>
            </Button>
            {activeScenario.hasHistoricalReplay && !liveActive && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setReplayOpen(true)}
              >
                <History className="h-3.5 w-3.5 text-[#9FCAB1]" />
                <span className="hidden sm:inline">Historical replay</span>
                <span className="sm:hidden">Replay</span>
              </Button>
            )}
            <Button
              variant="ghost"
              size="sm"
              onClick={onReset}
              disabled={!isModified && !selectedNode}
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Reset</span>
            </Button>
            <Button size="sm" onClick={onRequestFix} disabled={fixing || !result}>
              <Sparkles className="h-3.5 w-3.5" />
              <span className="hidden md:inline">
                {fixing ? 'Computing…' : 'Find minimal fix'}
              </span>
              <span className="md:hidden">Fix</span>
            </Button>
          </div>
        </div>
      </header>

      {/* Viewport-fitted Main Shell */}
      <main className="mx-auto flex w-full max-w-[1680px] min-h-0 flex-1 flex-col gap-3 p-3 sm:p-4">
        {error && (
          <div className="shrink-0">
            <NoticeBanner
              tone="risk"
              title="Server request failed"
              action={
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => loadScenario(fixtureId, effectiveSelection)}
                >
                  Retry
                </Button>
              }
            >
              {error} Ensure the local Unshwn API is running on port 8000.
            </NoticeBanner>
          </div>
        )}

        {prefixLimit !== null && (
          <div className="shrink-0">
            <NoticeBanner
              tone="warning"
              title={`Exploring ordered prefix 1–${prefixLimit}`}
              action={
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    invalidateFix()
                    setPrefixLimit(null)
                  }}
                >
                  Return to full scenario
                </Button>
              }
            >
              Later posts are temporarily excluded using server-side prefix
              recomputation.
            </NoticeBanner>
          </div>
        )}

        {/* Mobile scenario selector */}
        <div
          role="group"
          aria-label="Select fictional scenario"
          className="grid shrink-0 grid-cols-3 rounded-xl border border-[#FFF5ED]/10 bg-[#191719] p-1 sm:hidden"
        >
          {DEMO_SCENARIOS.map((item) => (
            <button
              key={item.id}
              type="button"
              aria-pressed={fixtureId === item.id}
              onClick={() => onSwitchScenario(item.id)}
              className={`rounded-lg py-1.5 font-mono-tech text-[11px] transition-colors cursor-pointer ${
                fixtureId === item.id
                  ? 'bg-[#FF845E] text-[#100E10] font-medium'
                  : 'text-[#C7BAB5] hover:text-[#FFF5ED]'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        {/* Mobile / tablet tab switcher */}
        <div
          role="tablist"
          aria-label="Workspace panels"
          className="grid shrink-0 grid-cols-3 rounded-xl border border-[#FFF5ED]/10 bg-[#191719] p-1 lg:hidden"
        >
          {(
            [
              ['posts', 'Posts'],
              ['graph', 'Graph'],
              ['inspector', 'Inspector'],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              role="tab"
              type="button"
              aria-selected={mobileTab === id}
              onClick={() => setMobileTab(id)}
              className={`rounded-lg py-2 text-xs font-medium transition-colors cursor-pointer ${
                mobileTab === id
                  ? 'bg-[#FF845E] text-[#100E10]'
                  : 'text-[#C7BAB5] hover:text-[#FFF5ED]'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {/* 3-Column Viewport-Locked Grid */}
        <div className="grid min-h-0 flex-1 gap-3 lg:grid-cols-[minmax(250px,22%)_minmax(0,53%)_minmax(260px,25%)]">
          {/* LEFT: Compact Source Posts Panel (independently scrollable) */}
          <aside
            aria-label="Source posts"
            className={`${
              mobileTab === 'posts' ? 'flex' : 'hidden'
            } min-h-0 flex-col overflow-hidden rounded-2xl border border-[#FFF5ED]/10 bg-[#141114] lg:flex`}
          >
            <div className="flex shrink-0 items-center justify-between border-b border-[#FFF5ED]/8 px-3.5 py-2.5">
              <p className="font-mono-tech text-[11px] uppercase tracking-[0.12em] text-[#A99C98]">
                Source posts
              </p>
              <span className="font-mono-tech text-[10px] text-[#A99C98]">
                {orderedPosts.length} total
              </span>
            </div>

            <div className="min-h-0 flex-1 space-y-2 overflow-y-auto p-2.5">
              {orderedPosts.map((post) => {
                const excluded = effectiveSelection.excluded_post_ids.includes(
                  post.id,
                )
                const imgUrl = manifest ? getPostImageUrl(manifest, post.id) : null
                const isSelected = selectedNode?.id === `post:${post.id}`
                const clueCount =
                  result?.clues.filter((c) =>
                    c.occurrences.some((o) => o.post_id === post.id),
                  ).length ?? 0

                return (
                  <article
                    key={post.id}
                    className={`rounded-xl border transition-colors ${
                      excluded
                        ? 'border-[#FFF5ED]/8 bg-[#100E10]/70 opacity-55'
                        : isSelected
                          ? 'border-[#FF845E] bg-[#211D1E]'
                          : 'border-[#FFF5ED]/10 bg-[#191719] hover:border-[#FF845E]/40'
                    }`}
                  >
                    <div className="flex gap-2.5 p-2">
                      <button
                        type="button"
                        disabled={excluded}
                        onClick={() =>
                          onSelectNode({
                            id: `post:${post.id}`,
                            kind: 'post',
                            label: `Post ${post.order}`,
                            sourceId: post.id,
                          })
                        }
                        className="flex min-w-0 flex-1 items-start gap-2.5 text-left disabled:cursor-default cursor-pointer"
                      >
                        {imgUrl && (
                          <div className="flex h-14 w-16 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-[#FFF5ED]/10 bg-[#0B090B] p-0.5">
                            <img
                              src={imgUrl}
                              alt={`Fictional post ${post.order}`}
                              className="h-full w-full object-contain"
                            />
                          </div>
                        )}
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center justify-between gap-1 font-mono-tech text-[10px] uppercase text-[#A99C98]">
                            <span>Post {post.order}</span>
                            {clueCount > 0 && !excluded && (
                              <span className="text-[#FFAD8E]">
                                {clueCount} clue{clueCount === 1 ? '' : 's'}
                              </span>
                            )}
                          </div>
                          <p className="mt-1 line-clamp-2 text-[11px] leading-snug text-[#C7BAB5]">
                            {post.caption}
                          </p>
                        </div>
                      </button>
                    </div>
                    <div className="flex items-center justify-end border-t border-[#FFF5ED]/6 px-2.5 py-1">
                      <button
                        type="button"
                        onClick={() => onTogglePost(post.id)}
                        className="inline-flex items-center gap-1 font-mono-tech text-[10px] uppercase tracking-[0.06em] text-[#FFAD8E] hover:text-[#FFD3BC] cursor-pointer"
                      >
                        {excluded ? (
                          <>
                            <Eye className="h-3 w-3" /> Restore
                          </>
                        ) : (
                          <>
                            <EyeOff className="h-3 w-3" /> Exclude
                          </>
                        )}
                      </button>
                    </div>
                  </article>
                )
              })}
            </div>
          </aside>

          {/* CENTER: Full-Height Interactive Evidence Graph */}
          <section
            aria-label="Evidence graph"
            className={`${mobileTab === 'graph' ? 'flex' : 'hidden'} min-h-0 flex-col lg:flex`}
          >
            {result ? (
              <EvidenceGraphView
                result={result}
                selectedNodeId={selectedNode?.id ?? null}
                onSelectNode={onSelectNode}
              />
            ) : (
              <div className="flex h-full min-h-[380px] items-center justify-center rounded-2xl border border-[#FFF5ED]/10 bg-[#0B090B] text-sm text-[#A99C98]">
                {loading ? 'Loading saved scenario…' : 'No scenario data loaded.'}
              </div>
            )}
          </section>

          {/* RIGHT: Independently Scrollable Evidence Inspector */}
          <aside
            aria-label="Evidence inspector"
            className={`${mobileTab === 'inspector' ? 'flex' : 'hidden'} min-h-0 flex-col lg:flex`}
          >
            {result ? (
              <EvidenceInspector
                result={result}
                manifest={manifest}
                selection={selection}
                selectedNode={selectedNode}
                onToggleClue={onToggleClue}
                onToggleOccurrence={onToggleOccurrence}
                onTogglePost={onTogglePost}
                onRequestFix={onRequestFix}
                fixing={fixing}
              />
            ) : (
              <div className="h-full rounded-2xl border border-[#FFF5ED]/10 bg-[#141114] p-5 text-sm text-[#A99C98]">
                {loading ? 'Preparing inspector…' : 'Waiting for scenario data.'}
              </div>
            )}
          </aside>
        </div>

        {/* BOTTOM: Compact Connected Tipping-Point Timeline */}
        <section
          aria-label="Exposure timeline"
          className="shrink-0 rounded-2xl border border-[#FFF5ED]/10 bg-[#141114] px-4 py-2.5"
        >
          <div className="relative flex items-center gap-3 overflow-x-auto">
            <span className="hidden shrink-0 font-mono-tech text-[10px] uppercase tracking-[0.12em] text-[#A99C98] xl:inline">
              Exposure timeline
            </span>
            <div className="relative flex min-w-max flex-1 items-center gap-2">
              <div
                aria-hidden="true"
                className="absolute left-4 right-4 top-1/2 h-px -translate-y-1/2 bg-[#FFF5ED]/14"
              />
              {orderedPosts.map((post) => {
                const isTrigger = primaryTip?.trigger_post_id === post.id
                const isSelectedPrefix = prefixLimit === post.order
                return (
                  <button
                    key={post.id}
                    type="button"
                    onClick={() => {
                      invalidateFix()
                      setPrefixLimit((prev) =>
                        prev === post.order ? null : post.order,
                      )
                    }}
                    className={`relative z-10 flex flex-1 items-center justify-between gap-2 rounded-full border px-3 py-1.5 text-left transition-colors cursor-pointer ${
                      isSelectedPrefix
                        ? 'border-[#FF845E] bg-[#2B1D19]'
                        : isTrigger
                          ? 'border-[#FF766F]/60 bg-[#271618] hover:border-[#FF766F]'
                          : 'border-[#FFF5ED]/12 bg-[#191719] hover:border-[#FFF5ED]/30'
                    }`}
                  >
                    <span className="inline-flex items-center gap-2 font-mono-tech text-[11px] text-[#FFF5ED]">
                      <span
                        className={`h-2 w-2 rounded-full ${
                          isTrigger
                            ? 'bg-[#FF766F]'
                            : isSelectedPrefix
                              ? 'bg-[#FF845E]'
                              : 'bg-[#FFF5ED]/35'
                        }`}
                      />
                      1–{post.order} ({post.id})
                    </span>
                    {isTrigger && (
                      <span className="font-mono-tech text-[10px] uppercase text-[#FF9B96]">
                        Trigger
                      </span>
                    )}
                  </button>
                )
              })}
            </div>
            {prefixLimit !== null && (
              <button
                type="button"
                onClick={() => {
                  invalidateFix()
                  setPrefixLimit(null)
                }}
                className="shrink-0 font-mono-tech text-[11px] text-[#FFAD8E] hover:text-[#FFD3BC] cursor-pointer"
              >
                Show all
              </button>
            )}
          </div>
        </section>
      </main>

      {/* Simulated Fix Plan Drawer */}
      <Drawer
        open={fixDrawerOpen && fixPlan !== null}
        title="Minimal intervention plan"
        subtitle="Computed deterministically by the server from the current selection."
        onClose={() => setFixDrawerOpen(false)}
      >
        {fixPlan && result && (
          <FixPlanPanel
            plan={fixPlan}
            before={result}
            manifest={manifest}
            onReset={onReset}
            onVerifyFix={userUploadActive ? onVerifyFix : undefined}
            verifying={verifying}
            verification={verifyResult}
            verifyError={verifyError}
          />
        )}
      </Drawer>

      {/* Immutable Historical Verification Drawer */}
      <Drawer
        open={replayOpen}
        title="Historical Gemini verification"
        subtitle="Immutable saved proof — separate from simulated interventions."
        onClose={() => setReplayOpen(false)}
        wide
      >
        <VerificationView bundle={replay} error={replayError} />
      </Drawer>

      {/* Controlled Live AI Analysis Drawer */}
      <Drawer
        open={liveOpen}
        title="Controlled live AI analysis"
        subtitle="Gemini proposes clues; Python validates evidence and computes deterministic risk."
        onClose={() => setLiveOpen(false)}
      >
        <LiveAnalysisDrawer open={liveOpen} onApplyResult={onApplyLiveResult} />
      </Drawer>

      {/* Private User Investigation Drawer */}
      <Drawer
        open={investigateOpen}
        title="New investigation"
        subtitle="Private in-memory self-audit for 1–5 authorized images."
        onClose={() => setInvestigateOpen(false)}
      >
        <NewInvestigationDrawer
          open={investigateOpen}
          onApplyResult={onApplyUserInvestigation}
        />
      </Drawer>
    </div>
  )
}

import { AlertCircle, CheckCircle2, Cpu, Loader2, XCircle } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import {
  ApiError,
  fetchLiveStatus,
  runLiveAnalysis,
  type LiveAnalysisResponse,
  type LiveStatusResponse,
} from '../../lib/api'
import { Button, NoticeBanner, StatusPill } from '../ui/Primitives'

interface LiveAnalysisDrawerProps {
  open: boolean
  onApplyResult: (response: LiveAnalysisResponse) => void
}

const ORDERED_STAGE_LABELS = [
  'Preparing evidence',
  'AI clue extraction',
  'Evidence validation',
  'Contextual reasoning',
  'Analysis complete',
]

export function LiveAnalysisDrawer({
  open,
  onApplyResult,
}: LiveAnalysisDrawerProps) {
  const abortRef = useRef<AbortController | null>(null)
  const [status, setStatus] = useState<LiveStatusResponse | null>(null)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [mode, setMode] = useState<'per-post' | 'batch'>('per-post')
  const [running, setRunning] = useState(false)
  const [response, setResponse] = useState<LiveAnalysisResponse | null>(null)
  const [runError, setRunError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    setStatusError(null)
    fetchLiveStatus({ signal: controller.signal })
      .then(setStatus)
      .catch((err) => {
        if (err instanceof ApiError && err.kind === 'aborted') return
        setStatus(null)
        setStatusError(
          err instanceof ApiError && err.status === 404
            ? 'Live AI Analysis is disabled on this public server build. Start uvicorn in private development mode to enable it.'
            : 'Unable to check live AI analysis availability.',
        )
      })
    return () => {
      controller.abort()
      abortRef.current?.abort()
    }
  }, [open])

  const onRun = async () => {
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setRunning(true)
    setRunError(null)
    setResponse(null)
    try {
      const res = await runLiveAnalysis(
        { dataset_id: 'unseen-campus', confirm_fictional: true, mode },
        { signal: controller.signal },
      )
      setResponse(res)
    } catch (err) {
      if (err instanceof ApiError && err.kind === 'aborted') {
        setRunError('Live analysis cancelled.')
      } else {
        setRunError(
          err instanceof Error
            ? err.message
            : 'Live analysis failed without falling back to saved evidence.',
        )
      }
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill tone="copper">
          <Cpu className="h-3 w-3" />
          Live AI Analysis
        </StatusPill>
        <StatusPill tone="neutral">Fictional only</StatusPill>
        {status?.enabled && (
          <StatusPill tone="positive">Server enabled</StatusPill>
        )}
      </div>

      {statusError && (
        <NoticeBanner tone="neutral" title="Live mode unavailable">
          {statusError} Saved fictional scenarios remain fully interactive.
        </NoticeBanner>
      )}

      {status && !status.enabled && (
        <NoticeBanner tone="warning" title="Live credentials or opt-in missing">
          <p>
            <code>UNSHWN_ENABLE_LIVE_GEMINI=1</code>:{' '}
            <strong>{status.live_flag_enabled ? 'yes' : 'no'}</strong> &middot;{' '}
            <code>GEMINI_API_KEY</code> configured:{' '}
            <strong>{status.credentials_configured ? 'yes' : 'no'}</strong>
          </p>
          <p className="mt-1 text-[#A99C98]">
            Credentials stay strictly server-side. Saved results are never
            substituted when live analysis is unavailable.
          </p>
        </NoticeBanner>
      )}

      {/* Dataset & Mode */}
      <div className="space-y-3 rounded-xl border border-[#FFF5ED]/10 bg-[#191719] p-4">
        <div className="flex items-center justify-between text-xs">
          <span className="font-mono-tech uppercase text-[#A99C98]">
            Dataset
          </span>
          <span className="text-[#FFF5ED]">
            Unseen Campus (3 posts &middot; no precomputed clues)
          </span>
        </div>
        <p className="text-[11px] leading-relaxed text-[#A99C98]">
          Includes a synthetic student directory card (OCR), a campus lab
          schedule caption, and an untrusted prompt-injection caption attempting
          to mark the profile safe.
        </p>

        <div className="flex items-center justify-between gap-3 border-t border-[#FFF5ED]/8 pt-3">
          <span className="font-mono-tech text-[11px] uppercase text-[#A99C98]">
            Extraction mode
          </span>
          <div className="inline-flex rounded-full border border-[#FFF5ED]/12 bg-[#100E10] p-0.5">
            {(['per-post', 'batch'] as const).map((m) => (
              <button
                key={m}
                type="button"
                aria-pressed={mode === m}
                onClick={() => setMode(m)}
                className={`rounded-full px-3 py-1 font-mono-tech text-[11px] transition-colors cursor-pointer ${
                  mode === m
                    ? 'bg-[#FF845E] text-[#100E10] font-medium'
                    : 'text-[#C7BAB5] hover:text-[#FFF5ED]'
                }`}
              >
                {m}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Controls */}
      <div className="flex gap-2.5">
        <Button
          onClick={onRun}
          disabled={running || !status?.enabled}
          className="flex-1"
        >
          {running ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Running pipeline…
            </>
          ) : (
            'Run live Gemini analysis'
          )}
        </Button>
        {running && (
          <Button
            variant="secondary"
            onClick={() => abortRef.current?.abort()}
          >
            Cancel
          </Button>
        )}
      </div>

      {runError && (
        <NoticeBanner tone="risk" title="Live analysis did not complete">
          {runError}
        </NoticeBanner>
      )}

      {/* Stage progress (real backend outcomes only) */}
      <div className="space-y-2 rounded-xl border border-[#FFF5ED]/10 bg-[#141114] p-4">
        <p className="font-mono-tech text-[10px] uppercase tracking-[0.08em] text-[#A99C98]">
          Pipeline stages
        </p>
        <ol className="space-y-2">
          {(response?.stages ??
            ORDERED_STAGE_LABELS.map((label, i) => ({
              id: `stage-${i}`,
              label,
              status: running && i === 0 ? 'incomplete' : 'skipped',
            }))
          ).map((stage) => (
            <li
              key={stage.id}
              className="flex items-center justify-between text-xs"
            >
              <span className="inline-flex items-center gap-2 text-[#C7BAB5]">
                {stage.status === 'complete' ? (
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#9FCAB1]" />
                ) : stage.status === 'failed' ? (
                  <XCircle className="h-3.5 w-3.5 text-[#FF766F]" />
                ) : running ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-[#FFAD8E]" />
                ) : (
                  <AlertCircle className="h-3.5 w-3.5 text-[#A99C98]/60" />
                )}
                {stage.label}
              </span>
              <span className="font-mono-tech text-[10px] uppercase text-[#A99C98]">
                {running && !response ? 'pending' : stage.status}
              </span>
            </li>
          ))}
        </ol>
      </div>

      {/* Actual run metrics */}
      {response && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2.5 font-mono-tech text-xs">
            <div className="rounded-lg border border-[#FFF5ED]/10 bg-[#191719] p-3">
              <p className="text-[10px] uppercase text-[#A99C98]">Outcome</p>
              <p className="mt-0.5 text-[#FFF5ED]">{response.status}</p>
            </div>
            <div className="rounded-lg border border-[#FFF5ED]/10 bg-[#191719] p-3">
              <p className="text-[10px] uppercase text-[#A99C98]">
                Requests / latency
              </p>
              <p className="mt-0.5 text-[#FFF5ED]">
                {response.request_count} req &middot; {response.duration_ms} ms
              </p>
            </div>
            <div className="rounded-lg border border-[#FFF5ED]/10 bg-[#191719] p-3">
              <p className="text-[10px] uppercase text-[#A99C98]">
                Model ({response.mode})
              </p>
              <p className="mt-0.5 truncate text-[#FFF5ED]">{response.model}</p>
            </div>
            <div className="rounded-lg border border-[#FFF5ED]/10 bg-[#191719] p-3">
              <p className="text-[10px] uppercase text-[#A99C98]">
                Accepted / issues
              </p>
              <p className="mt-0.5 text-[#FFF5ED]">
                {response.accepted_clue_count} clues &middot;{' '}
                {response.rejected_issue_count} issues
              </p>
            </div>
          </div>

          {response.error && (
            <NoticeBanner tone="risk" title="Pipeline error">
              Safe error code: <code>{response.error}</code>
            </NoticeBanner>
          )}

          {response.status === 'complete' && response.analysis && (
            <Button
              onClick={() => onApplyResult(response)}
              className="w-full"
            >
              Load live result into workspace
            </Button>
          )}
        </div>
      )}
    </div>
  )
}

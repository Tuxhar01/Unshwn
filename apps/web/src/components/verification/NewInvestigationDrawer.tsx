import {
  ArrowDown,
  ArrowUp,
  Loader2,
  Plus,
  RefreshCw,
  Trash2,
  Upload,
} from 'lucide-react'
import { useEffect, useRef, useState, type ChangeEvent } from 'react'
import {
  ApiError,
  fetchInvestigationStatus,
  runUserInvestigation,
  type InvestigationStatusResponse,
  type UserInvestigationResponse,
  type UserPostUploadPayload,
} from '../../lib/api'
import { Button, NoticeBanner, StatusPill } from '../ui/Primitives'

const MAX_POSTS = 5
const MAX_BYTES = 5_000_000

interface DraftPost {
  id: string
  file: File
  previewUrl: string
  caption: string
}

interface NewInvestigationDrawerProps {
  open: boolean
  onApplyResult: (
    response: UserInvestigationResponse,
    previewUrlsByPostId: Record<string, string>,
    uploads: UserPostUploadPayload[],
  ) => void
}

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        resolve(reader.result)
      } else {
        reject(new Error('Could not read file.'))
      }
    }
    reader.onerror = () => reject(new Error('Could not read file.'))
    reader.readAsDataURL(file)
  })
}

export function NewInvestigationDrawer({
  open,
  onApplyResult,
}: NewInvestigationDrawerProps) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const replaceInputRef = useRef<HTMLInputElement>(null)
  const abortRef = useRef<AbortController | null>(null)
  const replaceTargetRef = useRef<string | null>(null)
  const seqRef = useRef(0)

  const [status, setStatus] = useState<InvestigationStatusResponse | null>(null)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [drafts, setDrafts] = useState<DraftPost[]>([])
  const [mode, setMode] = useState<'per-post' | 'batch'>('per-post')
  const [authorized, setAuthorized] = useState(false)
  const [consentAi, setConsentAi] = useState(false)
  const [validationError, setValidationError] = useState<string | null>(null)
  const [running, setRunning] = useState(false)
  const [runError, setRunError] = useState<string | null>(null)
  const [response, setResponse] = useState<UserInvestigationResponse | null>(null)
  const [lastUploads, setLastUploads] = useState<UserPostUploadPayload[]>([])

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    setStatusError(null)
    fetchInvestigationStatus({ signal: controller.signal })
      .then(setStatus)
      .catch((err) => {
        if (err instanceof ApiError && err.kind === 'aborted') return
        setStatus(null)
        setStatusError(
          err instanceof ApiError && err.status === 404
            ? 'User uploads are disabled on the public server build. Run uvicorn in private mode to enable self-audits.'
            : 'Unable to check investigation endpoint status.',
        )
      })
    return () => {
      controller.abort()
      abortRef.current?.abort()
    }
  }, [open])

  // Revoke object URLs only when drafts are removed/replaced/unmounted
  const draftsRef = useRef<DraftPost[]>(drafts)
  draftsRef.current = drafts
  useEffect(() => {
    return () => {
      for (const item of draftsRef.current) {
        URL.revokeObjectURL(item.previewUrl)
      }
    }
  }, [])

  const validateFile = (file: File): string | null => {
    if (file.type !== 'image/png' && file.type !== 'image/jpeg') {
      return `Unsupported format "${file.name}". Only PNG and JPEG images are accepted.`
    }
    if (file.size === 0 || file.size > MAX_BYTES) {
      return `File "${file.name}" exceeds the 5 MB limit.`
    }
    return null
  }

  const onAddFiles = (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? [])
    e.target.value = ''
    if (!files.length) return
    setValidationError(null)
    const remaining = MAX_POSTS - drafts.length
    if (files.length > remaining) {
      setValidationError(`You can upload up to ${MAX_POSTS} images per investigation.`)
    }
    const added: DraftPost[] = []
    for (const file of files.slice(0, remaining)) {
      const err = validateFile(file)
      if (err) {
        setValidationError(err)
        continue
      }
      seqRef.current += 1
      added.push({
        id: `u${seqRef.current}`,
        file,
        previewUrl: URL.createObjectURL(file),
        caption: '',
      })
    }
    if (added.length) setDrafts((prev) => [...prev, ...added])
  }

  const onReplaceFile = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    const targetId = replaceTargetRef.current
    e.target.value = ''
    replaceTargetRef.current = null
    if (!file || !targetId) return
    const err = validateFile(file)
    if (err) {
      setValidationError(err)
      return
    }
    setValidationError(null)
    setDrafts((prev) =>
      prev.map((item) => {
        if (item.id !== targetId) return item
        URL.revokeObjectURL(item.previewUrl)
        return { ...item, file, previewUrl: URL.createObjectURL(file) }
      }),
    )
  }

  const removeDraft = (id: string) => {
    setDrafts((prev) => {
      const match = prev.find((item) => item.id === id)
      if (match) URL.revokeObjectURL(match.previewUrl)
      return prev.filter((item) => item.id !== id)
    })
  }

  const moveDraft = (index: number, delta: -1 | 1) => {
    setDrafts((prev) => {
      const target = index + delta
      if (target < 0 || target >= prev.length) return prev
      const copy = [...prev]
      const [moved] = copy.splice(index, 1)
      copy.splice(target, 0, moved)
      return copy
    })
  }

  const onRun = async () => {
    if (!drafts.length || !authorized || !consentAi) return
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setRunning(true)
    setRunError(null)
    setResponse(null)
    try {
      const posts = await Promise.all(
        drafts.map(async (item, idx) => ({
          id: item.id,
          order: idx + 1,
          caption: item.caption,
          filename: item.file.name,
          image_base64: await fileToBase64(item.file),
        })),
      )
      const res = await runUserInvestigation(
        {
          posts,
          confirm_authorized: true,
          consent_third_party_ai: true,
          mode,
        },
        { signal: controller.signal },
      )
      setLastUploads(posts)
      setResponse(res)
    } catch (err) {
      if (err instanceof ApiError && err.kind === 'aborted') {
        setRunError('Investigation cancelled.')
      } else {
        setRunError(
          err instanceof Error
            ? err.message
            : 'Investigation failed without substituting fictional results.',
        )
      }
    } finally {
      setRunning(false)
    }
  }

  const canSubmit =
    !running &&
    Boolean(status?.enabled) &&
    drafts.length >= 1 &&
    drafts.length <= MAX_POSTS &&
    authorized &&
    consentAi

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill tone="copper">
          <Upload className="h-3 w-3" />
          New Investigation
        </StatusPill>
        <StatusPill tone="neutral">Private &middot; in-memory only</StatusPill>
      </div>

      {statusError && (
        <NoticeBanner tone="neutral" title="Uploads disabled on public build">
          {statusError} All three offline fictional scenarios remain available.
        </NoticeBanner>
      )}

      {status && !status.enabled && (
        <NoticeBanner tone="warning" title="Live Gemini configuration required">
          Server flag: <strong>{status.live_flag_enabled ? 'on' : 'off'}</strong>{' '}
          &middot; Credentials:{' '}
          <strong>{status.credentials_configured ? 'configured' : 'missing'}</strong>.
          No fictional results are ever substituted when live analysis is unavailable.
        </NoticeBanner>
      )}

      <div className="rounded-xl border border-[#FFF5ED]/10 bg-[#141114] p-3.5 text-[11px] leading-relaxed text-[#A99C98]">
        {status?.disclosure ??
          'Images, captions and OCR text are sent to Google Gemini for clue extraction only. Uploaded content is processed in memory and not persisted by Unshwn.'}
      </div>

      {/* Add images */}
      <input
        ref={fileInputRef}
        type="file"
        accept="image/png,image/jpeg"
        multiple
        onChange={onAddFiles}
        className="hidden"
      />
      <input
        ref={replaceInputRef}
        type="file"
        accept="image/png,image/jpeg"
        onChange={onReplaceFile}
        className="hidden"
      />

      <div className="flex items-center justify-between">
        <p className="font-mono-tech text-[11px] uppercase tracking-[0.08em] text-[#A99C98]">
          Posts ({drafts.length}/{MAX_POSTS})
        </p>
        <Button
          size="sm"
          variant="secondary"
          disabled={drafts.length >= MAX_POSTS || running}
          onClick={() => fileInputRef.current?.click()}
        >
          <Plus className="h-3.5 w-3.5" />
          Add images
        </Button>
      </div>

      {validationError && (
        <NoticeBanner tone="risk" title="Invalid upload">
          {validationError}
        </NoticeBanner>
      )}

      {/* Ordered post drafts */}
      <div className="space-y-3">
        {drafts.length === 0 ? (
          <div className="rounded-xl border border-dashed border-[#FFF5ED]/18 bg-[#191719]/50 p-6 text-center text-xs text-[#A99C98]">
            Select 1–5 PNG or JPEG images (max 5 MB each) to begin a private
            in-memory self-audit.
          </div>
        ) : (
          drafts.map((item, idx) => (
            <div
              key={item.id}
              className="space-y-2.5 rounded-xl border border-[#FFF5ED]/12 bg-[#191719] p-3"
            >
              <div className="flex items-start gap-3">
                <img
                  src={item.previewUrl}
                  alt={`Uploaded post ${idx + 1}: ${item.file.name}`}
                  className="h-16 w-20 shrink-0 rounded-lg border border-[#FFF5ED]/10 bg-[#0B090B] object-contain"
                />
                <div className="min-w-0 flex-1 space-y-1.5">
                  <div className="flex items-center justify-between gap-2 font-mono-tech text-[10px] uppercase text-[#A99C98]">
                    <span>Post {idx + 1}</span>
                    <span className="truncate">{item.file.name}</span>
                  </div>
                  <textarea
                    rows={2}
                    value={item.caption}
                    onChange={(e) =>
                      setDrafts((prev) =>
                        prev.map((d) =>
                          d.id === item.id ? { ...d, caption: e.target.value } : d,
                        ),
                      )
                    }
                    placeholder="Optional caption…"
                    aria-label={`Caption for post ${idx + 1}`}
                    className="w-full rounded-lg border border-[#FFF5ED]/12 bg-[#100E10] px-2.5 py-1.5 text-xs text-[#FFF5ED] placeholder:text-[#A99C98]/60"
                  />
                </div>
              </div>
              <div className="flex items-center justify-end gap-1.5">
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={idx === 0 || running}
                  onClick={() => moveDraft(idx, -1)}
                  aria-label={`Move post ${idx + 1} earlier`}
                >
                  <ArrowUp className="h-3 w-3" />
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={idx === drafts.length - 1 || running}
                  onClick={() => moveDraft(idx, 1)}
                  aria-label={`Move post ${idx + 1} later`}
                >
                  <ArrowDown className="h-3 w-3" />
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={running}
                  onClick={() => {
                    replaceTargetRef.current = item.id
                    replaceInputRef.current?.click()
                  }}
                >
                  <RefreshCw className="h-3 w-3" /> Replace
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  disabled={running}
                  onClick={() => removeDraft(item.id)}
                  aria-label={`Remove post ${idx + 1}`}
                >
                  <Trash2 className="h-3 w-3" />
                </Button>
              </div>
            </div>
          ))
        )}
      </div>

      {/* Extraction mode */}
      <div className="flex items-center justify-between gap-3 rounded-xl border border-[#FFF5ED]/10 bg-[#191719] px-3.5 py-2.5">
        <span className="font-mono-tech text-[11px] uppercase text-[#A99C98]">
          Mode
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

      {/* Explicit consents */}
      <div className="space-y-2.5 text-xs text-[#C7BAB5]">
        <label className="flex items-start gap-2.5 cursor-pointer">
          <input
            type="checkbox"
            checked={authorized}
            onChange={(e) => setAuthorized(e.target.checked)}
            className="mt-0.5 accent-[#FF845E]"
          />
          <span>
            I confirm these images are my own content or I am authorized to
            analyse them.
          </span>
        </label>
        <label className="flex items-start gap-2.5 cursor-pointer">
          <input
            type="checkbox"
            checked={consentAi}
            onChange={(e) => setConsentAi(e.target.checked)}
            className="mt-0.5 accent-[#FF845E]"
          />
          <span>
            I consent to sending these cleaned images, captions and OCR text to
            Google Gemini for clue extraction only.
          </span>
        </label>
      </div>

      {/* Run / Cancel */}
      <div className="flex gap-2.5">
        <Button onClick={onRun} disabled={!canSubmit} className="flex-1">
          {running ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Analysing…
            </>
          ) : (
            'Run privacy self-audit'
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
        <NoticeBanner tone="risk" title="Investigation failed">
          {runError}
        </NoticeBanner>
      )}

      {response && (
        <div className="space-y-3 rounded-xl border border-[#FFF5ED]/12 bg-[#141114] p-4 text-xs">
          <div className="flex items-center justify-between font-mono-tech">
            <span className="uppercase text-[#A99C98]">Outcome</span>
            <span className="text-[#FFF5ED]">
              {response.status} &middot; {response.request_count} req &middot;{' '}
              {response.duration_ms} ms
            </span>
          </div>
          <p className="text-[#C7BAB5]">
            Accepted clues: <strong>{response.accepted_clue_count}</strong>{' '}
            &middot; Issues: <strong>{response.rejected_issue_count}</strong>
          </p>
          {response.error && (
            <p className="text-[#FF9B96]">
              Safe error code: <code>{response.error}</code> (not zero findings).
            </p>
          )}
          {response.zero_findings_note && (
            <p className="text-[#9FCAB1]">{response.zero_findings_note}</p>
          )}
          {response.status === 'complete' && response.analysis && (
            <Button
              className="w-full"
              onClick={() => {
                const map: Record<string, string> = {}
                for (const d of drafts) map[d.id] = d.previewUrl
                onApplyResult(response, map, lastUploads)
              }}
            >
              Open investigation in workspace
            </Button>
          )}
        </div>
      )}
    </div>
  )
}

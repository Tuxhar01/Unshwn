import type {
  FixPlan,
  PublicDemoInput,
  RecomputeResult,
} from '@unshwn/contracts'
import type {
  DemoManifest,
  HistoricalVerificationBundle,
} from './demoAssets'

export type ApiErrorKind = 'network' | 'http' | 'invalid_response' | 'aborted'

export class ApiError extends Error {
  readonly kind: ApiErrorKind
  readonly status: number | null

  constructor(kind: ApiErrorKind, message: string, status: number | null = null) {
    super(message)
    this.name = 'ApiError'
    this.kind = kind
    this.status = status
  }
}

export interface ClientOptions {
  baseUrl?: string
  fetchImpl?: typeof fetch
  signal?: AbortSignal
}

const DEFAULT_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

function resolveUrl(path: string, baseUrl = DEFAULT_BASE_URL): string {
  const normalized = baseUrl.replace(/\/$/, '')
  return `${normalized}${path}`
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isAbortError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === 'AbortError') ||
    (error instanceof Error && error.name === 'AbortError')
  )
}

async function requestJson<T>(
  url: string,
  init: RequestInit,
  validate: (data: unknown) => data is T,
  fetchImpl: typeof fetch = fetch,
): Promise<T> {
  let response: Response
  try {
    response = await fetchImpl(url, init)
  } catch (error) {
    if (isAbortError(error)) {
      throw new ApiError('aborted', 'Request cancelled.')
    }
    throw new ApiError('network', 'Unable to reach the Unshwn server.')
  }

  if (!response.ok) {
    throw new ApiError(
      'http',
      response.status === 422
        ? 'Invalid evidence or selection.'
        : `Request failed with status ${response.status}.`,
      response.status,
    )
  }

  let data: unknown
  try {
    data = await response.json()
  } catch {
    throw new ApiError('invalid_response', 'Server returned invalid JSON.')
  }

  if (!validate(data)) {
    throw new ApiError('invalid_response', 'Response did not match the expected contract.')
  }
  return data
}

function isHealthResponse(value: unknown): value is { status: string } {
  return isRecord(value) && value.status === 'ok'
}

function isRecomputeResult(value: unknown): value is RecomputeResult {
  return (
    isRecord(value) &&
    typeof value.version === 'string' &&
    (value.run_status === 'complete' ||
      value.run_status === 'incomplete' ||
      value.run_status === 'simulated') &&
    (value.provenance === 'fresh' || value.provenance === 'saved') &&
    Array.isArray(value.posts) &&
    Array.isArray(value.clues) &&
    Array.isArray(value.inferences) &&
    Array.isArray(value.paths) &&
    Array.isArray(value.tipping_points) &&
    Array.isArray(value.questions) &&
    Array.isArray(value.inferences_removed) &&
    Array.isArray(value.inferences_added)
  )
}

function isFixPlan(value: unknown): value is FixPlan {
  return (
    isRecord(value) &&
    typeof value.edit_version === 'string' &&
    Array.isArray(value.actions) &&
    Array.isArray(value.occurrences_affected) &&
    Array.isArray(value.inferences_removed) &&
    Array.isArray(value.unresolved_inference_ids) &&
    typeof value.total_cost === 'number' &&
    typeof value.approximate === 'boolean' &&
    value.verified === false &&
    isRecord(value.explanations) &&
    isRecord(value.after) &&
    (value.after.run_status === 'simulated' || value.after.run_status === 'incomplete')
  )
}

function isDemoManifest(value: unknown): value is DemoManifest {
  return (
    isRecord(value) &&
    (value.fixture_id === 'mira' ||
      value.fixture_id === 'tara' ||
      value.fixture_id === 'arjun') &&
    Array.isArray(value.posts) &&
    (value.verification_url === null ||
      typeof value.verification_url === 'string') &&
    value.posts.every(
      (entry) =>
        isRecord(entry) &&
        typeof entry.post_id === 'string' &&
        typeof entry.order === 'number' &&
        typeof entry.image_ref === 'string' &&
        typeof entry.url === 'string' &&
        typeof entry.sha256 === 'string',
    )
  )
}

function isHistoricalVerificationBundle(
  value: unknown,
): value is HistoricalVerificationBundle {
  return (
    isRecord(value) &&
    typeof value.label === 'string' &&
    value.provider === 'gemini' &&
    typeof value.receipt === 'string' &&
    isRecord(value.binding) &&
    isRecord(value.verification) &&
    value.verification.status === 'saved' &&
    isRecord(value.verification.before) &&
    value.verification.before.provenance === 'saved' &&
    isRecord(value.verification.after) &&
    value.verification.after.provenance === 'saved' &&
    isRecord(value.assets) &&
    isRecord(value.assets.before) &&
    isRecord(value.assets.after) &&
    isRecord(value.assets.sha256)
  )
}

export function fetchHealth(options: ClientOptions = {}) {
  return requestJson(
    resolveUrl('/health', options.baseUrl),
    { method: 'GET', signal: options.signal },
    isHealthResponse,
    options.fetchImpl,
  )
}

export function recomputeDemo(
  payload: PublicDemoInput,
  options: ClientOptions = {},
) {
  return requestJson(
    resolveUrl('/recompute', options.baseUrl),
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: options.signal,
    },
    isRecomputeResult,
    options.fetchImpl,
  )
}

export function requestFixPlan(
  payload: PublicDemoInput,
  options: ClientOptions = {},
) {
  return requestJson(
    resolveUrl('/fix', options.baseUrl),
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: options.signal,
    },
    isFixPlan,
    options.fetchImpl,
  )
}

export function loadDemoManifest(
  url = '/demo/mira/manifest.json',
  options: Omit<ClientOptions, 'baseUrl'> = {},
) {
  return requestJson(
    url,
    { method: 'GET', signal: options.signal },
    isDemoManifest,
    options.fetchImpl,
  )
}

export interface LiveDatasetMeta {
  id: 'unseen-campus'
  label: string
  post_count: number
  has_precomputed_clues: boolean
}

export interface LiveStatusResponse {
  enabled: boolean
  live_flag_enabled: boolean
  credentials_configured: boolean
  provider: string
  model: string
  datasets: LiveDatasetMeta[]
}

export interface LiveStageStatus {
  id:
    | 'preparing_evidence'
    | 'ai_clue_extraction'
    | 'evidence_validation'
    | 'contextual_reasoning'
    | 'complete'
  label: string
  status: 'complete' | 'incomplete' | 'failed' | 'skipped'
}

export interface LiveAnalysisResponse {
  dataset_id: string
  status: 'complete' | 'incomplete' | 'failed'
  provenance: 'fresh'
  provider: string
  model: string
  mode: 'per-post' | 'batch'
  duration_ms: number
  request_count: number
  accepted_clue_count: number
  rejected_issue_count: number
  error: string | null
  issues: Array<{
    kind: string
    category: string
    field: string
    reason: string
    retry: string
  }>
  stages: LiveStageStatus[]
  posts: RecomputeResult['posts']
  analysis: RecomputeResult | null
  fix_plan: FixPlan | null
}

function isLiveStatusResponse(value: unknown): value is LiveStatusResponse {
  return (
    isRecord(value) &&
    typeof value.enabled === 'boolean' &&
    typeof value.provider === 'string' &&
    typeof value.model === 'string' &&
    Array.isArray(value.datasets)
  )
}

function isLiveAnalysisResponse(value: unknown): value is LiveAnalysisResponse {
  return (
    isRecord(value) &&
    typeof value.dataset_id === 'string' &&
    (value.status === 'complete' ||
      value.status === 'incomplete' ||
      value.status === 'failed') &&
    value.provenance === 'fresh' &&
    typeof value.provider === 'string' &&
    typeof value.model === 'string' &&
    Array.isArray(value.stages) &&
    Array.isArray(value.posts)
  )
}

export function fetchLiveStatus(options: ClientOptions = {}) {
  return requestJson(
    resolveUrl('/live-status', options.baseUrl),
    { method: 'GET', signal: options.signal },
    isLiveStatusResponse,
    options.fetchImpl,
  )
}

export function runLiveAnalysis(
  payload: {
    dataset_id: 'unseen-campus'
    confirm_fictional: true
    mode: 'per-post' | 'batch'
  },
  options: ClientOptions = {},
) {
  return requestJson(
    resolveUrl('/live-analyze', options.baseUrl),
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: options.signal,
    },
    isLiveAnalysisResponse,
    options.fetchImpl,
  )
}

export interface InvestigationStatusResponse {
  enabled: boolean
  live_flag_enabled: boolean
  credentials_configured: boolean
  max_posts: number
  max_bytes: number
  provider: string
  model: string
  disclosure: string
}

export interface UserPostUploadPayload {
  id: string
  order: number
  caption: string
  filename: string
  image_base64: string
}

export interface UserInvestigationResponse {
  status: 'complete' | 'incomplete' | 'failed'
  provenance: 'fresh'
  source: 'user_upload'
  provider: string
  model: string
  mode: 'per-post' | 'batch'
  duration_ms: number
  request_count: number
  accepted_clue_count: number
  rejected_issue_count: number
  error: string | null
  issues: Array<{
    kind: string
    category: string
    field: string
    reason: string
    retry: string
  }>
  posts: RecomputeResult['posts']
  analysis: RecomputeResult | null
  fix_plan: FixPlan | null
  zero_findings_note: string | null
}

function isInvestigationStatus(
  value: unknown,
): value is InvestigationStatusResponse {
  return (
    isRecord(value) &&
    typeof value.enabled === 'boolean' &&
    typeof value.max_posts === 'number' &&
    typeof value.max_bytes === 'number' &&
    typeof value.disclosure === 'string'
  )
}

function isUserInvestigationResponse(
  value: unknown,
): value is UserInvestigationResponse {
  return (
    isRecord(value) &&
    (value.status === 'complete' ||
      value.status === 'incomplete' ||
      value.status === 'failed') &&
    value.provenance === 'fresh' &&
    value.source === 'user_upload' &&
    Array.isArray(value.posts)
  )
}

export function fetchInvestigationStatus(options: ClientOptions = {}) {
  return requestJson(
    resolveUrl('/investigate/status', options.baseUrl),
    { method: 'GET', signal: options.signal },
    isInvestigationStatus,
    options.fetchImpl,
  )
}

export function runUserInvestigation(
  payload: {
    posts: UserPostUploadPayload[]
    confirm_authorized: true
    consent_third_party_ai: true
    mode: 'per-post' | 'batch'
  },
  options: ClientOptions = {},
) {
  return requestJson(
    resolveUrl('/investigate', options.baseUrl),
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: options.signal,
    },
    isUserInvestigationResponse,
    options.fetchImpl,
  )
}

export interface VerifyInvestigationResponse {
  status: 'verified' | 'partially_effective' | 'failed' | 'inconclusive'
  provenance: 'fresh'
  provider: string
  model: string
  mode: 'per-post' | 'batch'
  duration_ms: number
  request_count: number
  total_cost: number
  before_exposure: string | null
  after_exposure: string | null
  removed_finding_ids: string[]
  remaining_finding_ids: string[]
  new_finding_ids: string[]
  residual_detected: boolean
  error: string | null
  after_posts: RecomputeResult['posts']
  after_clues?: Array<{
    type: string
    value: string
    subject: string
    post_ids: string[]
    sources: string[]
  }>
  after_findings?: Array<{
    id: string
    category: string
    severity: number
    evidence_level: string
  }>
  modified_images_base64: Record<string, string>
}

function isVerifyInvestigationResponse(
  value: unknown,
): value is VerifyInvestigationResponse {
  return (
    isRecord(value) &&
    (value.status === 'verified' ||
      value.status === 'partially_effective' ||
      value.status === 'failed' ||
      value.status === 'inconclusive') &&
    value.provenance === 'fresh' &&
    typeof value.provider === 'string' &&
    typeof value.model === 'string' &&
    Array.isArray(value.removed_finding_ids) &&
    Array.isArray(value.remaining_finding_ids) &&
    Array.isArray(value.new_finding_ids)
  )
}

export function verifyUserInvestigation(
  payload: {
    posts: UserPostUploadPayload[]
    before: RecomputeResult
    actions: FixPlan['actions']
    confirm_authorized: true
    consent_third_party_ai: true
    mode: 'per-post' | 'batch'
  },
  options: ClientOptions = {},
) {
  return requestJson(
    resolveUrl('/investigate/verify', options.baseUrl),
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: options.signal,
    },
    isVerifyInvestigationResponse,
    options.fetchImpl,
  )
}

export function loadHistoricalVerification(
  url = '/demo/mira/verification/replay.json',
  options: Omit<ClientOptions, 'baseUrl'> = {},
) {
  return requestJson(
    url,
    { method: 'GET', signal: options.signal },
    isHistoricalVerificationBundle,
    options.fetchImpl,
  )
}

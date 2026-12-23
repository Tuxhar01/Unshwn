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
    value.fixture_id === 'mira' &&
    Array.isArray(value.posts) &&
    typeof value.verification_url === 'string' &&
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

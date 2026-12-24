import type { SavedRun, VerificationResult } from '@unshwn/contracts'

export interface DemoPostAsset {
  post_id: string
  order: number
  image_ref: string
  url: string
  sha256: string
}

export type DemoFixtureId = 'mira' | 'tara' | 'arjun'

export interface DemoScenarioMeta {
  id: DemoFixtureId
  label: string
  subtitle: string
  hasHistoricalReplay: boolean
}

export const DEMO_SCENARIOS: readonly DemoScenarioMeta[] = [
  {
    id: 'mira',
    label: 'Mira',
    subtitle: 'Identity / impersonation',
    hasHistoricalReplay: true,
  },
  {
    id: 'tara',
    label: 'Tara',
    subtitle: 'Home routine exposure',
    hasHistoricalReplay: false,
  },
  {
    id: 'arjun',
    label: 'Arjun',
    subtitle: 'Negative control',
    hasHistoricalReplay: false,
  },
] as const

export interface DemoManifest {
  fixture_id: DemoFixtureId
  posts: DemoPostAsset[]
  verification_url: string | null
}

export interface HistoricalVerificationBundle {
  label: string
  provider: 'gemini'
  mode: 'per-post' | 'batch'
  model: string | null
  model_note: string
  request_trace_recorded: boolean
  analysis_date: string
  receipt: string
  binding: SavedRun
  binding_note: string
  region_ocr: Record<string, string>
  assets: {
    before: Record<string, string>
    after: Record<string, string>
    sha256: Record<string, string>
  }
  verification: VerificationResult
}

/** Resolve an image URL by explicit post ID, never by array position. */
export function getPostImageUrl(
  manifest: DemoManifest,
  postId: string,
): string | null {
  const match = manifest.posts.find((entry) => entry.post_id === postId)
  return match ? match.url : null
}

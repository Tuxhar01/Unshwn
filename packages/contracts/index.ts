// Generated from Pydantic by pnpm contracts:generate. Do not edit.

export type UnshwnContract =
  | PrivateDevelopmentInput
  | PrivateRecomputeInput
  | PublicDemoInput
  | ExtractionResult
  | Analysis
  | RecomputeResult
  | FixPlan
  | VerificationResult

/**
 * Post manifest for approved fictional inputs. Image bytes stay outside JSON.
 */
export interface PrivateDevelopmentInput {
  fictional_authorized: true
  /**
   * @minItems 2
   * @maxItems 10
   */
  posts:
    | [Post, Post]
    | [Post, Post, Post]
    | [Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post, Post, Post]
}
export interface Post {
  caption: string
  id: string
  image_ref: string
  order: number
}
export interface PrivateRecomputeInput {
  clues: ExtractedClue[]
  contextual_evidence?: ContextualEvidence[]
  dismissed_clue_ids?: string[]
  excluded_post_ids?: string[]
  ordered_post_ids?: string[]
  /**
   * @minItems 2
   * @maxItems 10
   */
  posts:
    | [Post, Post]
    | [Post, Post, Post]
    | [Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post, Post, Post]
  removed_occurrence_ids?: string[]
}
export interface ExtractedClue {
  id: string
  normalized_value: string
  /**
   * @minItems 1
   */
  occurrences: [Occurrence, ...Occurrence[]]
  /**
   * Use 'unknown' when unavailable.
   */
  place_context: string
  /**
   * Use 'unknown' when unavailable.
   */
  subject: string
  /**
   * Use 'unknown' when unavailable.
   */
  time_context: string
  type:
    | 'institution'
    | 'home_area'
    | 'landmark'
    | 'routine_time'
    | 'travel_date'
    | 'birth_date'
    | 'contact'
    | 'identifier'
    | 'vehicle'
    | 'family'
}
export interface Occurrence {
  box?: BoundingBox | null
  evidence_text: string
  id: string
  legibility: 'legible' | 'partial' | 'illegible' | 'explicit'
  metadata_field?: 'gps_present' | null
  post_id: string
  source: 'image' | 'caption' | 'metadata'
  span?: TextSpan | null
}
/**
 * Normalized top-left corner and size in the upright image.
 */
export interface BoundingBox {
  height: number
  width: number
  x: number
  y: number
}
/**
 * Half-open [start, end) offsets in Unicode code points.
 */
export interface TextSpan {
  end: number
  start: number
}
export interface ContextualEvidence {
  id: string
  /**
   * @minItems 1
   */
  occurrence_ids: [string, ...string[]]
  /**
   * Use 'unknown' when unavailable.
   */
  place_context: string
  predicate:
    | 'repetition'
    | 'place_association'
    | 'home_departure'
    | 'home_return'
    | 'household_absence'
    | 'future_or_ongoing_trip'
  /**
   * Use 'unknown' when unavailable.
   */
  subject: string
  /**
   * Use 'unknown' when unavailable.
   */
  time_context: string
}
export interface PublicDemoInput {
  dismissed_clue_ids?: string[]
  excluded_post_ids?: string[]
  fixture_id: string
  ordered_post_ids?: string[]
  removed_occurrence_ids?: string[]
}
export interface ExtractionResult {
  clues: ExtractedClue[]
  contextual_evidence?: ContextualEvidence[]
  post_id: string
}
export interface Analysis {
  clues: Clue[]
  contextual_evidence: ContextualEvidence[]
  exposure_level: ('high' | 'medium' | 'low' | 'no_rules_triggered') | null
  inferences: Inference[]
  /**
   * @maxItems 10
   */
  posts:
    | []
    | [Post]
    | [Post, Post]
    | [Post, Post, Post]
    | [Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post, Post, Post]
  provenance: 'fresh' | 'saved'
  questions: string[]
  run_status: 'complete' | 'incomplete' | 'simulated'
  version: string
}
export interface Clue {
  dismissed: boolean
  id: string
  normalized_value: string
  /**
   * @minItems 1
   */
  occurrences: [Occurrence, ...Occurrence[]]
  /**
   * Use 'unknown' when unavailable.
   */
  place_context: string
  /**
   * Use 'unknown' when unavailable.
   */
  subject: string
  /**
   * Use 'unknown' when unavailable.
   */
  time_context: string
  type:
    | 'institution'
    | 'home_area'
    | 'landmark'
    | 'routine_time'
    | 'travel_date'
    | 'birth_date'
    | 'contact'
    | 'identifier'
    | 'vehicle'
    | 'family'
}
export interface Inference {
  category:
    | 'home_routine_exposure'
    | 'possible_household_absence'
    | 'campus_schedule_exposure'
    | 'impersonation_risk'
    | 'targeted_phishing_risk'
  evidence_level: 'direct' | 'corroborated' | 'tentative'
  id: string
  severity: number
  statement: string
  /**
   * @minItems 1
   */
  support_sets: [[string, ...string[]], ...[string, ...string[]][]]
}
export interface RecomputeResult {
  clues: Clue[]
  contextual_evidence: ContextualEvidence[]
  exposure_level: ('high' | 'medium' | 'low' | 'no_rules_triggered') | null
  inferences: Inference[]
  inferences_added: string[]
  inferences_removed: string[]
  paths: SupportPath[]
  /**
   * @maxItems 10
   */
  posts:
    | []
    | [Post]
    | [Post, Post]
    | [Post, Post, Post]
    | [Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post, Post]
    | [Post, Post, Post, Post, Post, Post, Post, Post, Post, Post]
  provenance: 'fresh' | 'saved'
  questions: string[]
  run_status: 'complete' | 'incomplete' | 'simulated'
  tipping_points: TippingPoint[]
  version: string
}
export interface SupportPath {
  /**
   * @minItems 1
   */
  clue_ids: [string, ...string[]]
  context_ids: string[]
  inference_id: string
  /**
   * @minItems 1
   */
  occurrence_ids: [string, ...string[]]
  /**
   * @minItems 1
   */
  post_ids: [string, ...string[]]
  scope: 'single_post' | 'cross_post' | 'repost'
}
export interface TippingPoint {
  earlier_post_ids: string[]
  inference_id: string
  supports: SupportPath[]
  trigger_post_id: string
}
export interface FixPlan {
  actions: Action[]
  after: Analysis
  approximate: boolean
  edit_version: string
  explanations: {
    [k: string]: string
  }
  inferences_removed: string[]
  occurrences_affected: string[]
  total_cost: number
  unresolved_inference_ids: string[]
  verified: boolean
}
export interface Action {
  box?: BoundingBox | null
  cost: number
  id: string
  kind: 'blur' | 'crop' | 'caption_edit' | 'remove_post'
  /**
   * @minItems 1
   */
  occurrence_ids: [string, ...string[]]
  post_id: string
  span?: TextSpan | null
}
export interface VerificationResult {
  after: Analysis
  before: Analysis
  detail_obscured: boolean
  fix: Fix
  saved_run?: SavedRun | null
  status: 'simulated' | 'incomplete' | 'failed' | 'verified' | 'saved'
}
export interface Fix {
  actions: Action[]
  approximate: boolean
  edit_version: string
  inferences_removed: string[]
  occurrences_affected: string[]
  total_cost: number
  verified: boolean
}
export interface SavedRun {
  edit_version: string
  input_version: string
  output_version: string
}

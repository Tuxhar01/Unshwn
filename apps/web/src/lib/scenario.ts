import type {
  Analysis,
  FixPlan,
  PublicDemoInput,
  RecomputeResult,
  VerificationResult,
} from '@unshwn/contracts'

export interface ScenarioSelection {
  excluded_post_ids: string[]
  dismissed_clue_ids: string[]
  removed_occurrence_ids: string[]
  ordered_post_ids: string[]
}

export const INITIAL_SELECTION: ScenarioSelection = {
  excluded_post_ids: [],
  dismissed_clue_ids: [],
  removed_occurrence_ids: [],
  ordered_post_ids: [],
}

function toggleId(list: string[], id: string): string[] {
  return list.includes(id)
    ? list.filter((item) => item !== id)
    : [...list, id].sort()
}

export function toggleExcludedPost(
  selection: ScenarioSelection,
  postId: string,
): ScenarioSelection {
  return {
    ...selection,
    excluded_post_ids: toggleId(selection.excluded_post_ids, postId),
  }
}

export function toggleDismissedClue(
  selection: ScenarioSelection,
  clueId: string,
): ScenarioSelection {
  return {
    ...selection,
    dismissed_clue_ids: toggleId(selection.dismissed_clue_ids, clueId),
  }
}

export function toggleRemovedOccurrence(
  selection: ScenarioSelection,
  occurrenceId: string,
): ScenarioSelection {
  return {
    ...selection,
    removed_occurrence_ids: toggleId(selection.removed_occurrence_ids, occurrenceId),
  }
}

export function resetSelection(): ScenarioSelection {
  return {
    excluded_post_ids: [],
    dismissed_clue_ids: [],
    removed_occurrence_ids: [],
    ordered_post_ids: [],
  }
}

export function toPublicDemoInput(
  fixtureId: string,
  selection: ScenarioSelection,
): PublicDemoInput {
  return {
    fixture_id: fixtureId,
    excluded_post_ids: selection.excluded_post_ids,
    dismissed_clue_ids: selection.dismissed_clue_ids,
    removed_occurrence_ids: selection.removed_occurrence_ids,
    ordered_post_ids: selection.ordered_post_ids,
  }
}

/**
 * Cancels superseded in-flight requests and rejects stale responses so
 * slower older selections can never overwrite newer user state.
 */
export class RequestCoordinator {
  private seq = 0
  private active: AbortController | null = null

  next(): { id: number; signal: AbortSignal } {
    this.active?.abort()
    const controller = new AbortController()
    this.active = controller
    this.seq += 1
    return { id: this.seq, signal: controller.signal }
  }

  isLatest(id: number): boolean {
    return id === this.seq
  }

  cancel(): void {
    this.active?.abort()
    this.active = null
  }
}

export type DisplayStatus =
  | 'saved_verification'
  | 'saved_baseline'
  | 'simulated'
  | 'complete'
  | 'incomplete'
  | 'failed'

export function classifyAnalysisStatus(
  analysis: Pick<Analysis | RecomputeResult, 'run_status' | 'provenance'>,
): DisplayStatus {
  if (analysis.run_status === 'incomplete') return 'incomplete'
  if (analysis.run_status === 'simulated') return 'simulated'
  return analysis.provenance === 'saved' ? 'saved_baseline' : 'complete'
}

export function classifyVerificationStatus(
  verification: Pick<VerificationResult, 'status'>,
): DisplayStatus {
  if (verification.status === 'saved') return 'saved_verification'
  if (verification.status === 'incomplete') return 'incomplete'
  if (verification.status === 'failed') return 'failed'
  if (verification.status === 'simulated') return 'simulated'
  return 'complete'
}

export function classifyFixPlanStatus(plan: Pick<FixPlan, 'after'>): DisplayStatus {
  return plan.after.run_status === 'incomplete' ? 'incomplete' : 'simulated'
}

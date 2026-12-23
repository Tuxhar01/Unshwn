import { describe, expect, it } from 'vitest'
import {
  INITIAL_SELECTION,
  RequestCoordinator,
  classifyAnalysisStatus,
  classifyFixPlanStatus,
  classifyVerificationStatus,
  resetSelection,
  toPublicDemoInput,
  toggleDismissedClue,
  toggleExcludedPost,
  toggleRemovedOccurrence,
} from './scenario'

describe('scenario selection helpers', () => {
  it('toggles and restores post, clue, and occurrence selections cleanly', () => {
    let state = INITIAL_SELECTION
    state = toggleExcludedPost(state, 'p3')
    state = toggleDismissedClue(state, 'mira-contact')
    state = toggleRemovedOccurrence(state, 'contact-card')
    expect(toPublicDemoInput('mira', state)).toEqual({
      fixture_id: 'mira',
      excluded_post_ids: ['p3'],
      dismissed_clue_ids: ['mira-contact'],
      removed_occurrence_ids: ['contact-card'],
      ordered_post_ids: [],
    })

    state = toggleExcludedPost(state, 'p3')
    state = toggleDismissedClue(state, 'mira-contact')
    state = toggleRemovedOccurrence(state, 'contact-card')
    expect(state).toEqual(INITIAL_SELECTION)

    expect(toggleExcludedPost(state, 'p1').excluded_post_ids).toEqual(['p1'])
    expect(resetSelection()).toEqual(INITIAL_SELECTION)
  })

  it('cancels previous requests and flags stale responses', () => {
    const coordinator = new RequestCoordinator()
    const first = coordinator.next()
    expect(first.signal.aborted).toBe(false)
    expect(coordinator.isLatest(first.id)).toBe(true)

    const second = coordinator.next()
    expect(first.signal.aborted).toBe(true)
    expect(coordinator.isLatest(first.id)).toBe(false)
    expect(coordinator.isLatest(second.id)).toBe(true)

    coordinator.cancel()
    expect(second.signal.aborted).toBe(true)
  })

  it('distinguishes saved, simulated, incomplete, and failed states', () => {
    expect(classifyAnalysisStatus({ run_status: 'complete', provenance: 'saved' })).toBe(
      'saved_baseline',
    )
    expect(classifyAnalysisStatus({ run_status: 'simulated', provenance: 'saved' })).toBe(
      'simulated',
    )
    expect(classifyAnalysisStatus({ run_status: 'incomplete', provenance: 'fresh' })).toBe(
      'incomplete',
    )
    expect(classifyVerificationStatus({ status: 'saved' })).toBe('saved_verification')
    expect(classifyVerificationStatus({ status: 'failed' })).toBe('failed')
    expect(classifyVerificationStatus({ status: 'incomplete' })).toBe('incomplete')
    expect(
      classifyFixPlanStatus({
        after: {
          version: 'x',
          run_status: 'simulated',
          provenance: 'saved',
          posts: [],
          clues: [],
          contextual_evidence: [],
          inferences: [],
          questions: [],
          exposure_level: 'no_rules_triggered',
        },
      }),
    ).toBe('simulated')
  })
})

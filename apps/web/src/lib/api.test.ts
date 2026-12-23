import { describe, expect, it, vi } from 'vitest'
import {
  ApiError,
  fetchHealth,
  recomputeDemo,
  requestFixPlan,
} from './api'

const validRecompute = {
  version: 'abc123',
  run_status: 'complete',
  provenance: 'saved',
  posts: [],
  clues: [],
  contextual_evidence: [],
  inferences: [],
  paths: [],
  tipping_points: [],
  questions: [],
  exposure_level: 'no_rules_triggered',
  inferences_removed: [],
  inferences_added: [],
}

describe('api client', () => {
  it('uses configurable base URL and parses valid health response', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: 'ok' }), { status: 200 }),
    )
    const res = await fetchHealth({
      baseUrl: 'https://api.unshwn.example/',
      fetchImpl,
    })
    expect(res).toEqual({ status: 'ok' })
    expect(fetchImpl).toHaveBeenCalledWith('https://api.unshwn.example/health', {
      method: 'GET',
      signal: undefined,
    })
  })

  it('posts recompute payload and validates response shape', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(validRecompute), { status: 200 }),
    )
    const res = await recomputeDemo(
      { fixture_id: 'mira', excluded_post_ids: [] },
      { fetchImpl },
    )
    expect(res.version).toBe('abc123')
    expect(fetchImpl).toHaveBeenCalledWith(
      '/recompute',
      expect.objectContaining({ method: 'POST' }),
    )
  })

  it('rejects a fix plan that falsely claims verified=true', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          edit_version: 'e1',
          actions: [],
          occurrences_affected: [],
          inferences_removed: [],
          unresolved_inference_ids: [],
          total_cost: 0,
          approximate: false,
          verified: true,
          explanations: {},
          after: { ...validRecompute, run_status: 'simulated' },
        }),
        { status: 200 },
      ),
    )
    await expect(
      requestFixPlan({ fixture_id: 'mira' }, { fetchImpl }),
    ).rejects.toMatchObject({ kind: 'invalid_response' })
  })

  it('maps HTTP 422, network failures, invalid JSON, and abort cleanly', async () => {
    const http422 = vi.fn().mockResolvedValue(new Response('{}', { status: 422 }))
    await expect(
      recomputeDemo({ fixture_id: 'bad' }, { fetchImpl: http422 }),
    ).rejects.toMatchObject({ kind: 'http', status: 422 })

    const network = vi.fn().mockRejectedValue(new TypeError('offline'))
    await expect(fetchHealth({ fetchImpl: network })).rejects.toMatchObject({
      kind: 'network',
      status: null,
    })

    const badJson = vi.fn().mockResolvedValue(new Response('not-json', { status: 200 }))
    await expect(fetchHealth({ fetchImpl: badJson })).rejects.toMatchObject({
      kind: 'invalid_response',
    })

    const abortErr = new DOMException('aborted', 'AbortError')
    const aborted = vi.fn().mockRejectedValue(abortErr)
    await expect(fetchHealth({ fetchImpl: aborted })).rejects.toBeInstanceOf(ApiError)
    await expect(fetchHealth({ fetchImpl: aborted })).rejects.toMatchObject({
      kind: 'aborted',
    })
  })
})

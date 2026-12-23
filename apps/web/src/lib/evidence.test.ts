import type { RecomputeResult } from '@unshwn/contracts'
import { describe, expect, it } from 'vitest'
import proof from '../../../../fixtures/first-proof.json'
import { getPostImageUrl, type DemoManifest } from './demoAssets'
import {
  boxToPercentStyle,
  deriveEvidenceGraph,
  sliceCaptionSpan,
} from './evidence'

describe('evidence helpers', () => {
  it('slices emoji captions by Unicode code points, not UTF-16 units', () => {
    const post = proof.posts[2]
    const occ = proof.clues[1].occurrences[0]
    if (!('span' in occ)) throw new Error('Expected caption span')
    const slices = sliceCaptionSpan(post.caption, occ.span)
    expect(slices.match).toBe(occ.evidence_text)
    expect(`${slices.before}${slices.match}${slices.after}`).toBe(post.caption)
    expect(() => sliceCaptionSpan(post.caption, { start: -1, end: 2 })).toThrow(
      RangeError,
    )
    expect(() => sliceCaptionSpan(post.caption, { start: 5, end: 5 })).toThrow(
      RangeError,
    )
  })

  it('converts normalized bounding boxes to percentage styles', () => {
    const style = boxToPercentStyle({ x: 0.12, y: 0.64, width: 0.53, height: 0.08 })
    expect(style).toEqual({
      left: '12.0000%',
      top: '64.0000%',
      width: '53.0000%',
      height: '8.0000%',
    })
    expect(() =>
      boxToPercentStyle({ x: 0.8, y: 0.1, width: 0.3, height: 0.2 }),
    ).toThrow(RangeError)
  })

  it('derives graph nodes and edges strictly from actual evidence and paths', () => {
    const result = {
      ...proof,
      paths: [
        {
          inference_id: 'impersonation-risk-demo',
          clue_ids: ['mira-contact', 'mira-birth-date'],
          occurrence_ids: ['contact-card', 'mira-dob'],
          context_ids: [],
          post_ids: ['p1', 'p3'],
          scope: 'cross_post' as const,
        },
      ],
      tipping_points: [],
      inferences_removed: [],
      inferences_added: [],
    } as unknown as RecomputeResult

    const graph = deriveEvidenceGraph(result)
    expect(graph.nodes.filter((n) => n.kind === 'post')).toHaveLength(5)
    expect(
      graph.edges.filter(
        (e) => e.kind === 'occurrence' && e.target === 'clue:mira-contact',
      ),
    ).toHaveLength(2)
    expect(
      graph.edges.filter((e) => e.kind === 'inference_support'),
    ).toHaveLength(2)
  })

  it('maps images by explicit post ID rather than order', () => {
    const manifest: DemoManifest = {
      fixture_id: 'mira',
      verification_url: '/demo/mira/verification/replay.json',
      posts: [
        {
          post_id: 'p5',
          order: 5,
          image_ref: 'landscape.jpg',
          url: '/demo/mira/posts/landscape.jpg',
          sha256: 'a',
        },
        {
          post_id: 'p1',
          order: 1,
          image_ref: 'card.png',
          url: '/demo/mira/posts/card.png',
          sha256: 'b',
        },
      ],
    }
    expect(getPostImageUrl(manifest, 'p1')).toBe('/demo/mira/posts/card.png')
    expect(getPostImageUrl(manifest, 'p5')).toBe('/demo/mira/posts/landscape.jpg')
    expect(getPostImageUrl(manifest, 'p9')).toBeNull()
  })
})

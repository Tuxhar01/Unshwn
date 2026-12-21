import type {
  Analysis,
  Clue,
  ExtractionResult,
  Post,
  PublicDemoInput,
  TextSpan,
} from '@unshwn/contracts'
import { expect, expectTypeOf, it } from 'vitest'
import proof from '../../../fixtures/first-proof.json'

it('reads the fictional caption using Unicode code-point offsets', () => {
  const post: Post = proof.posts[2]
  const occurrence = proof.clues[1].occurrences[0]
  if (!('span' in occurrence)) throw new Error('Expected caption evidence')
  const span: TextSpan = occurrence.span
  expect(post.id).toBe(occurrence.post_id)
  expect([...post.caption].slice(span.start, span.end).join('')).toBe(occurrence.evidence_text)
  expect(post.caption.slice(span.start, span.end)).not.toBe(occurrence.evidence_text)
})

it('keeps application decisions out of extraction and demo types', () => {
  expectTypeOf<Analysis['clues'][number]>().toEqualTypeOf<Clue>()
  expectTypeOf<ExtractionResult>().not.toHaveProperty('inferences')
  expectTypeOf<ExtractionResult['clues'][number]>().not.toHaveProperty('dismissed')
  expectTypeOf<PublicDemoInput>().not.toHaveProperty('verified')
  expectTypeOf<PublicDemoInput>().not.toHaveProperty('posts')
})

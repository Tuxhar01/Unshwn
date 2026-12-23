import type {
  BoundingBox,
  RecomputeResult,
  TextSpan,
} from '@unshwn/contracts'

export interface CaptionSlices {
  before: string
  match: string
  after: string
}

/**
 * Slice caption text using half-open Unicode code-point offsets.
 * Never use String.prototype.slice directly because emoji occupy two UTF-16 units.
 */
export function sliceCaptionSpan(caption: string, span: TextSpan): CaptionSlices {
  const points = [...caption]
  if (
    !Number.isInteger(span.start) ||
    !Number.isInteger(span.end) ||
    span.start < 0 ||
    span.end <= span.start ||
    span.end > points.length
  ) {
    throw new RangeError('Caption span is out of bounds.')
  }
  return {
    before: points.slice(0, span.start).join(''),
    match: points.slice(span.start, span.end).join(''),
    after: points.slice(span.end).join(''),
  }
}

export interface BoxPercentStyle {
  left: string
  top: string
  width: string
  height: string
}

/** Convert a normalized upright [0, 1] bounding box to CSS percentage strings. */
export function boxToPercentStyle(box: BoundingBox): BoxPercentStyle {
  if (
    box.x < 0 ||
    box.y < 0 ||
    box.width <= 0 ||
    box.height <= 0 ||
    box.x + box.width > 1 ||
    box.y + box.height > 1
  ) {
    throw new RangeError('Bounding box is out of bounds.')
  }
  const pct = (n: number) => `${(n * 100).toFixed(4)}%`
  return {
    left: pct(box.x),
    top: pct(box.y),
    width: pct(box.width),
    height: pct(box.height),
  }
}

export type GraphNodeKind = 'post' | 'clue' | 'context' | 'inference'

export interface GraphNode {
  id: string
  kind: GraphNodeKind
  label: string
  sourceId: string
  dismissed?: boolean
  severity?: number
}

export type GraphEdgeKind = 'occurrence' | 'context_support' | 'inference_support'

export interface GraphEdge {
  id: string
  kind: GraphEdgeKind
  source: string
  target: string
  postId?: string
  occurrenceId?: string
  inferenceId?: string
}

export interface EvidenceGraph {
  nodes: GraphNode[]
  edges: GraphEdge[]
}

/**
 * Derive graph nodes and edges strictly from server-returned evidence and support paths.
 * No synthetic relationships or hardcoded findings are added.
 */
export function deriveEvidenceGraph(result: RecomputeResult): EvidenceGraph {
  const nodes: GraphNode[] = []
  const edges: GraphEdge[] = []
  const edgeIds = new Set<string>()

  const addEdge = (edge: GraphEdge) => {
    if (edgeIds.has(edge.id)) return
    edgeIds.add(edge.id)
    edges.push(edge)
  }

  for (const post of result.posts) {
    nodes.push({
      id: `post:${post.id}`,
      kind: 'post',
      label: `Post ${post.order}`,
      sourceId: post.id,
    })
  }

  const occurrenceToClue = new Map<string, string>()
  for (const clue of result.clues) {
    nodes.push({
      id: `clue:${clue.id}`,
      kind: 'clue',
      label: `${clue.type}: ${clue.normalized_value}`,
      sourceId: clue.id,
      dismissed: clue.dismissed,
    })
    for (const occ of clue.occurrences) {
      occurrenceToClue.set(occ.id, clue.id)
      addEdge({
        id: `occ:${occ.post_id}->${clue.id}:${occ.id}`,
        kind: 'occurrence',
        source: `post:${occ.post_id}`,
        target: `clue:${clue.id}`,
        postId: occ.post_id,
        occurrenceId: occ.id,
      })
    }
  }

  for (const fact of result.contextual_evidence) {
    nodes.push({
      id: `context:${fact.id}`,
      kind: 'context',
      label: fact.predicate,
      sourceId: fact.id,
    })
    for (const oid of fact.occurrence_ids) {
      const clueId = occurrenceToClue.get(oid)
      if (!clueId) continue
      addEdge({
        id: `ctx:${clueId}->${fact.id}:${oid}`,
        kind: 'context_support',
        source: `clue:${clueId}`,
        target: `context:${fact.id}`,
        occurrenceId: oid,
      })
    }
  }

  for (const finding of result.inferences) {
    nodes.push({
      id: `inference:${finding.id}`,
      kind: 'inference',
      label: finding.statement,
      sourceId: finding.id,
      severity: finding.severity,
    })
  }

  for (const path of result.paths) {
    for (const clueId of path.clue_ids) {
      addEdge({
        id: `sup:${clueId}->${path.inference_id}`,
        kind: 'inference_support',
        source: `clue:${clueId}`,
        target: `inference:${path.inference_id}`,
        inferenceId: path.inference_id,
      })
    }
    for (const contextId of path.context_ids) {
      addEdge({
        id: `sup-ctx:${contextId}->${path.inference_id}`,
        kind: 'inference_support',
        source: `context:${contextId}`,
        target: `inference:${path.inference_id}`,
        inferenceId: path.inference_id,
      })
    }
  }

  return { nodes, edges }
}
